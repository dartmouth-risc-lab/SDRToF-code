# SDR-ToF data acquisition

This folder has what you need to rebuild the SDR-ToF prototype (SIGGRAPH Asia 2026, ACM TOG 45(6):224) and record new
captures on a USRP N210. The captures load with `sdrtof.load_iq`, the same function that loads the released data.

```
acquisition/
  usrp_n210/     C++ full-duplex capture app (UHD). Recorded the captures in this release.
  gnuradio/      GNU Radio Companion flowgraphs for live demos (phase -> audio). Not used for the released data.
  LICENSE        MIT
```


> **Laser safety.** The LP638P150 is a 150 mW, 638 nm diode (Class 3B). It is not eye-safe. Use wavelength-rated eyewear,
> enclose the beam, block stray reflections from the beam splitter and galvo, and restrict access to the area.

---

## 1. Hardware

### Bill of materials (paper Sec. 5.1 and Supplement Sec. 5)

| Function | Part | Notes |
|---|---|---|
| SDR (full duplex) | Ettus **USRP N210** with **WBX** daughterboard (50 MHz to 2.2 GHz) | One board for Tx and Rx: TX on the `TX/RX` port, RX on the `RX2` port. Internal 100 MHz reference. |
| Laser diode | Thorlabs **LP638P150** (638 nm, 150 mW max) | 10 to 15 mW optical power reached the scene |
| Laser diode mount | Thorlabs **S05LM38** | |
| DC bias | Bench DC power supply (generic, about $50) | Biases the diode above threshold |
| RF + DC combiner | Mini-Circuits **ZFBT-4R2G+** wideband bias-tee | USRP TX goes to the RF port, DC supply to the DC port, laser to RF+DC |
| Coaxial Tx/Rx path | Thorlabs **CCM1-BS013** non-polarizing beam splitter (the supplement BOM lists BS013) | |
| Beam steering (scan experiments) | Thorlabs **GVS012** 2-axis galvo | Driven with sinusoids, for example 100 Hz fast axis and 1 Hz slow axis (Lissajous) |
| Receive optics | Thorlabs **LA1612-A** plano-convex lens | Focuses the return onto the APD |
| Detector | Menlo Systems **APD210** avalanche photodetector | Sensitivity falls off above about 900 MHz, which is why fc = 900 MHz |
| RX protection | **30 dB** RF attenuator between APD and USRP `RX2` | Model not stated in the paper |

Received optical power was about 150 µW from retroreflective targets and about 10 µW from white non-retroreflective
targets (paper Sec. 7).

### Signal chain

```
 USRP N210 TX/RX ──► bias-tee RF ┐
 DC supply ───────► bias-tee DC ─┴► RF+DC ──► LP638P150 (S05LM38) ──► beam splitter ──► [GVS012 galvo] ──► scene
                                                                         ▲
 USRP N210 RX2 ◄── 30 dB attenuator ◄── APD210 ◄── LA1612-A lens ◄────────┘ (return, reflected by the beam splitter)
```

The USRP transmits a complex tone at `fb = 10 kHz` on an LO at `fc = 900 MHz`, so the laser is intensity-modulated at
`fc + fb`. The receiver mixes the APD output with the same LO and digitizes the 10 kHz IF at 10 MS/s. The phase of the
IF tone is the round-trip phase at 900 MHz.

### Galvo drive

The paper does not name the instrument that drives the GVS012. The capture names record the drive settings, for
example `kingQueen_3v_4v_100hz_1hz` (fast/slow axis amplitude in volts, then fast/slow frequency). The USRP is not
synchronised with the galvo. Scan position is recovered from the data in post-processing (see `2dgalvo/`).

### Laser bias helper

`usrp_n210/LDM90-NDB7775-calculations.py` is a small Tk GUI (needs `pint`). Given the diode's threshold and maximum
current and a 50 Ω RF port, it computes the RF Vpp that keeps `Ibias + Ipk` within the diode's maximum current. Its
defaults (140 to 200 mA, 400 mA max) are for a Thorlabs LDM90 mount with a Nichia NDB7775 diode, not the LP638P150
used in the paper. Enter your own diode's datasheet values before using it.

---

## 2. Host setup

### UHD

* The app needs **UHD 4.x** (it uses `uhd/cal/database.hpp`, added in UHD 4.0) and a C++17 compiler.
  The flowgraphs were saved with GNU Radio 3.10.12.
