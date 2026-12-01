# SDR-ToF

Code and data for **SDR-ToF: Million Optical Depth Samples per Second Using Software-Defined Radio**
(Bhaskara\*, Sirikonda\*, Vengurlekar\*, Kim, Lazarro, Jayasuriya, Pediredla; ACM Transactions on Graphics 45(6), SIGGRAPH Asia 2026).
[Paper](https://doi.org/10.1145/3842565) · [Project page](https://risclab-dartmouth.org/sdr-tof/)

SDR-ToF measures depth from the phase of an intensity-modulated laser. A USRP N210 sends a 900 MHz carrier plus a 10 kHz tone
to the laser and records the photodiode signal at 10 MS/s. The phase of the received tone gives depth.

This repository has three parts:

| Folder | What it is |
|---|---|
| `acquisition/` | Hardware list and software to record captures with a USRP N210 |
| `sdrtof/` | Python package that processes captures (decimation, PLL, depth, audio, scans) |
| `tutorials/` | Notebooks that run the package on example captures and make figures |

The example captures are on Zenodo: [doi:10.5281/zenodo.24725792](https://doi.org/10.5281/zenodo.24725792).

## Run the tutorials

```bash
pip install -r requirements.txt
python scripts/fetch_data.py          # downloads about 2.7 GB of captures from Zenodo
cd tutorials
jupyter lab
```

Run the notebooks from inside `tutorials/`. Each one starts with a short description of what it does. They are saved with
their results, so you can read them without running anything. Figures have axes and labels. The important ones, and any
audio files, are also saved in `tutorials/outputs/<notebook name>/`.

| Notebook | What it shows | Data folder |
|---|---|---|
| `00_load_and_inspect` | Open a capture, look at the I/Q signal, convert phase to depth | `power-tools` |
| `01_audio_reconstruction` | Recover audio from a speaker cone, compare with a microphone, save a WAV | `music` |
| `02_tuning_fork` | Strike time, ringing frequency and decay time of a 512 Hz tuning fork | `tuning-fork` |
| `03_hackzall` | Displacement, velocity and stroke rate of a reciprocating saw | `power-tools` |
| `04_line_scan_fan` | 1D galvo scan of a spinning fan: depth along a line over time | `scan-1d` |
| `05_galvo_2d_scan` | 2D galvo scan of a chess king and queen: depth image | `2dgalvo` |
| `06_interstellar_demo` | Microphone and SDR-ToF recordings in open air and in a vacuum chamber | `demo-interstellar` |

Each notebook ends with a check cell. It compares its result with a value we know: the audio against the WAV we made earlier,
the fork against its marked 512 Hz, the fan and chess images against the images we made earlier from the same captures.
`python -m pytest tests` runs the package's own tests (about 10 s).

## Data

`python scripts/fetch_data.py --list` shows every file and its size. You can fetch one folder at a time, for example
`python scripts/fetch_data.py music`.

| Folder | Capture | Length |
|---|---|---|
| `music/direct_mary` | Speaker playing "Mary had a little lamb", laser on the cone | 10 s |
| `tuning-fork` | 512 Hz tuning fork, struck once | 25 s |
| `power-tools/hackzall_fig8e-h_fig1a` | Hackzall reciprocating saw | 10 s |
| `scan-1d/fan_blade` | Fan blade, 1D galvo scan at 200 Hz | 10 s |
| `2dgalvo/king_queen` | Chess king and queen, 2D galvo scan | 10 s |
| `demo-interstellar` | Finished audio and video of the vacuum chamber demo (not raw captures) | 9 to 27 s |

A capture is a `.bin` file of interleaved int16 I/Q samples (4 bytes per complex sample, full scale 32768) with a metadata
file next to it (`.csv` or `.json`). `sdrtof.open_capture(path)` reads the sample rate, carrier and tone frequency;
`sdrtof.load_iq(path, t_start, duration)` loads a time window without reading the whole file.

```python
import sdrtof
path = "tuning-fork/rx_iq_sc16_10msps_TxRxFb_900_900_10_512hz_iter1_25s.bin"
print(sdrtof.open_capture(path))
x, cap = sdrtof.load_iq(path, t_start=1.0, duration=2.0)   # complex samples
```

The `demo-interstellar` audio is from a film soundtrack and is included only as a short research demonstration.

## Package

`sdrtof` also has modules for IQ-imbalance correction (`iq`), phase unwrapping (`unwrap`) and slanted-edge resolution
(`mtf`). They have tests but no tutorial yet.

## Record your own data

See [`acquisition/README.md`](acquisition/README.md): parts list, USRP setup, building the capture app, and the file formats.
The laser is class 3B. Use eye protection.

## License

MIT for the code (see `LICENSE`). The data on Zenodo is CC-BY 4.0.
