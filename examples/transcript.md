# DotDuet video transcript

The video shows the slowed-down pin output of a Baochip BIO simulation. It contains no speech. The low and high tones mark completed comparisons and the short double tick marks a rejected input.

## 00:00 · One digit changes the bill

A fictional invoice read 131.75. An OCR test returned 431.75. DotDuet shows both amounts in Braille and flags the digit that changed.

## 00:09 · The host sends only two numbers

Each input carries a tag, a row number and five decimal digits. These two words have tag 01. The BIO computes every dot and every clock edge.

## 00:19 · Four I/O cores share the job

The first core checks the pair. Two workers translate the rows independently. The last core creates the change marker and clocks out the three data lanes.

## 00:30 · Reading the simulator pins

The cursor follows recorded GPIO transitions, slowed down for inspection. At each rising clock edge, the panel samples row A, row B and the change rail.

## 00:41 · One pulse updates both rows

The shift registers collect the bits before the panel shows either number. After 48 rising edges, a single latch makes both complete readings visible.

## 00:51 · A one-cent change can affect two digits

Compare 041.09 with 041.10. The tenths and hundredths both change. The separate change rail leaves the Braille characters untouched.

## 01:01 · What if the second reading never arrives?

The input includes one complete pair and the start of another. Pending stays high. There is no second latch, so the previous pair stays in place.

## 01:11 · Mismatched tags never reach the latch

This reference and candidate belong to different pairs. Reject rises. The clock, latch and data lanes stay low.

## 01:19 · An invalid digit and a clean recovery

The first pair contains a nondecimal digit. BIO 0 rejects it. The next correctly tagged pair goes through without resetting the four cores.

## 01:29 · Four queued comparisons

Four pairs fill the eight-word input queue. Watch the panel change at each tick. A readiness signal passes between the workers. Only the clock core clears the start signal.

## 01:41 · The output timing matters

Without synchronized output, the bit intervals vary by one cycle. Snapping all three lanes to BIO 3 gives exactly 256 cycles per bit at divider 128.

## 01:51 · Try a pair of your own

The independent decoder checked 1,591 latched comparisons across 525 simulator runs. Open the replay or run the firmware with Baochip BIO-sim. A physical panel is the next test.