* Ubuntu: `sudo apt install libuhd-dev uhd-host libboost-all-dev cmake g++`.
* Firmware and FPGA images must match the host UHD version:
  ```bash
  sudo uhd_images_downloader
  uhd_image_loader --args="type=usrp2,addr=192.168.10.3"   # flashes firmware + FPGA, then power-cycle
  ```

### Network

The code expects the N210 at **`192.168.10.3`**. The factory default is `192.168.10.2`; the helper apps `usrp_probe`,
`rx_capture` and `tx_tone`, and the `DeviceConfig` default in `include/usrp/device.hpp`, still use `.2`. Either change
the device address:

```bash
usrp_burn_mb_eeprom --args="addr=192.168.10.2" --values="ip-addr=192.168.10.3"   # then power-cycle
```

or edit `device_args` in `include/apps/full_duplex_run_config.hpp`. Then configure the host NIC:

```bash
sudo ip addr flush dev <iface>
sudo ip addr add 192.168.10.1/24 dev <iface>
sudo ip link set <iface> up
ping 192.168.10.3
uhd_find_devices --args="addr=192.168.10.3"
uhd_usrp_probe   --args="addr=192.168.10.3"     # should list a WBX on both RX and TX
```

Use a dedicated Gigabit port. The lab host used a USB-to-Gigabit-Ethernet adapter. 10 MS/s sc16 is 40 MB/s in
each direction.

* **MTU.** The N210 is 1 GbE, and the standard 1500-byte MTU works. The app requests `recv_frame_size=8192` and
  `send_frame_size=8192`. UHD caps these to what the link supports and may print a warning about it. This is how the
  paper captures were made.
* **Socket buffers.** The app asks for 256 receive and 256 send frames. Raise the kernel limits so UHD gets them:
  ```bash
  sudo sysctl -w net.core.rmem_max=33554432 net.core.wmem_max=33554432
  ```
* **Real-time priority.** `uhd::set_thread_priority_safe()` is called at start-up. Without rtprio permission, UHD prints
  a warning and continues. To allow it, add `@usrp - rtprio 99` to `/etc/security/limits.conf` and put your user in the
  `usrp` group.
* **Disk.** The IQ file grows at 40 MB/s (about 420 MB per 10 s capture). Write to a local SSD. A slow or network
  disk fills the writer queue and causes overflows.

---

## 3. Build

```bash
cd acquisition/usrp_n210
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
```

This builds `build/usrp_full_duplex`. The helper apps (`usrp_probe`, `rx_capture`, `tx_tone`) are commented out in
`CMakeLists.txt`. They are early single-direction tests.

---

## 4. Recording a capture

### Configuration is compiled in

`usrp_full_duplex` takes **no command-line arguments**. Every setting is a default member in
`include/apps/full_duplex_run_config.hpp`. For each capture:

1. Edit `experiment_name` and any other fields that change.
2. Rebuild with `cmake --build build`.
3. Run `./build/usrp_full_duplex` from the directory where `output_dir` (default `data/`, relative) should be created.

| Field | Paper value | Meaning |
|---|---|---|
| `output_dir` | (was a lab server path) | Created if missing. |
| `experiment_name` | e.g. `kingQueen_3v_4v_100hz_1hz` | Free text that goes into the file names. Avoid `_` ambiguity with the tags below. |
| `sample_rate_sps` | `10e6` | Tx and Rx rate. 5e6 was used in early tests. |
| `tx_center_freq_hz`, `rx_center_freq_hz` | `900e6` (and `1000e6` for the dual-frequency unwrapping, Fig. 12) | Independent since commit 9a97a7d. Normally equal. |
| `tx_tone_freq_hz` | `10e3` | The IF `fb`. |
| `tx_amplitude` | `0.5` | Tone amplitude as a fraction of sc16 full scale. |
| `tx_seconds` | `10` (3 to 25 used) | Tx duration. Rx records `tx_seconds + rx_extra_seconds` (0.5 s). |
| `settle_seconds` | `0.02` | Rx samples discarded before writing (200 000 at 10 MS/s). |
| `tx_gain_db` / `rx_gain_db` | see below | WBX range is 0 to 31.5 dB. Larger values are clamped, and the `applied` field shows the clamped value. |
| `tx_ant` / `rx_ant` | `TX/RX` / `RX2` | |
| `rx_enable_dc_offset`, `rx_enable_iq_balance` | `true` | UHD's automatic front-end corrections. Residual IQ imbalance is still removed in software (`sdrtof.iq`). |
| `write_rx_event_csv` | `false` | Also write `rx_events_*.csv` (see Section 6). |

