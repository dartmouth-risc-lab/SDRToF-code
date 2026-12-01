<h1 align="center">SDR-ToF</h1>
<p align="center"><b>Million Optical Depth Samples per Second Using Software-Defined Radio</b></p>
<p align="center">
Ramchander Rao Bhaskara* · Dhawal Sirikonda* · Omkar Vengurlekar* · Juhyeon Kim · Joseph Lazarro · Suren Jayasuriya · Adithya Pediredla<br>
<i>ACM Transactions on Graphics 45(6), SIGGRAPH Asia 2026</i> &nbsp;·&nbsp; *equal contribution
</p>

<p align="center">
  <a href="https://doi.org/10.1145/3842565"><img src="https://img.shields.io/badge/Paper-ACM%20TOG-blue" alt="Paper"></a>
  <a href="https://risclab-dartmouth.org/sdr-tof/"><img src="https://img.shields.io/badge/Project-page-green" alt="Project page"></a>
  <a href="https://doi.org/10.5281/zenodo.24725792"><img src="https://img.shields.io/badge/Data-Zenodo-1682D4" alt="Data on Zenodo"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Code-MIT-lightgrey" alt="MIT license"></a>
</p>


<p align="center">
  <a href="docs/media/vacuum_demo.mp4"><img src="docs/img/hero_vacuum_demo.gif" width="90%" alt="Demo: a speaker in a vacuum chamber. The microphone goes silent; SDR-ToF still hears the music."></a><br>
  <sub><b>A microphone that works in a vacuum.</b> SDR-ToF aims a laser at the speaker and reads its vibration optically.
  Once the air is pumped out, the microphone (left spectrogram) goes quiet, but SDR-ToF (right) still hears the music.
  <a href="docs/media/vacuum_demo.mp4">▶ Watch with sound</a></sub>
</p>

<p align="center"><img src="docs/img/teaser.jpg" width="95%" alt="SDR-ToF overview: a software-defined radio drives a laser and reads back the reflected light; applications include displacement sensing, a visual microphone, structural damping, and 1D and 2D depth scans"></p>

**SDR-ToF turns an off-the-shelf software-defined radio and a laser diode into a depth sensor that measures distance a million
times per second.** The radio sends a signal to the laser, a photodiode picks up the reflected light, and the same radio
reads the signal back. The phase delay gives the depth. That is fast enough to hear sound from a vibrating surface,
watch a tuning fork ring, follow a power saw's blade, and scan moving objects.

This repository has everything needed to try it:

- 📦 **Data**: the raw captures behind the paper's figures, 18 experiments. Download only the ones you want
- 📓 **Seven tutorials**: notebooks that turn the raw captures into sound, motion and depth images
- 🛠️ **Hardware guide**: parts list and capture software, for building your own

---

## 🚀 Get started in 3 steps

```bash
# 1. Get the code and install the Python packages
git clone https://github.com/dartmouth-risc-lab/SDRToF-code.git
cd SDRToF-code
pip install -r requirements.txt

# 2. Download the data the tutorials use (about 2.7 GB)
python scripts/fetch_data.py --tutorials

# 3. Open the tutorials
cd tutorials
jupyter lab
```

> **Just want to look?** The notebooks are saved with their results. Click any of them below to read them on GitHub
> without installing anything.

---

## 📓 Tutorials

