#!/usr/bin/env python3
"""Host tools for DotDuet. Requires only the standard library and BIO-sim."""
import argparse
import hashlib
import json
import random
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from bench import DEFAULT, OUT, Q, ROOT, UPSTREAM, compile_images, config, paired, run_rtl, trial
from panel import decode, pieces, packet, parse_log, WireError

ORIGINAL = ("131.75", "431.75")
EQUAL = ("047.30", "047.30")
CENT = ("041.09", "041.10")
BIG = ("999.99", "000.00")


def cases():
    a, b, c, d = paired([ORIGINAL, CENT])
    return [
        ("One changed digit",
         "The first digit changed from 1 to 4. The two rows latch together. Only the hundreds column is flagged.",
         [a, b], [ORIGINAL], False, False),
        ("Same reading twice",
         "Both rows read 047.30. None of the five digits changed, so the entire attention rail stays low.",
         paired([EQUAL]), [EQUAL], False, False),
        ("A one-cent carry",
         "The difference is a single cent, but two digit columns changed. Both are flagged.",
         [c, d], [CENT], False, False),
        ("Missing second half",
         "The first comparison completes. A later reference has no partner. The first pair stays visible and no second latch occurs.",
         [a, b, c], [ORIGINAL], True, False),
        ("Mismatched tags",
         "Two amounts arrived with different tags. There is no clock burst and no latch. The reject line stays high.",
         [a, d], [], False, True),
        ("After a bad digit",
         "An A hex digit is invalid in BCD. Its pair is dropped. The next valid comparison reaches the latch.",
         [a, b | 0xA, c, d], [CENT], False, False),
        ("Four queued pairs",
         "All eight input slots are used. Follow four consecutive latches, including a full change and an identical pair.",
         paired([ORIGINAL, BIG, EQUAL, CENT]), [ORIGINAL, BIG, EQUAL, CENT], False, False),
    ]


def show(cap):
    for i, f in enumerate(cap.frames, 1):
        marks = [str(n) for n, cell in enumerate(f["rows"][2]) if cell]
        print(f"  {i}   {f['a']} / {f['b']}   latch {f['latch']}   "
              f"changed cells {', '.join(marks) or 'none'}")
        for row in f["rows"]:
            print("      " + "".join(chr(0x2800 + d) for d in row))
    print(f"  {len(cap.frames)} latch(es)   {len(cap.rejects)} reject edge(s)   "
          f"pending {int(cap.pending)}   error {int(cap.error)}")


def capture(sim, name, note, words, expects, status=(False, False)):
    cap = trial(sim, OUT, words, expects, name)
    if (cap.pending, cap.error) != status:
        raise AssertionError(f"{name} status mismatch")
    return dict(title=name, note=note, words=[f"{w:08X}" for w in words],
                expect=expects, **asdict(cap))


def visual(records, path):
    template = (ROOT / "tools/viewer.html").read_text(encoding="utf8")
    payload = json.dumps(records, ensure_ascii=True, separators=(",", ":"))
    path.write_text(template.replace('/*TRACES*/[]', payload.replace("<", r"\u003c")), encoding="utf8")
    print(f"Open {path}")


def stress(sim, batches):
    """Deterministic phase variation, followed by tests for broken streams."""
    rng = random.Random(20261215)
    trials, commits, clocks = 0, 0, 0

    def check(words, expected, q=Q, skew=0, status=(False, False)):
        nonlocal trials, commits, clocks
        cap = trial(sim, OUT, words, expected, q=q, skew=skew)
        if (cap.pending, cap.error) != status:
            raise AssertionError(f"status mismatch {words}")
        if expected and not status[1] and not status[0] and len(words) == 2 * len(expected):
            if cap.rejects:
                raise AssertionError(f"spurious rejection {words}")
        trials += 1
        commits += len(cap.frames)
        clocks += sum(len(f["clocks"]) for f in cap.frames)

    def amount():
        return "%03d.%02d" % divmod(rng.randrange(100000), 100)

    for q in (64, 96, 128, 256):
        for _ in range(batches):
            batch = [(amount(), amount()) for _ in range(4)]
            check(paired(batch), batch, q=q, skew=rng.randint(300, 3300))
        print(f"Divider {q:>3}  {4*batches:>5} queued comparisons verified", flush=True)
    # Every possible one-digit substitution in every position, including equality.
    pack = []
    for where in (0, 1, 2, 4, 5):
        for before in "0123456789":
            for after in "0123456789":
                a = list("012.34")
                b = a.copy()
                a[where], b[where] = before, after
                pack.append(("".join(a), "".join(b)))
                if len(pack) == 4:
                    check(paired(pack), pack)
                    pack = []
    a, b, c, d = paired([ORIGINAL, CENT])
    check([a], [], status=(True, False))
    check([b], [], status=(False, True))
    check([a, d], [], status=(False, True))
    check([a, c, d], [CENT])
    check([a, b, b], [ORIGINAL], status=(False, True))
    check([a, b, c], [ORIGINAL], status=(True, False))
    for bad_type in set(range(16)) - {1, 2}:
        check([a, (b & ~0xF00000) | (bad_type << 20)], [], status=(False, True))
    for lane in (0, 1):
        for digit in range(5):
            for bad in range(10, 16):
                broken = [a, b]
                shift = digit * 4
                broken[lane] = (broken[lane] & ~(15 << shift)) | (bad << shift)
                check(broken, [], status=(False, True))
                check(broken + [c, d], [CENT])
    for tag in (0, 127, 128, 255):
        check([packet(ORIGINAL[0], tag, 1), packet(ORIGINAL[1], tag, 2)], [ORIGINAL])
    print(f"PASS   {trials} RTL runs   {commits} latches   {clocks} sampled rising edges")
    return dict(runs=trials, frames=commits, samples=clocks, seed=20261215,
                batches_per_divider=batches)