Gains (Tx/Rx, dB) used for the released current captures, read from their JSON files:

| Experiment | Tx | Rx |
|---|---|---|
| 2D galvo, pawn (May 5) | 28 | 10 |
| 2D galvo, king/queen; IQ imbalance (v-groove); music (May 7) | 16 (14 to 18) | 8 |
| LC shutter, Supp. Fig. 1 (Aug 11/12) | 24 | 8 |
| Slanted-edge MTF, Supp. Fig. 2 (Aug 23/25) | 32 (applied 31.5) | 8 |

The comments in the config file give more starting points: `[14, 6]` for an RF loopback with TX shorted to RX through
30 dB (keep Tx low to protect the front end), `[42→31.5, 16]` for non-retroreflective galvo scenes, `28` Tx for
retroreflective targets. older captures did not record gains. Set gains by watching IQ magnitude and clipping (Section 8).

### What happens during a run

1. The app opens the device, sets rate, LO, gain and antenna for Tx and Rx, then re-tunes both LOs (to apply UHD
   calibration tables) and waits 50 ms.
2. The Tx thread starts streaming the continuous-phase tone for `tx_seconds` (wall-clock time).
3. After 150 ms, Rx starts continuous streaming for `tx_seconds + 0.5 s`. The first `settle_seconds` of samples are
   dropped and the rest are written to disk as received.
4. A status line shows elapsed time and file size. At the end, Tx and Rx stats are printed and the JSON is written.

Tx starts about 0.15 s before Rx and stops about 0.35 s before Rx stops, so **the last ~0.35 s of every capture has no
tone**. Drop the tail as well as the head.

### The first ~1.5 s: keep the scene idle

Plan each capture so that nothing moves for the first ~1.5 s. Start the galvo, speaker, power tool or shutter after
that. This period is used by the processing:

* The first ~0.1 to 0.25 s still contains front-end and DC-offset transients after the Rx start. The notebooks skip
  it (`skip_seconds = 0.1` to `0.25`).
* The digital PLL (5 Hz loop bandwidth, `sdrtof.pll`) needs about 1 s to lock. Its output before that is discarded.
* The IQ-imbalance estimate (`sdrtof.iq`, Supp. Fig. 3) is computed from a short calibration segment at the start of
  the capture, so that segment should contain only the stationary tone.

The paper captures follow this protocol. For example, the LC shutter in Supp. Fig. 1(b) is switched on about 2.5 s
into the record. Analyses start at about 1 to 1.5 s.

### Output files 

For each run, `output_dir` gets:

```
rx_iq_sc16_<fs>msps_Fc<txMHz>_Fb<fbkHz>_<experiment_name>_<dur>s.bin
run_metadata_<fs>msps_Fc<txMHz>_Fb<fbkHz>_<experiment_name>_<dur>s.json
rx_events_<same tag>.csv                       (only if write_rx_event_csv = true)
```

* `<fs>`: rate in MS/s, with no decimal places for integers (`10msps`). `<txMHz>` and `<fbkHz>` are truncated to
  integers (`Fc900`, `Fb10`). The Rx LO and fractional values are only in the JSON. `<dur>` is `tx_seconds` rounded.
* **Existing files with the same name are overwritten without warning.** Change `experiment_name` (e.g. `_iter2`)
  between runs.
* `.bin`: raw interleaved little-endian `int16` I, Q, I, Q... (UHD `sc16`), 4 bytes per complex sample, full scale 32768.
  It has no header. `n_samples = file_size / 4`.

---

## 5. Metadata JSON (`run_metadata_*.json`)

Written once at the end of a run. All numbers are plain JSON numbers.