Each card shows the experiment setup and what the notebook recovers. Each notebook runs in under a minute and ends
with a check against a known value.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/img/00_setup.jpg" alt="SDR-ToF schematic and hardware prototype"><br>
<b><a href="tutorials/00_load_and_inspect.ipynb">00 · Load and inspect a capture</a></b> &nbsp;<sub>⭐ start here</sub><br>
How the prototype is wired, then open a raw capture, look at the radio signal, and turn its phase into depth.<br>
<sub>Data: <code>power-tools_hackzall</code></sub>
</td>
<td width="50%" valign="top">
<img src="docs/img/01_audio.jpg" alt="Laser aimed at a speaker (direct) and at a chip bag next to it (indirect)"><br>
<b><a href="tutorials/01_audio_reconstruction.ipynb">01 · Hear sound with a laser</a></b><br>
Recover a song from the vibration of a speaker cone, compare it with a microphone, and save it as a WAV file.<br>
<sub>Data: <code>music_direct_mary</code> &nbsp;·&nbsp; the chip-bag captures are in <code>music_indirect_*</code></sub>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/img/02_fork.jpg" alt="Laser dot on a 512 Hz tuning fork and its vibration after a hit"><br>
<b><a href="tutorials/02_tuning_fork.ipynb">02 · Tuning fork</a></b><br>
Find the moment a 512 Hz tuning fork is struck, then measure how it rings and how fast it fades.<br>
<sub>Data: <code>tuning-fork_512hz</code></sub>
</td>
<td valign="top">
<img src="docs/img/03_hackzall.jpg" alt="Laser dot on a Hackzall saw blade, with recovered displacement and velocity"><br>
<b><a href="tutorials/03_hackzall.ipynb">03 · Power saw</a></b><br>
Measure the blade's displacement, speed and stroke rate on a running reciprocating saw.<br>
<sub>Data: <code>power-tools_hackzall</code></sub>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/img/04_fan.jpg" alt="A rotating blade crossed by a 1D scan line, and the depth along the line over time"><br>
<b><a href="tutorials/04_line_scan_fan.ipynb">04 · Scan a spinning fan</a></b><br>
Sweep the laser along a line 200 times a second. The rotating blade shows up as a spiral in depth over time.<br>
<sub>Data: <code>scan-1d_fan_blade</code></sub>
</td>
<td valign="top">
<img src="docs/img/05_chess.jpg" alt="Chess pieces: photo, measured intensity and measured depth"><br>
<b><a href="tutorials/05_galvo_2d_scan.ipynb">05 · 2D depth image</a></b><br>
Steer the laser with two mirrors across chess pieces and build intensity and depth images.<br>
<sub>Data: <code>2dgalvo_king_queen</code> &nbsp;·&nbsp; the pawn is <code>2dgalvo_pawn</code></sub>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/img/06_vacuum.jpg" alt="Speaker inside a sealed vacuum chamber; microphone spectrogram is faint, SDR-ToF spectrogram is strong"><br>
<b><a href="tutorials/06_interstellar_demo.ipynb">06 · A microphone that works in a vacuum</a></b><br>
With the air pumped out, the microphone loses 30 dB. SDR-ToF reads the speaker optically and loses less than 2 dB.<br>
🔊 Listen: &nbsp;open air <a href="docs/media/A_mic_noVac_14.60s.mp3">microphone</a> · <a href="docs/media/A_sdrP_noVac_14.60s.mp3">SDR-ToF</a>
&nbsp;|&nbsp; vacuum <a href="docs/media/B_mic_vac_9.20s.mp3">microphone</a> · <a href="docs/media/B_sdrP_vac_9.20s.mp3">SDR-ToF</a><br>
<sub>Data: <code>demo-interstellar</code></sub>
</td>
<td valign="top">
<b>More data, no tutorial yet</b><br>
The Zenodo record also has the second tuning fork (426 Hz), the multi-tool, the chip-bag and guitar recordings,
phase unwrapping, the "26" target, the rotating fan behind a cube and cylinder, and the supplementary experiments.
Each comes with the original analysis notebook. See <a href="#-more-information">What data is available</a> below.
</td>
</tr>
</table>


---

## 📚 More information

Click a heading to expand it.

<details>
<summary><b>How does SDR-ToF work?</b></summary>
<br>

A USRP N210 radio drives a laser diode with a 900 MHz signal plus a small 10 kHz tone. Light bounces off the scene and
returns to a photodiode, and the radio records it 10 million times per second. The **phase** of the returned tone is
proportional to the distance the light travelled:

```
depth = c · phase / (4π · frequency)        one full phase cycle = 16.7 cm at 900 MHz
```

The Python package `sdrtof` does the processing:

```
raw I/Q (10 MS/s) → fix I/Q imbalance → downsample → phase-locked loop → phase → depth
```