def ablation(sim):
    raw = run_rtl(sim, OUT, config(paired([ORIGINAL]), snapped=False), "without-snap")
    clocks = [t for (t, v), (_, prev) in zip(raw[1:], raw) if v & 4 and not prev & 4]
    periods = sorted(set(t - s for t, s in zip(clocks[1:], clocks)))
    print("Without GPIO snapshot, measured rising intervals", periods)
    if len(clocks) != 48 or periods == [2 * Q]:
        raise AssertionError("check baseline against pinned simulator")
    try:
        decode(raw)
    except WireError as problem:
        print(f"  Timing checker correctly rejected the baseline ({problem})")
    else:
        raise AssertionError("baseline unexpectedly passed strict check")
    return periods


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=["build", "run", "examples", "test", "decode", "view"])
    parser.add_argument("values", nargs="*", help="one to four pairs of numbers, or a monitor log")
    parser.add_argument("--sim", type=Path, default=DEFAULT, help="path to the pinned bio-sim checkout")
    parser.add_argument("--batches", type=int, default=64, help="four-frame stress batches per divider")
    args = parser.parse_args()
    if args.task == "decode":
        if len(args.values) != 1:
            parser.error("supply exactly one monitor log from the default divider")
        show(decode(parse_log(Path(args.values[0]).read_text(encoding="utf8"))))
        return
    if args.task == "view":
        OUT.mkdir(exist_ok=True)
        visual(json.loads((ROOT / "examples/traces.json").read_text(encoding="utf8")), OUT / "viewer.html")
        return
    sim = args.sim.resolve()
    if args.task == "build":
        print("Image sizes", compile_images(OUT))
        (OUT / "sample.json").write_text(json.dumps(config(paired([ORIGINAL])), indent=2) + "\n")
        return
    if not (sim / "build/bio_sim").is_file():
        parser.error("build BIO-sim first, then supply its checkout via --sim")
    sizes = compile_images(OUT, sim)
    print("RV32I image bytes", sizes, "  vendor scan passed")
    if args.task == "run":
        if not args.values or len(args.values) > 8 or len(args.values) % 2:
            parser.error("give 1–4 pairs, e.g. 131.75 431.75")
        values = [pieces(t) for t in args.values]
        v = [s[:3] + "." + s[3:] for s in values]
        expected = list(zip(v[::2], v[1::2]))
        cap = trial(sim, OUT, paired(expected), expected, "custom")
        show(cap)
        visual([dict(title="Your comparison", note="Captured from this local run of BIO-sim.",
                     words=[f"{w:08X}" for w in paired(expected)], expect=expected, **asdict(cap))],
               OUT / "custom.html")
    elif args.task == "test":
        if not 1 <= args.batches <= 1024:
            parser.error("--batches must be between 1 and 1024")
        report = stress(sim, args.batches)
        report["unsnapped_periods"] = ablation(sim)
        report["biosim"] = UPSTREAM
        report["image_bytes"] = sizes
        report["sha256"] = [hashlib.sha256((OUT / f"core{i}.bin").read_bytes()).hexdigest()
                            for i in range(4)]
        (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    elif args.task == "examples":
        data = [capture(sim, name, note, words, exp, (pending, error))
                for name, note, words, exp, pending, error in cases()]
        (OUT / "traces.json").write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf8")
        visual(data, OUT / "viewer.html")


if __name__ == "__main__":
    main()
