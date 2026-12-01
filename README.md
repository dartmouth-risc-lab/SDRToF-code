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

<p align="center"><img src="docs/img/05_kingqueen.png" width="85%" alt="Depth image of a chess king and queen measured with SDR-ToF"></p>

**SDR-ToF turns an off-the-shelf software-defined radio and a laser diode into a depth sensor that measures distance a million
times per second.** It is fast enough to hear sound from a vibrating surface, watch a tuning fork ring, and scan a
spinning fan.

This repository has everything needed to try it:

- 📦 **Example data**: real captures from the paper, downloaded with one command (about 2.7 GB)
- 📓 **Seven tutorials**: notebooks that turn the raw captures into sound, motion and depth images
- 🛠️ **Hardware guide**: parts list and capture software, for building your own

---

## 🚀 Get started in 3 steps

```bash
# 1. Get the code and install the Python packages
git clone https://github.com/dartmouth-risc-lab/SDRToF-code.git
cd SDRToF-code
pip install -r requirements.txt

# 2. Download the example data from Zenodo (about 2.7 GB; add a folder name, e.g. "music", to get one example only)
python scripts/fetch_data.py

# 3. Open the tutorials
cd tutorials
jupyter lab
```

> **Just want to look?** The notebooks are saved with their results. Click any of them below to read them on GitHub
> without installing anything.

---

## 📓 Tutorials

Each notebook takes under a minute to run. Each one ends with a check that compares its result with a known value.

<table>
<tr>
<td width="50%" valign="top">
<b><a href="tutorials/00_load_and_inspect.ipynb">00 · Load and inspect a capture</a></b><br>
<b>Start here.</b> Open a raw capture, look at the radio signal, and convert its phase to depth.<br>
<sub>Data: <code>power-tools</code></sub>
</td>
<td width="50%" valign="top">
<b><a href="tutorials/01_audio_reconstruction.ipynb">01 · Hear sound with a laser</a></b><br>
Recover a song from a speaker cone's motion, compare it with a microphone, and save it as a WAV file.<br>
<sub>Data: <code>music</code></sub><br>
<img src="docs/img/01_audio.png" alt="Spectrograms: microphone vs SDR-ToF">
</td>
</tr>
<tr>
<td valign="top">
<b><a href="tutorials/02_tuning_fork.ipynb">02 · Tuning fork</a></b><br>
Find the moment a 512 Hz tuning fork is struck, then measure how it rings and how fast it fades.<br>
<sub>Data: <code>tuning-fork</code></sub><br>
<img src="docs/img/02_fork.png" alt="Tuning fork strike">
</td>
<td valign="top">
<b><a href="tutorials/03_hackzall.ipynb">03 · Power saw</a></b><br>
Measure the blade's displacement, speed and stroke rate on a running reciprocating saw.<br>
<sub>Data: <code>power-tools</code></sub><br>
<img src="docs/img/03_hackzall.png" alt="Saw blade displacement and velocity">
</td>
</tr>
<tr>
<td valign="top">
<b><a href="tutorials/04_line_scan_fan.ipynb">04 · Scan a spinning fan</a></b><br>
Sweep the laser along a line 200 times a second and image a moving fan blade.<br>
<sub>Data: <code>scan-1d</code></sub><br>
<img src="docs/img/04_fan.png" width="45%" alt="Depth image of a spinning fan">
</td>
<td valign="top">
<b><a href="tutorials/05_galvo_2d_scan.ipynb">05 · 2D depth image</a></b><br>
Steer the laser with mirrors across a chess king and queen and build a depth image (shown at the top of this page).<br>
<sub>Data: <code>2dgalvo</code></sub>
<br><br>
<b><a href="tutorials/06_interstellar_demo.ipynb">06 · A microphone that works in a vacuum</a></b><br>
In a vacuum chamber the microphone loses 30 dB of sound. SDR-ToF reads the speaker directly and loses less than 2 dB.<br>
<sub>Data: <code>demo-interstellar</code></sub><br>
<img src="docs/img/06_vacuum.png" width="70%" alt="Level drop in vacuum">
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
<summary><b>What is in the data download?</b></summary>
<br>

`python scripts/fetch_data.py --list` shows every file. Download one folder with, for example,
`python scripts/fetch_data.py music`.

| Folder | What was recorded | Length | Size |
|---|---|---|---|
| `music/` | A speaker playing "Mary had a little lamb", with the laser on the speaker cone, plus a microphone recording | 10 s | 0.4 GB |
| `tuning-fork/` | A 512 Hz tuning fork, struck once | 25 s | 1.0 GB |
| `power-tools/` | A Hackzall reciprocating saw | 10 s | 0.4 GB |
| `scan-1d/` | A fan blade, scanned along a line at 200 Hz | 10 s | 0.4 GB |
| `2dgalvo/` | A chess king and queen, scanned in 2D | 10 s | 0.4 GB |
| `demo-interstellar/` | Finished audio and video of the vacuum-chamber demo (not raw captures) | 9 to 27 s | 36 MB |

The data is also on Zenodo: [doi:10.5281/zenodo.24725792](https://doi.org/10.5281/zenodo.24725792) (CC-BY 4.0).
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

- **A notebook says a file is missing.** Run `python scripts/fetch_data.py` from the repository's top folder, then start
  Jupyter from inside `tutorials/`.
- **The download stopped part way.** Run the same command again. Files that are already complete and pass the checksum
  are skipped.
- **Not enough disk space.** Download only the folder you need, for example `python scripts/fetch_data.py tuning-fork`.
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
