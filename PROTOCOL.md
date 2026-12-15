# DotDuet wire format

The external interface is deliberately simple. The host can submit values independently. A display must never show a new reference next to a candidate from a different pair.

## Input

Each write to BIO FIFO 0 contains a 32-bit unsigned word.

| Bits | Meaning |
|---|---|
| 31–24 | Eight-bit comparison tag |
| 23–20 | 1 for reference, 2 for candidate |
| 19–0 | Five packed BCD digits, hundreds first and hundredths last |

For example, `0x01113175` followed by `0x01243175` compares 131.75 with 431.75 under tag 1. Values are fixed point, from 000.00 to 999.99. The sign and units are fixed by the host's application.

Core 0 accepts one pending reference. An invalid nibble or type, an orphan candidate or a mismatched candidate discards the pending comparison. A second reference replaces the first and sets the reject line. A valid pair clears both status flags once queued. A missing word leaves the pending flag set indefinitely. The sender should avoid reusing an outstanding tag while a late response is still possible. The tag is an association aid, without a checksum or freshness guarantee.

## Data path

1. Core 0 checks all ten nibbles, strips the two headers and sends A, B and A XOR B through FIFOs 1, 2 and 3. Every nibble of the XOR is nonzero exactly when that digit differs.
2. Cores 1 and 2 map their digits to dot masks in registers, with five glyphs per lookup register. Each worker stores its row in two 24-bit shift words. Core 3 expands each nonzero nibble of the XOR into six set bits.
3. Core 1 sets event 0. After finishing its own preparation, core 2 consumes event 0 and sets event 1. Core 3 consumes event 1, synchronizes to a quantum boundary and sets event 2 for both workers. Only core 3 clears event 2. It does so at the end of the data burst.
4. Every core writes only its own GPIO mask. The block snapshots outputs on core 3's quantum. Data is prepared during the low half of a bit and sampled on the rising edge. A frame has exactly 48 rising edges. After the last falling edge the shared latch rises for one quantum.

Each shift loop waits on the BIO's dedicated x20 register. No CPU delays or host timing decisions drive the wire. The serial clock idles low between frames and stops when there is nothing to send.

## Pins

The pins are logical BIO GPIO numbers. They do not specify physical board connectors, current limits, voltage levels or a ready-to-wire display.

| Pin | Role | Core |
|---|---|---|
| 0 | A, reference row | 1 |
| 1 | B, candidate row | 2 |
| 2 | Shift clock, sample on rising edge | 3 |
| 3 | Shared latch, active high | 3 |
| 4 | Change rail, six identical bits per cell | 3 |
| 5 | Rejected input since the last accepted pair | 0 |
| 6 | Waiting for a candidate | 0 |

Pins 5 and 6 report the input queue state independently of the panel. They can describe a later word while a previously queued comparison is still moving through the serializer. Very short status changes can disappear between output snapshots. The counts in the viewer are **observed rising edges**, not a count of all rejected packets.

## Cells

Each packet carries eight six-bit cells, in this order.

| 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| blank | numeric sign | hundreds | tens | ones | decimal | tenths | hundredths |

Each cell transmits dot 1 first, then 2 through 6. Dots 1, 2 and 3 are the left column from top to bottom. Dots 4, 5 and 6 are the right column. The numeric indicator is dots 3456 and the decimal is dots 256. The digit glyphs follow a through j, with j for zero. The third lane is a separate position marker, never a third text row. A downstream controller could use one marker bit per cell.

This design assumes a receiver with a staging register and a latch. The digital receiver commits all three lanes on the latch edge. A physical driver would still have to address panel refresh, settling time, pin mapping, electrical isolation and the spacing of the change rail.

## Timing and verification

The reference uses a nominal 700 MHz fclk in BIO-sim. At divider 128 the bit interval is 256 fclk cycles. The wire clock inside a frame is nominally 2.734375 MHz. This is simulated serialization speed, not a measurement of tactile refresh speed. The clock-to-clock interval between frames includes a variable preparation gap.

Two simulator details mattered in practice.

- In the pinned [BIO-bDMA RTL](https://github.com/baochip/bio-sim/blob/7e9c9615e1c900c7ddae1c4645a87078b217abc3/rtl/bio_bdma.sv#L832-L863), event setters and clearers go through priority selection. Letting both workers independently clear their release flags on the same tick lost a transition in the first implementation. The single-owner scheme avoids simultaneous writes.
- The upstream [harness](https://github.com/baochip/bio-sim/blob/7e9c9615e1c900c7ddae1c4645a87078b217abc3/sim/sim_main.cpp#L339-L360) may perform bus reads during a run to poll for traps. These reads advance the design outside the normal monitor loop. DotDuet uses a contiguous delay for each transfer, sends all words before the first burst and inspects all four trap flags afterward. The optional input delay in the stress suite occurs before the candidate arrives.

The firmware deliberately avoids U- and J-type instructions and checks immediate encodings for the documented BIO phantom register errata. The independent receiver checks cell shape and clock edges without seeing the input. Only after decoding does the test bench compare the readings to the expected pair.
