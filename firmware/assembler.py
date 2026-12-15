"""A deliberately small RV32I assembler for BIO. No target toolchain required.

The firmware uses only 32-bit ALU instructions and conditional branches.
All arguments are integer register numbers, except immediates and branch labels.
Every emitted instruction has a corresponding ordinary assembly line.
"""
from dataclasses import dataclass, field
from struct import pack

I = {"addi": 0, "slli": 1, "sltiu": 3, "xori": 4, "srli": 5, "ori": 6, "andi": 7}
R = {"add": 0, "sub": 0, "sll": 1, "sltu": 3, "xor": 4, "srl": 5, "or": 6, "and": 7}
B = {"beq": 0, "bne": 1, "bltu": 6, "bgeu": 7}


def reg(n):
    if not isinstance(n, int) or not 0 <= n <= 31:
        raise ValueError(f"bad register number {n}")
    return n


def encode(op, a, b, c, pc, labels):
    reg(a)
    reg(b)
    if op in I:
        if op in ("slli", "srli") and not 0 <= c < 32:
            raise ValueError(f"bad shift {c}")
        if not -2048 <= c < 2048:
            raise ValueError(f"I-immediate out of range {c}")
        # Baochip-1x erratum. A non-R/S/B word with rs2 bits equal to
        # x20 can inadvertently wait for a quantum. Never emit one.
        if (c & 31) == 20:
            raise ValueError(f"phantom quantum at {pc:#x}, rewrite {op} {c}")
        return (c & 4095) << 20 | b << 15 | I[op] << 12 | a << 7 | 0x13
    if op in R:
        return (int(op == "sub") << 30 | reg(c) << 20 | b << 15
                | R[op] << 12 | a << 7 | 0x33)
    if op in B:
        offset = labels[c] - pc
        if offset % 4 or not -4096 <= offset < 4096:
            raise ValueError(f"bad branch from {pc} to {c}")
        return ((offset >> 12 & 1) << 31 | (offset >> 5 & 63) << 25 | b << 20
                | a << 15 | B[op] << 12 | (offset >> 1 & 15) << 8
                | (offset >> 11 & 1) << 7 | 0x63)
    raise ValueError(f"unsupported instruction {op}")


@dataclass
class Program:
    instructions: list = field(default_factory=list)
    labels: dict = field(default_factory=dict)

    def label(self, name):
        if name in self.labels:
            raise ValueError(f"duplicate label {name}")
        self.labels[name] = len(self.instructions) * 4

    def emit(self, op, a, b, c):
        self.instructions.append((op, a, b, c))

    def li(self, rd, value):
        self.emit("addi", rd, 0, value)

    def mv(self, rd, rs):
        self.emit("addi", rd, rs, 0)

    def jump(self, label):
        self.emit("beq", 0, 0, label)

    def compile(self):
        image = bytearray()
        source = [".option norvc", ".option norelax", ".text", ".globl _start", "_start:"]
        for op, a, b, c in self.instructions:
            pc = len(image)
            word = encode(op, a, b, c, pc, self.labels)
            source.extend(f"{name}:" for name, addr in self.labels.items() if addr == pc)
            arg = f"x{c}" if op in R else str(c)
            line = f"    {op:6} x{a}, x{b}, {arg}"
            source.append(f"{line:<38} # {pc:04x} {word:08x}")
            image.extend(pack("<I", word))
        if not image or len(image) > 0xF00:
            raise ValueError("image size outside the BIO program area")
        return bytes(image), "\n".join(source) + "\n"