| Field | Meaning |
|---|---|
| `run.experiment_name` | `experiment_name` from the config. |
| `run.started_utc`, `run.finished_utc` | `YYYYMMDD_HHMMSS`, UTC, host clock. |
| `files.directory` | Output directory reference (see note). |
| `files.iq_bin` | IQ file reference (see note). |
| `files.rx_events_csv` | Events CSV reference. It is filled in even when `write_rx_event_csv` is false, in which case the file does not exist. |
| `files.metadata_json` | This file's own reference. |
| `requested.*` | The config values as asked for: `sample_rate_sps`, `tx_center_freq_hz`, `rx_center_freq_hz`, `tx_tone_freq_hz`, `tx_gain_db`, `rx_gain_db`, `tx_amplitude`, `tx_seconds`, `rx_capture_seconds` (= tx + 0.5), `settle_seconds`, `block_samps` (Rx write block, 262144 at 10 MS/s), `write_rx_event_csv`, `write_full_rx_metadata`, `device_args`, `clock_source` (`internal`), `time_source` (`none`), `tx_ant`, `rx_ant`. |
| `applied.*` | Read back from UHD after setup: `sample_rate_sps` (Rx), `tx_center_freq_hz`, `rx_center_freq_hz`, `tx_gain_db`, `rx_gain_db` (clamped to the WBX range), `tx_ant`, `rx_ant`. **Use these in preference to `requested`.** |
| `capture.iq_format` | Always `"sc16"`. |
| `capture.bytes_per_complex_sample` | Always `4`. |
| `capture.iq_file_bytes` | Size of the `.bin` on disk. |
| `capture.rx_samples_written` | Samples **received**, *including* the `settle_seconds` samples that were discarded. In every current capture this is the file length + 200 000. Use `iq_file_bytes / 4` for the file length. |
| `capture.estimated_rx_seconds_written` | `rx_samples_written / sample_rate_sps`. Includes the discarded samples too. |
| `tx_stats.sends`, `.samples` | Number of `send()` calls and samples transmitted. |
| `tx_stats.underflows`, `.sequence_errors`, `.timeouts` | From the async Tx monitor and from sends that returned 0. All are 0 in the released captures. |
| `rx_stats.blocks`, `.samples` | Number of Rx write blocks and samples received. |
| `rx_stats.overflows`, `.timeouts`, `.other_errors` | Counted per `recv()` call. All are 0 in the released captures. |
| `rx_stats.metadata_rows` | Rows written to `rx_events_*.csv` (0 when it is disabled). |

**`files.*` paths.** These are not absolute. The app keeps the part of `output_dir` after a `server_mount` component
(`/…/server_mount/May07/music/` → `May07/music/…`), or `output_dir` itself if that is relative (default `data/…`). In
the paper-era files they are relative to the lab's data root (e.g. `"May06/2dgalvo/rx_iq_sc16_….bin"`), which does not
exist in this release. Captures from before 2026-06-01 (e.g. the May 5 pawn runs) used only the last directory
component (`"2dgalvo/…"`). **`sdrtof.io` ignores these fields** and looks for the `.bin` next to the JSON, matching on
the shared tag. Keep the `.bin` and `.json` of a run in the same folder and do not rename one without the other.

---

## 6. Older captures

Captures made before May 2026 (the tuning fork, Hackzall, fan and "Mary" files in the data set) were written by an
earlier version of the app. They have a `rx_meta_*.csv` instead of the JSON file. The CSV only lists UHD errors, so it is
usually empty, and the settings are in the file name: `rx_iq_sc16_<fs>msps_TxRxFb_<tx MHz>_<rx MHz>_<fb kHz>_<name>_<dur>s.bin`.
The `.bin` format is the same. `sdrtof.open_capture` reads both kinds.

---

## 7. Loading a new capture

Run from the release root, or install the `sdrtof` package:

```python
import numpy as np
import sdrtof

# Either the .bin or the run_metadata_*.json works; the other file is found in the same folder.
cap = sdrtof.open_capture("data/run_metadata_10msps_Fc900_Fb10_myscene_10s.json")
print(cap)   # Capture(rx_iq_sc16_…bin: fs=10 MS/s, fc=900 MHz, fb=10 kHz, 10.48 s, meta=run_metadata_…json)

# Complex64 in [-1, 1). Memory-mapped, so only the requested window is read.
iq, cap = sdrtof.load_iq(cap.bin_path, t_start=0.25, duration=10.0)
print(cap.meta["applied"], cap.meta["rx_stats"]["overflows"])

print("peak |I|,|Q| =", np.abs(iq.real).max(), np.abs(iq.imag).max())   # clipping check

y, fs_d = sdrtof.decimate(iq, cap.fs)                        # 10 MS/s -> 156.25 kS/s, 20 kHz BW (paper chain)
_, phase = sdrtof.process_phase_pll(y, fs_d, cap.fb, loop_bw=5.0)
phase = phase[int(1.0 * fs_d):]                              # drop the PLL lock interval
depth_m = sdrtof.phase_to_depth(phase, cap.tx_freq, cap.fb)
```

The experiment folders (`2dgalvo/`, `music/`, `scan-1d/`, ...) contain the complete pipelines for each figure.

---

