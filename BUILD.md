# Reproducing a capture

DotDuet is a Python 3.9+ host tool that builds four RV32I instruction images. It never simulates the processors in Python. The executable in the sibling `bio-sim/build` directory supplies the processors, clocks, GPIO and FIFO logic. The host decoder sees only bus changes observed in the BIO-sim log.

## 1. Check the archived example without a compiler

From the DotDuet checkout, open `DotDuet.html` locally or rebuild it from `examples/traces.json` with `python3 dotduet.py view`. The viewer has no external JavaScript, fonts or other runtime dependencies.

```sh
python3 dotduet.py build
python3 -m unittest discover -s tests -v
```

Inspect `build/core0.s` through `build/core3.s`. Each listing shows instruction addresses and machine words. Every output binary is little-endian. The test suite verifies the archived edges, binary size, supported instructions and examples of rejected wire traces.

## 2. Build the official simulator

The reference uses [Baochip BIO-sim at 7e9c961](https://github.com/baochip/bio-sim/tree/7e9c9615e1c900c7ddae1c4645a87078b217abc3). From a clean checkout of DotDuet, run the following once. If you already have BIO-sim, use a separate clone for this experiment or pass its location with `--sim`.

```sh
git clone https://github.com/baochip/bio-sim.git ../bio-sim
git -C ../bio-sim checkout 7e9c9615e1c900c7ddae1c4645a87078b217abc3
```

### Linux build path

With Verilator 5, GNU Make, a C++ compiler, curl, Perl, zlib and LZ4 development headers installed, follow the upstream build. Its Makefile fetches nlohmann/json 3.11.3. For a machine with limited memory, reduce the parallel build count as in the Apple silicon instructions.

```sh
make -C ../bio-sim build
(cd ../bio-sim && build/bio_sim configs/smoke.jsonc)
```

### Reference run on Apple silicon

The submission used Python 3.12 for a local Verilator wheel, Apple clang 21 and a static LZ4 v1.10.0 library. Apple's command-line tools supplied Make, clang, ar and system zlib. This procedure keeps the compiler and dependency builds separate from the upstream sources. Only the parallel job count on the local make invocation is different from the upstream Makefile.

```sh
python3.12 -m venv ../dotduet-env
. ../dotduet-env/bin/activate
python -m pip install --only-binary=:all: verilator==5.54.0
export VERILATOR_ROOT="$(python -c 'import pathlib,verilator; print(pathlib.Path(verilator.__file__).parent)')"
git clone --depth 1 --branch v1.10.0 https://github.com/lz4/lz4.git ../dotduet-lz4
lzdir="$(cd ../dotduet-lz4/lib && pwd)"
clang -O2 -c "$lzdir/lz4.c" -o "$lzdir/lz4.o"
ar rcs "$lzdir/liblz4.a" "$lzdir/lz4.o"
sed 's/-j 0/-j 3/' ../bio-sim/Makefile > ../dotduet-build.mk
CPATH="$lzdir" LIBRARY_PATH="$lzdir" make -C ../bio-sim -f ../dotduet-build.mk build VERILATOR=verilator-cli
(cd ../bio-sim && build/bio_sim configs/smoke.jsonc)
```

After building, the smoke test should report `sfr_cfginfo = 0x10000408` and PASS. The DotDuet scripts use only the Python standard library.

## 3. Generate new output

```sh
python3 dotduet.py run 131.75 431.75
python3 dotduet.py run 41.09 41.10 47.30 47.30
python3 dotduet.py decode build/custom.log
python3 dotduet.py examples
python3 dotduet.py test
```

`run` writes `custom.json`, `custom.log` and `custom.html` under `build/`. The eight-word FIFO limits a single run to four pairs. A new command overwrites that command's previous build artifacts. `examples` rebuilds the seven demonstrations. `test` repeats the numerical comparisons, the input rejection suite and a timing control. For a faster pass use `test --batches 1` instead of the default 64 batches per divider.

```sh
cmp build/report.json examples/report.json
cmp build/traces.json examples/traces.json
cmp build/viewer.html DotDuet.html
```

These comparisons are for the default suite and pinned simulator. If the build differs, inspect the raw log and the decoded data before comparing exact timestamps. No prebuilt native simulator binary is included. The raw `gpio_out` monitor is enough to reconstruct the rows, even without the firmware's lookup table.
