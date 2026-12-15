"""Independent receiver for the seven-bit DotDuet bus, usable without BIO-sim.

Timestamps in a capture are BIO fclk cycles in a contiguous monitor window.
The decoder knows neither the input words nor the code executed on the cores.
"""
import re
from dataclasses import dataclass, field

# Pin identities are part of the external protocol.
A, B, SCLK, LATCH, EMPH, REJECT, PENDING = 1, 2, 4, 8, 16, 32, 64
DATA = A | B | EMPH
MON = re.compile(r"\[mon\] cyc=(\d+) \((\d+) ps\)\s+gpio_out: (0x\w+) -> (0x\w+)")
# Independent reference, using dot numbers instead of firmware bit masks.
DIGIT_DOTS = ("245", "1", "12", "14", "145", "15", "124", "1245", "125", "24")
POSITIONS = (2, 3, 4, 6, 7)


class WireError(ValueError):
    """The trace does not match the panel protocol."""


def pattern(dots):
    return sum(1 << (int(n) - 1) for n in dots)


def pieces(value):
    """Convert e.g. '5.02' into '00502', with no floating point."""
    m = re.fullmatch(r"([0-9]{1,3})\.([0-9]{2})", value)
    if not m:
        raise ValueError("use 0.00 through 999.99 with exactly two decimal places")
    return m[1].zfill(3) + m[2]


def packet(value, tag, side):
    if not 0 <= tag <= 255 or side not in (1, 2):
        raise ValueError("tag must be a byte and side must be 1 or 2")
    return (tag << 24) | (side << 20) | int(pieces(value), 16)


def cells(bits):
    return [sum(bit << n for n, bit in enumerate(bits[i:i+6])) for i in range(0, 48, 6)]


def row_text(row):
    if len(row) != 8 or [row[i] for i in (0, 1, 5)] != [0, pattern("3456"), pattern("256")]:
        raise WireError(f"bad spacer, numeric sign or decimal in {row}")
    table = {pattern(s): str(i) for i, s in enumerate(DIGIT_DOTS)}
    try:
        number = "".join(table[row[i]] for i in POSITIONS)
    except KeyError as error:
        raise WireError(f"not a digit: {error.args[0]} in {row}") from error
    return number[:3] + "." + number[3:]


def parse_log(log):
    return [(int(t), int(n, 16)) for t, _, _, n in MON.findall(log)]


@dataclass
class Capture:
    edges: list
    frames: list = field(default_factory=list)
    rejects: list = field(default_factory=list)
    pending: bool = False
    error: bool = False


def decode(edges, quantum=128, strict=True):
    """Require complete rows, no simultaneous sampling/data transitions,
    a valid independently computed change rail and exactly one latch per frame.
    With strict=True also check every intra-frame half period and pulse width.
    """
    result = Capture(edges)
    previous = 0
    previous_time = -1
    changed_at = 0
    pulse_at = None
    clock_fell = None
    samples = []
    for cycle, bus in edges:
        if cycle <= previous_time or not 0 <= bus < 128 or bus == previous:
            raise WireError(f"bad edge at {cycle}")
        previous_time = cycle
        rise = bus & ~previous
        fall = previous & ~bus
        if rise & REJECT:
            result.rejects.append(cycle)
        if (bus ^ previous) & DATA:
            if bus & (SCLK | LATCH):
                raise WireError(f"unstable data at {cycle}")
            changed_at = cycle
        if bus & LATCH and bus & SCLK:
            raise WireError(f"clock high during latch at {cycle}")
        if rise & SCLK:
            if pulse_at is not None or len(samples) >= 48:
                raise WireError(f"out-of-frame clock at {cycle}")
            if strict and samples and cycle - clock_fell != quantum:
                raise WireError(f"clock low interval at {cycle}")
            if strict and cycle - changed_at < quantum:
                raise WireError(f"insufficient data setup at {cycle}")
            samples.append((cycle, bus))
        if fall & SCLK:
            if strict and cycle - samples[-1][0] != quantum:
                raise WireError(f"clock high interval at {cycle}")
            clock_fell = cycle
        if rise & LATCH:
            if len(samples) != 48:
                raise WireError(f"latch with {len(samples)}/48 bits at {cycle}")
            if strict and cycle - clock_fell != quantum:
                raise WireError(f"wrong interval before latch at {cycle}")
            rows = [cells([int(bool(v & pin)) for _, v in samples]) for pin in (A, B, EMPH)]
            a, b = map(row_text, rows[:2])
            marks = [63 if x != y else 0 for x, y in zip(*rows[:2])]
            if marks != rows[2]:
                raise WireError(f"diff rail disagrees with display at {cycle}")
            result.frames.append(dict(a=a, b=b, rows=rows, latch=cycle,
                                      clocks=[t for t, _ in samples]))
            samples = []
            pulse_at = cycle
        if fall & LATCH:
            if pulse_at is None or (strict and cycle - pulse_at != quantum):
                raise WireError(f"bad latch pulse at {cycle}")
            pulse_at = None
        previous = bus
    if pulse_at is not None or samples:
        raise WireError("partial serial transfer at end of trace")
    result.pending = bool(previous & PENDING)
    result.error = bool(previous & REJECT)
    return result
