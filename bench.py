"""Compile and run the unmodified Baochip BIO-sim and decode its GPIO trace."""
import json
import re
import subprocess
import sys
from pathlib import Path
from firmware.programs import firmware
from panel import packet, parse_log, decode

ROOT = Path(__file__).resolve().parent
UPSTREAM = "7e9c9615e1c900c7ddae1c4645a87078b217abc3"
DEFAULT = ROOT.parent / "bio-sim"
OUT = ROOT / "build"
Q = 128


def compile_images(out, sim=None):
    out.mkdir(parents=True, exist_ok=True)
    if sim is not None:
        # Use the vendor's independent post-link scan, in addition to our assembler.
        sys.path.insert(0, str(sim.resolve() / "sw"))
        from bio_errata_check import scan_linked_code
    sizes = []
    for i, code in enumerate(firmware()):
        image, listing = code.compile()
        if sim is not None:
            errors = scan_linked_code(image, len(image))
            if errors:
                raise ValueError(f"vendor errata check failed for core {i}: {errors}")
        (out / f"core{i}.bin").write_bytes(image)
        (out / f"core{i}.s").write_text(listing, encoding="utf8")
        sizes.append(len(image))
    return sizes


def config(words, quantum=Q, snapped=True, cycles=None, skew=0):
    if not 1 <= len(words) <= 8:
        raise ValueError("use 1–8 FIFO words per independent trial")
    if not 32 <= quantum <= 8192:
        raise ValueError("unsupported divider")
    if not all(0 <= w < 2**32 for w in words):
        raise ValueError("FIFO words are unsigned 32-bit integers")
    cmds = []
    for n in range(4):
        cmds += [dict(cmd="load", core=n, bin=f"core{n}.bin"),
                 dict(cmd="clock", core=n, style="fixed", div_int=quantum)]
    if snapped:
        cmds.append(dict(cmd="io_config", snap_outputs=3))
    cmds += [dict(cmd="monitor", signal=s) for s in ("gpio_dir", "gpio_out")]
    cmds.append(dict(cmd="start", cores=[0, 1, 2, 3], restart=True, clkdiv_restart=True))
    if skew:
        # Insert a gap after the first reading. The BIO keeps waiting through it.
        cmds += [dict(cmd="fifo_write", bank=0, data=words[:1]),
                 dict(cmd="delay", cycles=skew),
                 dict(cmd="fifo_write", bank=0, data=words[1:])]
    else:
        cmds.append(dict(cmd="fifo_write", bank=0, data=words))
    # 'run' with stop_on_trap polls via APB every 2000 cycles. The simulation
    # advances during those reads, leaving gaps in the monitor. Use a contiguous
    # delay and explicitly inspect all *four* trap bits and FIFO levels afterward.
    duration = (len(words) // 2 + 1) * (100 * quantum + 1900)
    cmds.append(dict(cmd="delay", cycles=duration if cycles is None else cycles))
    for address in (0x0C, 0x40, 0x90, 0x94, 0x98, 0x9C):
        cmds.append(dict(cmd="peek", offset=address))
    return {"fclk_mhz": 700, "commands": cmds}


def run_rtl(sim, out, cfg, stem="trial"):
    config_path = out / f"{stem}.json"
    config_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf8")
    proc = subprocess.run([str(sim.resolve() / "build/bio_sim"), config_path.name],
                          cwd=out, capture_output=True, text=True, timeout=30)
    (out / f"{stem}.log").write_text(proc.stdout, encoding="utf8")
    log = proc.stdout
    if (proc.returncode or "-> PASS" not in log or "[done]" not in log
            or re.search(r"TIMEOUT|%Error|error:|FATAL|unknown signal", log + proc.stderr, re.I)):
        raise RuntimeError(f"simulator failure, see {stem}.log\n{proc.stderr[-800:]}")
    reads = {int(k, 16): int(v, 16) for k, v in
             re.findall(r"\[peek\] sfr @0x(\w+) = 0x(\w+)", log)}
    if reads[0xc] or reads[0x40] & 7 or any(reads[j] & 4096 for j in range(0x90, 0xa0, 4)):
        raise RuntimeError(f"nonempty FIFO, stale event or core trap: {reads}")
    if not re.search(r"gpio_dir: 0x\w+ -> 0x0000007f", log):
        raise RuntimeError("all seven pins were not driven")
    return parse_log(log)


def paired(items):
    return [packet(price, tag & 255, side)
            for tag, pair in enumerate(items, 1) for side, price in enumerate(pair, 1)]


def trial(sim, out, words, expected, name="trial", *, q=Q, skew=0):
    cfg = config(words, q, skew=skew)
    cap = decode(run_rtl(sim, out, cfg, name), q)
    actual = [(frame["a"], frame["b"]) for frame in cap.frames]
    if actual != expected:
        raise ValueError(f"{name} expected {expected} and decoded {actual}")
    return cap
