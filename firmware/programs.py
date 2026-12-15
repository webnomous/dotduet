"""Generate four independent programs. Only the code below runs on BIO.

The host supplies two *raw* tagged BCD readings. No host-side dot encoding,
alignment, validation, comparison or clock waveforms go into the firmware.
"""
from .assembler import Program

# Physical output bits in bio-sim. These are logical BIO GPIOs, not board pads.
OLD, NEW, CLK, LATCH, DIFF, REJECT, PENDING = (1 << i for i in range(7))
# Register numbers. x1..x15 are local scratch registers on each core.
FIFO, Q, OUT, SET, KEEP, OE, MASK, WATCH, SIGNAL, ACK, EVENTS = (
    16, 20, 21, 22, 23, 24, 26, 27, 28, 29, 30)
# Event bits. Pass a readiness token down the line. Only BIO 3 clears GO.
A_DONE, BOTH, GO = 1, 2, 4
# Numeric mode in six-dot Braille. Bit zero is dot 1. The decimal is 256.
DIGITS = (26, 1, 3, 9, 25, 17, 11, 27, 19, 10)
NUMBER = 60
DECIMAL = 50


def outputs(p, bits):
    p.li(MASK, bits)
    p.li(OUT, 0)
    p.li(OE, bits)


def ingress():
    """BIO 0. Pair adjacent tagged words, check BCD, fan out three payloads."""
    p = Program()
    op = p.emit
    outputs(p, PENDING | REJECT)
    p.li(1, 0)                     # do we have the first half?
    p.li(10, 1)
    p.li(11, 2)
    p.li(12, 10)
    p.label("receive")
    p.mv(2, FIFO)                  # stall here whenever the host stops
    p.mv(3, 2)
    p.li(4, 5)
    p.label("validate")
    op("andi", 5, 3, 15)
    op("bgeu", 5, 12, "bad")
    op("srli", 3, 3, 4)
    op("addi", 4, 4, -1)
    op("bne", 4, 0, "validate")
    # x3 holds [tag:8 | type:4]. Drop the header from the data path.
    op("andi", 5, 3, 15)
    op("srli", 3, 3, 4)
    op("slli", 2, 2, 12)
    op("srli", 2, 2, 12)
    op("beq", 5, 10, "first")
    op("bne", 5, 11, "bad")
    op("beq", 1, 0, "bad")
    op("bne", 3, 6, "bad")
    # Wait for downstream FIFO space if the panel is still busy.
    op("xor", 8, 7, 2)
    p.mv(FIFO + 1, 7)
    p.mv(FIFO + 2, 2)
    p.mv(FIFO + 3, 8)
    p.li(OUT, 0)
    p.li(1, 0)
    p.jump("receive")

    p.label("first")
    op("beq", 1, 0, "remember")
    p.li(SET, REJECT)              # a new first half abandoned the previous one
    p.label("remember")
    p.mv(6, 3)
    p.mv(7, 2)
    p.li(1, 1)
    p.li(SET, PENDING)
    p.jump("receive")

    p.label("bad")
    p.li(1, 0)
    p.li(OUT, REJECT)              # remains visible until a valid pair is queued
    p.jump("receive")
    return p


def table(p, dst, values):
    """Construct a 25-bit register lookup table using small immediates."""
    p.li(dst, values[-1])
    for v in reversed(values[:-1]):
        p.emit("slli", dst, dst, 5)
        p.emit("ori", dst, dst, v)


def compose(p, compare):
    # Two 24-bit shift registers. The rightmost, least-significant bit
    # of x2 leaves first. Their cells are blank/#/H/T and U/./t/h.
    op = p.emit
    p.li(2, 0 if compare else NUMBER << 6 >> 2)
    p.li(3, 0 if compare else DECIMAL << 6 >> 2)
    for rd in (2, 3):
        op("slli", rd, rd, 2)
    for i, (dest, shift) in enumerate(((3, 18), (3, 12), (3, 0), (2, 18), (2, 12))):
        op("andi", 4, 1, 15)
        op("srli", 1, 1, 4)
        if compare:
            op("sltu", 4, 0, 4)    # changed nibble -> 1
            op("sub", 4, 0, 4)
            op("andi", 4, 4, 63)   # repeat for six dot clocks
        else:
            p.mv(5, 8)
            op("bltu", 4, 10, f"low{i}")
            p.mv(5, 9)
            op("addi", 4, 4, -5)
            p.label(f"low{i}")
            op("slli", 6, 4, 2)
            op("add", 6, 6, 4)
            op("srl", 4, 5, 6)
            op("andi", 4, 4, 31)
        if shift:
            op("slli", 4, 4, shift)
        op("or", dest, dest, 4)


def stream(p, lane):
    """Exactly 48 bits, two synchronized divider quanta per bit."""
    op = p.emit
    for word in (2, 3):
        p.li(7, 24)
        p.label(f"send{word}")
        if lane != 1:
            op("slli", 6, word, 1 if lane == 2 else 4)
        p.li(Q, 0)                 # falling edge + data change
        p.mv(OUT, word if lane == 1 else 6)
        op("srli", word, word, 1)
        p.li(Q, 0)                 # rising edge, sample all three lanes
        if lane == 3:
            p.li(SET, CLK)
        op("addi", 7, 7, -1)
        op("bne", 7, 0, f"send{word}")
    if lane == 3:
        p.li(ACK, GO)              # single writer, while all lanes finish bit 48
    p.li(Q, 0)
    p.li(OUT, 0)                   # release data and return the clock low


def worker(lane):
    """BIO 1 and 2. Prepare the two rows independently. Wait for BIO 3."""
    if lane not in (1, 2):
        raise ValueError("worker lane must be 1 or 2")
    p = Program()
    outputs(p, OLD if lane == 1 else NEW)
    table(p, 8, DIGITS[:5])
    table(p, 9, DIGITS[5:])
    p.li(10, 5)
    p.label("row")
    p.mv(1, FIFO + lane)
    compose(p, False)
    # BIO arbitrates event writes by priority. If both workers set a bit
    # in the same cycle, one can be lost. Serialize readiness explicitly.
    if lane == 1:
        p.li(SIGNAL, A_DONE)
    else:
        p.li(WATCH, A_DONE)
        p.mv(11, EVENTS)
        p.li(ACK, A_DONE)
        p.li(SIGNAL, BOTH)
    p.li(WATCH, GO)
    p.mv(11, EVENTS)
    stream(p, lane)
    p.jump("row")
    return p


def conductor():
    """BIO 3. Convert the diff, synchronize the lanes and own the sole latch."""
    p = Program()
    outputs(p, DIFF | CLK | LATCH)
    p.li(WATCH, BOTH)
    p.label("frame")
    p.mv(1, FIFO + 3)
    compose(p, True)
    p.mv(11, EVENTS)
    p.li(ACK, BOTH)
    p.li(Q, 0)                    # release both lanes just after a boundary
    p.li(SIGNAL, GO)
    stream(p, 3)
    p.li(Q, 0)                    # the panel sees only completed frames
    p.li(SET, LATCH)
    p.li(Q, 0)
    p.li(OUT, 0)
    p.jump("frame")
    return p


def firmware():
    return [ingress(), worker(1), worker(2), conductor()]