Details are in Section 3 of the [paper](https://doi.org/10.1145/3842565).
</details>

<details>
<summary><b>What data is available, and how do I download only part of it?</b></summary>
<br>

The data is on Zenodo ([doi:10.5281/zenodo.24725792](https://doi.org/10.5281/zenodo.24725792)) as **one zip per
experiment**, so you can download only what you are interested in. Each zip has the raw capture(s), their metadata,
the original analysis notebook and reference figures.

```bash
python scripts/fetch_data.py --list                        # all experiments, sizes and paper figures
python scripts/fetch_data.py tuning-fork_512hz             # one experiment
python scripts/fetch_data.py music                         # every experiment whose name starts with "music"
python scripts/fetch_data.py --all                         # everything (about 14 GB)
```

The script checks every file and unpacks it where the tutorials expect it. You can also download a zip from Zenodo by
hand and unzip it inside the repository folder.

| Experiment | Paper | What was recorded | Size |
|---|---|---|---|
| `music_direct_mary` | Fig. 7(b) | Speaker playing 'Mary had a little lamb', laser on the cone; laptop-microphone reference | 0.42 GB |
| `music_direct_guitar` | Fig. 7(b), Supp. Figs. 4-5 | Speaker playing guitar notes C-A, laser on the cone; static capture; spectral-gating notebook | 0.84 GB |
| `music_indirect_mary` | Fig. 7(c) | 'Mary had a little lamb' recovered indirectly from an object near the speaker; static capture | 0.84 GB |
| `music_indirect_guitar_chipbag` | Fig. 7(c) | Guitar recovered from a chip bag next to the speaker; static capture | 0.56 GB |
| `tuning-fork_426hz` | Fig. 7(a) | 426 Hz tuning fork, laser on the tip (iter0) and the middle (iter1) | 2.04 GB |
| `tuning-fork_512hz` | Fig. 1(c) | 512 Hz tuning fork struck once (structural damping) | 1.02 GB |
| `power-tools_multitool` | Fig. 8(a-d) | Milwaukee Multi-Tool (~300 Hz) | 0.22 GB |
| `power-tools_hackzall` | Fig. 8(e-h), Fig. 1(a) | Hackzall reciprocating saw (~50 Hz) | 0.42 GB |
| `scan-1d_fan_blade` | Fig. 9, Fig. 1(d) | Spinning fan blade, 1D galvo line scan at 200 Hz | 0.42 GB |
| `scan-1d_phase_unwrap_temporal` | Fig. 12(a-c) | Temporal phase unwrapping | 0.42 GB |
| `scan-1d_three_reflectors_dual_freq` | Fig. 12(d-f) | Three reflectors scanned at 900 and 1000 MHz (dual-frequency unwrapping) | 0.89 GB |
| `2dgalvo_pawn` | Fig. 10 (top) | 2D galvo scan of a chess pawn | 0.83 GB |
| `2dgalvo_king_queen` | Fig. 10 (bottom) | 2D galvo scan of a chess king and queen | 0.43 GB |
| `2dgalvo_fan_cube_circle` | Fig. 11, Fig. 1(f) | 2D galvo scan of a rotating fan next to a cube and a cylinder | 0.83 GB |
| `2dgalvo_target_26` | Fig. 1(e) | 2D galvo scan of a '26' target (5 MS/s) | 0.11 GB |
| `supp_amplitude_vs_phase` | Supp. Fig. 1 | Liquid-crystal shutter at 10 Hz and 100 Hz: phase ignores amplitude changes | 1.76 GB |
| `supp_lateral_resolution` | Supp. Fig. 2 | Slanted-edge scans along the fast (x) and slow (y) galvo axes (MTF50) | 1.49 GB |
| `demo-interstellar` | Demo video | Optical microphone in a vacuum chamber: finished audio and video (not raw captures) | 0.04 GB |

Not included: the long PLL-drift and calibration recordings (Figs. 4–6, 13, 14).

</details>

<details>
<summary><b>Loading a capture in your own code</b></summary>
<br>

A capture is a `.bin` file of raw samples with a small metadata file (`.csv` or `.json`) next to it. The samples are
interleaved 16-bit I and Q values, 4 bytes per sample.

```python
import sdrtof

path = "tuning-fork/rx_iq_sc16_10msps_TxRxFb_900_900_10_512hz_iter1_25s.bin"
print(sdrtof.open_capture(path))                           # sample rate, carrier, tone frequency, length
x, cap = sdrtof.load_iq(path, t_start=1.0, duration=2.0)   # loads only this 2 s window
```

Skip the first ~1.5 s of every capture, while the radio starts up and the phase-locked loop locks.
</details>

<details>
<summary><b>Build your own SDR-ToF and record data</b></summary>
<br>

[`acquisition/README.md`](acquisition/README.md) has the parts list, USRP setup, the C++ capture program, and GNU Radio
flowgraphs for live demos. Your captures load with the same `sdrtof.load_iq`.

> ⚠️ **Laser safety:** the laser diode is Class 3B and not eye-safe. Wear rated eye protection and enclose the beam.
</details>

<details>
<summary><b>What is in this repository?</b></summary>
<br>

```
acquisition/   hardware list and capture software for the USRP N210
sdrtof/        Python package: loading, I/Q correction, filters, PLL, depth, audio, scans
tutorials/     the seven notebooks above
tests/         automated tests for the package  (run: python -m pytest tests)
scripts/       fetch_data.py downloads the data from Zenodo
docs/img/      pictures for this page
```

`sdrtof` also has modules for phase unwrapping (`unwrap`) and lateral resolution (`mtf`). They have tests but no
tutorial yet.
</details>

<details>
<summary><b>Troubleshooting</b></summary>
<br>

- **A notebook says a file is missing.** Run `python scripts/fetch_data.py --tutorials` from the repository's top folder, then start
  Jupyter from inside `tutorials/`.
- **The download stopped part way.** Run the same command again. Files that are already complete and pass the checksum
  are skipped.
- **Not enough disk space.** Download only the experiments you need, for example `python scripts/fetch_data.py tuning-fork_512hz`.
</details>

---

## 📝 Citation

If you use this code or data, please cite:

```bibtex
@article{bhaskara2026sdr,
  title={SDR-ToF: Million Optical Depth Samples per Second Using Software-Defined Radio},
  author={Bhaskara, Ramchander Rao and Sirikonda, Dhawal and Vengurlekar, Omkar and Kim, Juhyeon and Lazarro, Joseph and Jayasuriya, Suren and Pediredla, Adithya},
  journal={ACM Transactions on Graphics (TOG)},
  volume={45},
  number={6},
  pages={1--19},
  year={2026},
  publisher={ACM, New York, NY, USA}
}
```

## License

The code is MIT-licensed (see [`LICENSE`](LICENSE)). The data on Zenodo is CC-BY 4.0. The `demo-interstellar` audio
comes from a film soundtrack and is included only as a short research demonstration.
