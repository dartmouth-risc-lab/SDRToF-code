"""Tests for sdrtof.unwrap (Fig. 12): synthetic temporal / dual-frequency unwrapping (always run) and the shipped
y_900.npy / y_1000.npy (skipped if absent).

Run from datasets_code/:  python -m pytest -q tests/test_unwrap.py
"""

import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from sdrtof import unwrap  # noqa: E402

DF = REPO / "scan-1d" / "three_reflectors_dual_freq"


def test_ranges():
    assert np.isclose(unwrap.ambiguity_range(900e6), 0.16667, atol=1e-5)
    assert np.isclose(unwrap.ambiguity_range(1e9), 0.15)
    assert np.isclose(unwrap.synthetic_wavelength(900e6, 1000e6), 1.5)
    assert np.isclose(unwrap.synthetic_wavelength(1000e6, 900e6), 1.5)


def test_temporal_unwrap_recovers_ramp():
    fc = 900e6
    d_true = np.linspace(0.04, 0.11, 50_000)                      # 7 cm ramp, as in Fig. 12(c)
    k = unwrap.C_LIGHT / (4 * np.pi * fc)
    wrapped = np.angle(np.exp(1j * d_true / k))
    assert np.max(np.abs(np.diff(wrapped))) > np.pi                # it does wrap
    d = unwrap.phase_to_displacement(unwrap.temporal_unwrap(wrapped), fc)
    np.testing.assert_allclose(d - d[0], d_true - d_true[0], atol=1e-9)


def test_wrapped_distance_units():
    d, r = unwrap.wrapped_distance(np.array([-np.pi / 2, 0.0, np.pi / 2]), 900e6, 0.0, unit="m")
    assert np.isclose(r, unwrap.ambiguity_range(900e6))
    np.testing.assert_allclose(d, [0.75 * r, 0.0, 0.25 * r])
    d_in, r_in = unwrap.wrapped_distance(np.array([1.0]), 900e6, 0.0, unit="in")
    assert np.isclose(r_in, r / 0.0254)


@pytest.mark.parametrize("method", ["fast", "brute"])
def test_dual_frequency_recovers_true_distance(method):
    rng = np.random.default_rng(1)
    f1, f2 = 900.01e6, 1000.01e6
    D = rng.uniform(0, 1.2, 2000)                                  # up to 1.2 m (< synthetic range 1.5 m / 2-ish)
    r1, r2 = unwrap.ambiguity_range(f1), unwrap.ambiguity_range(f2)
    d1 = np.mod(D + rng.normal(0, 1e-3, D.size), r1)               # 1 mm noise
    d2 = np.mod(D + rng.normal(0, 1e-3, D.size), r2)
    if method == "fast":
        Dh, err, n1 = unwrap.unwrap_two_distances_fast(d1, d2, r1, r2, search_max=1.3)
    else:
        Dh, err, n1, n2 = unwrap.unwrap_two_distances_bruteforce(d1, d2, r1, r2, search_max=1.3, verbose=False)
    assert np.mean(np.abs(Dh - D) < 0.01) > 0.99
    # a search range shorter than the true distance cannot find the right wrap count
    Dh_short, _, _ = unwrap.unwrap_two_distances_fast(d1, d2, r1, r2, search_max=0.3)
    assert np.mean(np.abs(Dh_short - D) < 0.01) < 0.5


def test_fig12f_rule_on_synthetic_levels():
    m1 = 6.5616
    # three reflectors that the rule puts at 25.2, 24.3, 15.9 in
    target = np.repeat([15.9, 25.2, 24.3, 15.9], 100)
    dist1 = np.where(target >= 24, 25 - target - 3 * m1, 25 - target - 4 * m1)
    np.testing.assert_allclose(unwrap.fig12f_readout(dist1, m1), target, atol=1e-12)


@pytest.mark.skipif(not (DF / "y_900.npy").exists(), reason="y_900.npy / y_1000.npy not present")
def test_fig12def_shipped_arrays():
    y1, y2 = np.load(DF / "y_900.npy"), np.load(DF / "y_1000.npy")
    d1, m1, d2, m2 = unwrap.fig12_distances(y1, y2)
    v = unwrap.fig12f_readout(d1, m1)
    r3 = np.median(v[v < 20]) * 2.54
    r1 = np.median(v[v > 24.75]) * 2.54
    r2 = np.median(v[(v > 24) & (v < 24.75)]) * 2.54
    assert abs(r1 - 63.5) < 1.0 and abs(r2 - 61.4) < 1.0 and abs(r3 - 40.1) < 1.0
    # proper dual-frequency search agrees with the threshold rule on most samples
    _, _, n1 = unwrap.unwrap_two_distances_fast(d1, d2, m1, m2, search_max=20)
    k_rule = np.where(-(d1 + 3 * m1) + 25 < 24, 4, 3)
    assert np.mean(n1 == k_rule) > 0.95
