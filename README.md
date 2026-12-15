# DotDuet

**Compare two numbers by touch, one changed digit at a time.** Four RISC-V I/O cores on the Baochip-1x generate two aligned rows of Braille and a separate row of change markers. The panel updates on one latch pulse. If half a pair goes missing, the previous comparison stays on display.

[Dabao Hackathon](https://crossbar-inc.com/pages/dabao-hackathon) · Webnomous, LLC · BIO I/O engine and tooling · **Simulator only**

![BIO-sim output for 131.75 and 431.75. Only the hundreds digit has changed. Below the rows are the measured clock, change and latch signals.](examples/panel.svg)

[**Download the interactive replay**](https://github.com/webnomous/dotduet/raw/refs/heads/main/DotDuet.html) and open the HTML file locally. No installation or network needed after download. Try **Missing second half**, then **Four queued pairs**. Reset the timeline, step through the latches, or scrub the pin traces. A [text walkthrough](examples/transcript.md) is available too.

## Where the idea came from

In a [Webnomous OCR experiment](https://www.webnomous.com/research), tilting a fictional invoice changed a reading from 131.75 to 431.75. A person comparing two numbers can lose their place or end up comparing an old row against a new one. DotDuet keeps the two readings together. Only positions where the digits differ are marked, without changing the Braille characters.

The experiment supplies the example, not a live camera feed. The input can come from any two sources. The panel is a digital model. The bus has been tested on the open BIO RTL. The tactile interface still needs a physical driver and feedback from Braille readers.

## Run it

Python 3.9 or later is enough to assemble all four binaries, decode the included captures, and regenerate the replay.

```sh
python3 dotduet.py build
python3 -m unittest discover -s tests -v
python3 dotduet.py view
```

Open `build/viewer.html` for the captured traces. For a **new RTL run**, put Baochip's [BIO-sim](https://github.com/baochip/bio-sim) in a sibling directory. Its build needs Verilator, a C++ toolchain, Make, curl and compression libraries. [Exact build notes](BUILD.md) include the local Apple silicon setup and a Linux path. DotDuet does not require Zig, a RISC-V compiler, board access or a cloud service.

```sh
# Run once, from the root of a fresh DotDuet checkout
git clone https://github.com/baochip/bio-sim.git ../bio-sim
git -C ../bio-sim checkout 7e9c9615e1c900c7ddae1c4645a87078b217abc3
make -C ../bio-sim build
python3 dotduet.py run 131.75 431.75
```

```text
  1   131.75 / 431.75   latch 13347   changed cells 2
      ⠀⠼⠁⠉⠁⠲⠛⠑
      ⠀⠼⠙⠉⠁⠲⠛⠑
      ⠀⠀⠿⠀⠀⠀⠀⠀
  1 latch(es)   0 reject edge(s)   pending 0   error 0
```

The last line of dots is the change rail. Cell indices start at zero, so cell 2 is the hundreds digit. Try other amounts with two decimals, from 0.00 to 999.99. The host accepts up to four pairs per run.

```sh
python3 dotduet.py run 41.09 41.10 47.30 47.30
python3 dotduet.py decode build/custom.log
python3 dotduet.py examples
python3 dotduet.py test
```

Open `build/custom.html` for your own numbers. To use a different checkout, add `--sim /path/to/bio-sim`. The output directory also holds the simulator commands, raw log, assembled words and readable assembly listings. For a single capture without the Python driver, run the following after the build step.

```sh
(cd build && ../../bio-sim/build/bio_sim sample.json > sample.log)
python3 dotduet.py decode build/sample.log
```

## What runs on the four cores

The host sends **two 32-bit words**. It never sends dot patterns, a difference mask or a clock waveform.

| Core | Program | What it does |
|---|---|---|
| 0 | 160 bytes | Checks the tags, order and ten decimal nibbles. Sends rows A and B and their bitwise difference through FIFOs 1, 2 and 3. |
| 1 | 424 bytes | Packs the reference row into two registers and signals readiness. |
| 2 | 444 bytes | Packs the candidate row and passes the readiness signal to core 3 once both workers are ready. |
| 3 | 292 bytes | Builds the separate position markers, releases both workers at a clock boundary and drives the only shift clock and latch. |

Together the programs use **1,320 bytes**. They need no stack or external data memory. The [firmware](firmware/programs.py) uses BIO's blocking registers, local GPIO masks, shared events and quantum clocks. The [assembler](firmware/assembler.py) emits a deliberately small subset of RV32I. The [test bench](bench.py) also checks each binary with Baochip's own instruction scanner before simulation.

[Protocol, timing and design tradeoffs](PROTOCOL.md) · [Independent receiver](panel.py) · [Raw GPIO edges](examples/traces.json) · [Test counts and hashes](examples/report.json)

## What failed before it worked

An early four-pair run produced a correct first frame and shifted the second row one bit early in the next frame. Two simultaneous event writes could compete for a priority-selected path. A single readiness token now travels from core 1 through core 2 to core 3, which also owns the start signal. A four-pair test is part of every stress batch.

The clock was another useful surprise. The same program with GPIO snapshotting disabled produced intervals of **255, 256 and 257 cycles**. Snapping all outputs to the divider on core 3 produced **256 cycles** between consecutive rising edges within each reference frame. Run `python3 dotduet.py test` to reproduce both configurations.

## Evidence and limits

The checked-in [report](examples/report.json) covers **525 simulator runs, 1,591 latched comparisons and 76,368 rising edges**. The decoder independently reconstructs the digits and verifies the attention rail, setup time, pulse widths, clock count and latch boundary. The test bench also checks FIFO levels and each core's trap bit.

- 256 randomized four-pair runs with different input delays at dividers 64, 96, 128 and 256.
- 500 single-position digit comparisons, including equality, across all five positions.
- Invalid BCD values in either row, unknown types, incomplete pairs, unexpected row order, tag disagreement and recovery after rejection.
- A separate timing control without synchronized output, plus six Python tests that include damaged traces.

This is a proof of the digital interface. There are no claims of measured board performance, user testing, mechanical reliability or OCR accuracy. The next step is to evaluate an external low-voltage display controller and prototype the change rail with readers.

## License and dependencies

DotDuet is available under the [MIT license](LICENSE). Baochip BIO-sim and its RTL are external dependencies under their own terms. Numeric patterns follow the six-dot numeric indicator, digit and decimal conventions in the [Rules of Unified English Braille](https://iceb.org/publications/ueb/). DotDuet implements fixed-width numeric comparisons only.
