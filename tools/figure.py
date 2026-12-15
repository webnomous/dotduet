"""Generate the README illustration from a recorded trace."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
trace = json.loads((root / "examples/traces.json").read_text(encoding="utf8"))[0]
row = trace["frames"][0]
paper, ink, mint, amber = "#f6f5ef", "#103531", "#a1edd0", "#ffc078"
image = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 524" width="1040" height="524">',
         '<title>Two rows, one latch. Only the first digit differs.</title>',
         '<desc>Captured GPIO trace comparing 131.75 to 431.75 on the BIO simulator.</desc>']


def rect(x, y, w, h, fill, radius=0):
    image.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}"/>')


def text(x, y, s, size, color, face="monospace", align="start"):
    image.append(f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" '
                 f'font-family="{face}" fill="{color}">{s}</text>')


rect(0, 0, 1040, 524, paper, 16)
rect(0, 0, 1040, 346, ink, 16)
text(34, 39, "DOTDUET     /     DABAO BIO", 17, mint)
text(1002, 39, "SIMULATOR CAPTURE    01", 16, mint, align="end")
rect(32, 59, 974, 1, "#41635d")
for r, tag in enumerate(("REFERENCE", "CANDIDATE")):
    y = 78 + 114*r
    number = row["a" if r == 0 else "b"]
    text(35, y+24, tag, 16, "#c3dcd5")
    text(32, y+76, number, 47, "#ffffff")
    for i, char in enumerate(" #" + number):
        x = 227 + 98*i
        different = bool(row["rows"][2][i])
        color = amber if different else mint
        rect(x, y, 83, 97, "#384e45" if different else "#19453f", 10)
        for d in range(6):
            on = row["rows"][r][i] & (1 << d)
            cx, cy = x + 31 + (d // 3)*21, y + 17 + (d % 3)*20
            image.append(f'<circle cx="{cx}" cy="{cy}" r="7" fill="{color if on else "#38605a"}"/>')
        text(x+41, y+85, char, 18, color, "monospace", "middle")
        if r == 1:
            rect(x+8, 310, 67, 5, amber if different else "#42605b", 2)
text(35, 320, "CHANGE RAIL", 16, "#c3dcd5")
end = trace["edges"][-1][0] + 384
for j, (pin, name) in enumerate([(2, "Clock"), (4, "Change"), (3, "Latch")]):
    y = 392 + 42*j
    text(34, y, name, 17, ink)
    v, path = 0, f"M142 {y}"
    for t, bus in trace["edges"]:
        new = (bus >> pin) & 1
        if new != v:
            path += f" H{142+862*t/end:.2f} V{y-22*new}"
            v = new
    color = "#9c431e" if j else "#0c675d"
    image.append(f'<path d="{path} H1004" fill="none" stroke="{color}" stroke-width="2.2"/>')
text(142, 508, "48 rising edges", 15, "#45605a")
text(1004, 508, f'Latch at cycle {row["latch"]:,}', 15, "#45605a", align="end")
image.append("</svg>")
(root / "examples/panel.svg").write_text("\n".join(image) + "\n", encoding="utf8")