## 8. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `O` printed on the console, `rx_stats.overflows > 0` | Rx samples were dropped because the host did not keep up. The capture has gaps and the phase jumps, so record it again. Fixes: raise `net.core.rmem_max`, use a dedicated NIC, write to a local SSD, close other heavy processes, allow rtprio. As a last resort, lower `sample_rate_sps` to 5e6. |
| `U` printed, `tx_stats.underflows > 0` | The Tx buffer ran dry, so the modulation stopped briefly and the phase reference is broken at that point. Same fixes, plus `wmem_max`. |
| `S` / `sequence_errors > 0` | Packets were lost or reordered on the link. Check the cable and NIC, and do not share the link with other traffic. |
| `No UHD Devices Found` | The host interface has no 192.168.10.x address, or the device is still at `.2`. Re-run the network steps. |
| Firmware/FPGA compatibility error | Run `uhd_images_downloader` and `uhd_image_loader` for the installed UHD, then power-cycle. |
| Phase drifts at the start, or the depth trace settles over the first second | This is the PLL lock time and is expected. Keep the scene idle for the first ~1.5 s and drop that segment. A narrower `loop_bw` locks more slowly. |
| Tone missing at the end | The last ~0.35 s of the Rx record has no Tx (see Section 4). |
| Clipping: \|I\| or \|Q\| near 1.0 in `load_iq` output, flat-topped IQ, harmonics of 10 kHz in the spectrum, distorted (non-circular) IQ plot | Too much RF at RX2. Lower `rx_gain_db` first, then `tx_gain_db`. Keep the 30 dB attenuator in line. Retroreflectors at short range clip easily (the MTF runs used Rx 8 dB). Keep the peak below about 0.5 to 0.7 of full scale. |
| Very small IQ circle, noisy phase | Not enough signal (non-retroreflective target, about 10 µW at the APD). Raise `tx_gain_db` (max 31.5), check alignment and APD focus, then raise `rx_gain_db`. |
| IQ trace is an ellipse | IQ imbalance in the receiver. Correct it in software with `sdrtof.estimate_iq_correction` / `apply_iq_correction`. |
| Large DC spike or LO leakage at 0 Hz | Expected for a direct-conversion receiver. The 10 kHz IF keeps the signal away from DC. Leave `rx_enable_dc_offset` on. |
| Overwrote a capture | Output names depend only on the config values. Change `experiment_name` for every run. |

Never connect the USRP TX port directly to RX without at least 30 dB of attenuation, and keep Tx gain low (about 14 dB)
for RF loopback tests.

---

## 9. GNU Radio flowgraphs (live demo)

`gnuradio/` has two GNU Radio Companion 3.10 flowgraphs that use the same signal chain for live monitoring. They do not
write `.bin`/JSON captures. Use the C++ app for data.

| File | What it does |
|---|---|
| `test0_usrp_audio_demo.grc` / `.py` | **Live audio from a vibrating surface.** 10 MS/s at 900 MHz. Tx is a 10 kHz complex tone (`tx_amp` 0.1). Rx is multiplied by the conjugate of the same tone, decimated 10 → 5 → 5 (10 MS/s → 40 kS/s), passed through `complex_to_arg` (wrapped phase), AGC, and resampled 6/5 to 48 kHz for the sound card. Optional WAV recording (`record_enable`, `record_dir`, `record_basename`). QT sliders for Tx/Rx gain (0 to 31.5 dB) and `fb` (1 to 20 kHz). No PLL or unwrapping, so use small vibrations. Marked "under testing" in the source commit. |
| `test0_usrp.grc` | Earlier loopback/monitoring flowgraph. 2 MS/s at 900 MHz, `fb` 10 kHz, Tx 28 dB / Rx 10 dB. Decimates /8/4/2, then shows phase, DC-blocked phase waterfall and audio sinks. The embedded Python block `test0_usrp_epy_block_0.py` writes the phase to `output.wav` when the flowgraph stops (needs `soundfile`). |
| `test0_usrp.py` | Generated code from an **older** revision of `test0_usrp.grc`, without the audio and WAV blocks. Regenerate it with `grcc test0_usrp.grc` or open the `.grc` in GRC. |

Run them with:

```bash
sudo apt install gnuradio            # 3.10 with gr-uhd
pip install soundfile                # only for the epy WAV writer
cd acquisition/gnuradio
gnuradio-companion test0_usrp_audio_demo.grc      # or: python3 test0_usrp_audio_demo.py
```

Both flowgraphs use `addr=192.168.10.3` and `pc_clock` time sync.
