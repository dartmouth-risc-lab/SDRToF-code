"""Tests for sdrtof.audio. Synthetic tests run in a few seconds; the real-data test is skipped if the capture is absent."""

from pathlib import Path

import numpy as np
import pytest

from sdrtof import audio as A

REPO = Path(__file__).resolve().parents[1]
MARY_BIN = REPO / "music/direct_mary/rx_iq_sc16_10msps_TxRxFb_900_900_10_marylamb_10s.bin"
MARY_WAV = REPO / "music/direct_mary/rawAudio_marylamb.wav"


def test_phase_to_audio_peak_and_mean():
    fs = 156250.0
    t = np.arange(int(0.2 * fs)) / fs
    phi = 0.3 * np.sin(2 * np.pi * 440 * t) + 5.0          # offset must be removed
    a, fs_out = A.phase_to_audio(phi, fs)
    assert fs_out == fs and a.dtype == np.float32 and len(a) == len(phi)
    assert np.isclose(np.max(np.abs(a)), 0.95, atol=1e-6)
    assert abs(np.mean(a)) < 1e-3


def test_phase_to_audio_unwraps():
    fs = 10000.0
    phi_true = np.linspace(0, 20 * np.pi, 5000)              # ramp spanning many wraps
    a1, _ = A.phase_to_audio(np.angle(np.exp(1j * phi_true)), fs)
    a2, _ = A.phase_to_audio(phi_true, fs)
    np.testing.assert_allclose(a1, a2, atol=1e-5)


def test_phase_to_audio_resample_and_highpass():
    fs = 156250.0
    t = np.arange(int(1.0 * fs)) / fs
    phi = np.sin(2 * np.pi * 1000 * t) + 50 * np.sin(2 * np.pi * 2 * t)   # big 2 Hz drift
    a, fs_out = A.phase_to_audio(phi, fs, audio_fs=48000, hp_hz=60.0)
    assert fs_out == 48000 and abs(len(a) - 48000) <= 1
    spec = np.abs(np.fft.rfft(a))
    f = np.fft.rfftfreq(len(a), 1 / 48000)
    assert abs(f[np.argmax(spec)] - 1000) < 2                 # drift removed, tone dominates


def test_ifreq_mode():
    fs = 48000.0
    t = np.arange(4800) / fs
    a, _ = A.phase_to_audio(np.sin(2 * np.pi * 500 * t), fs, mode="ifreq")
    assert np.isclose(np.max(np.abs(a)), 0.95, atol=1e-6)
    with pytest.raises(ValueError):
        A.phase_to_audio(t, fs, mode="bad")


def test_int16_and_wav_roundtrip(tmp_path):
    x = np.array([-2.0, -1.0, -0.5, 0.0, 0.5, 0.99999, 1.0, 3.0], dtype=np.float32)
    pcm = A.to_int16(x)
    assert pcm.tolist() == [-32767, -32767, -16383, 0, 16383, 32766, 32767, 32767]
    p = A.save_wav(tmp_path / "sub" / "x.wav", x, 156250.0)
    y, fs = A.read_wav(p)
    assert fs == 156250 and len(y) == len(x)
    np.testing.assert_allclose(y, pcm / 32768.0)


def test_to_audio_percentile_norm():
    rng = np.random.default_rng(0)
    x = rng.standard_normal(78125)
    a = A.to_audio(x, 78125, 48000, gain=0.9)
    assert len(a) == 48000
    assert np.max(np.abs(a)) <= 0.9 + 1e-6
    assert np.mean(np.abs(a) >= 0.9 - 1e-6) < 0.02          # ~0.5 % clipped by the 99.5th percentile


def test_spectrogram_and_mel_peak():
    sr = 48000
    t = np.arange(sr) / sr
    x = np.sin(2 * np.pi * 3000 * t)
    f, tt, s = A.spectrogram_db(x, sr)
    assert abs(f[np.argmax(s.mean(axis=1))] - 3000) < sr / 2048
    centres, tm, sm = A.mel_spectrogram(x, sr, fmax=16000)
    assert sm.shape[0] == 128 and np.isclose(sm.max(), 0.0)
    assert abs(centres[np.argmax(sm.mean(axis=1))] - 3000) < 150
    fb, _ = A.mel_filterbank(sr, 2048, 40)
    assert fb.shape == (40, 1025) and np.all(fb >= 0)


def test_align_lag():
    sr = 8000
    rng = np.random.default_rng(1)
    env = np.repeat(rng.random(40) > 0.5, sr // 10).astype(float)       # on/off bursts, 4 s
    x = env * np.sin(2 * np.pi * 500 * np.arange(len(env)) / sr)
    shift = int(0.35 * sr)
    y = np.concatenate([np.zeros(shift), x])
    lag = A.align_lag(x, y, sr, nperseg=256, hop=64)
    assert abs(lag - 0.35) < 0.02


def test_gating_iq_correct_identity_and_decimate():
    rng = np.random.default_rng(2)
    n = 200000
    ph = 2 * np.pi * 1e4 * np.arange(n) / 1e7 + 0.1 * rng.standard_normal(n)
    x = np.exp(1j * ph).astype(np.complex64)
    y = A.gating_iq_correct(x)
    np.testing.assert_allclose(y, x, atol=2e-2)
    yd, fs = A._gating_decimate(x * np.exp(-1j * 2 * np.pi * 1e4 * np.arange(n) / 1e7), 1e7)
    assert fs == 78125.0 and 0 < len(yd) < n // 128


@pytest.mark.skipif(not A.HAVE_NOISEREDUCE, reason="noisereduce not installed")
def test_spectral_gate_modes():
    sr = 48000
    rng = np.random.default_rng(3)
    t = np.arange(4 * sr) / sr
    tone = np.sin(2 * np.pi * 440 * t) * (t > 2)              # silence then tone
    noise = 0.05 * rng.standard_normal(len(t))
    y = (tone + noise).astype(np.float32)
    quiet = (0.05 * rng.standard_normal(2 * sr)).astype(np.float32)
    for stationary in (False, True):
        d = A.spectral_gate(y, sr, y_noise=quiet, stationary=stationary)
        assert d.dtype == np.float32 and len(d) == len(y)
        assert np.std(d[: sr]) < 0.6 * np.std(y[: sr])        # noise-only part attenuated
    # non-stationary mode ignores y_noise
    d1 = A.spectral_gate(y, sr, y_noise=quiet, stationary=False)
    d2 = A.spectral_gate(y, sr, y_noise=10 * quiet, stationary=False)
    np.testing.assert_array_equal(d1, d2)
    with pytest.raises(ValueError):
        A.spectral_gate(y, sr, stationary=True)


@pytest.mark.skipif(not (MARY_BIN.exists() and MARY_WAV.exists()), reason="direct Mary capture not present")
def test_direct_mary_matches_shipped_wav():
    phi, fs = A.pll_phase_from_capture(MARY_BIN, 8.0)
    pcm = A.to_int16(A.phase_to_audio(phi, fs)[0])
    ref, fs_ref = A.read_wav(MARY_WAV)
    ref = np.round(ref * 32768).astype(int)
    assert fs_ref == 156250 and len(pcm) == len(ref) == 1093750
    d = np.abs(pcm.astype(int) - ref)
    assert d.max() <= 1 and np.mean(d > 0) < 1e-3              # numba vs numpy rounding, see 05 tutorial
