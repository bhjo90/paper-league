"""Draw the 37 rank badges into web/assets/ranks. Run after editing a tier's emblem or colour."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from league import RANKS, TIERS  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "web" / "assets" / "ranks"


def points(fn, lo, hi, n=48):
    return " ".join(f"{x:.1f},{fn(x):.1f}" for x in (lo + (hi - lo) * i / n for i in range(n + 1)))


def line(fn, lo=-20, hi=20, **attrs):
    extra = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<polyline points="{points(fn, lo, hi)}"{extra}/>'


def noise(x):
    return 3.2 * math.sin(5.1 * x) + 2.4 * math.sin(9.7 * x + 1.3) + 1.6 * math.sin(17.3 * x + 0.4)


# Each emblem is line art around the origin, inside a 48 x 48 box, standing for the scientist's work.
EMBLEMS = {
    # A right triangle with its right-angle mark.
    "Pythagoras": '<path d="M-18 15H18V-15Z"/><path d="M11 15V8H18"/>',
    # A string between two posts, sounding its fundamental.
    "Mersenne": '<path d="M-20 -9V9M20 -9V9"/><path d="M-20 0Q0 -24 20 0"/>'
                '<path d="M-20 0Q0 24 20 0" stroke-dasharray="3 4" opacity=".6"/>',
    # A prism splitting one ray into a fan.
    "Newton": '<path d="M-9 14H11L1 -12Z"/><path d="M-23 6L-4 2"/>'
              '<path d="M6 0L23 -8M6.6 2L23 1M7.4 4L23 10" opacity=".8"/>',
    # Two modes of one string, superposed.
    "Bernoulli": '<path d="M-21 0H21" opacity=".4"/><path d="M-20 0Q0 -26 20 0"/>'
                 + line(lambda x: -9 * math.sin(math.pi * (x + 20) / 20), opacity=".75"),
    # The unit circle with one radius drawn.
    "Euler": '<path d="M-22 0H22M0 -22V22" opacity=".4"/><circle r="15"/>'
             '<path d="M0 0L10.6 -10.6"/><circle cx="10.6" cy="-10.6" r="2.2" fill="currentColor"/>',
    # A square wave built from its first three odd harmonics.
    "Fourier": '<path d="M-21 0H21" opacity=".4"/>'
               + line(lambda x: -13 * sum(math.sin(k * math.pi * (x + 20) / 20) / k for k in (1, 3, 5))),
    # The bell curve.
    "Gauss": '<path d="M-21 14H21" opacity=".4"/>'
             + line(lambda x: 14 - 28 * math.exp(-(x / 7.5) ** 2 / 2)),
    # A Helmholtz resonator: a cavity with a neck.
    "Helmholtz": '<path d="M-4 -8.4A14 14 0 1 0 4 -8.4"/><path d="M-4 -8.4V-19M4 -8.4V-19M-9 -19H-4M4 -19H9"/>',
    # Waves spreading from a point.
    "Rayleigh": '<circle r="2.4" fill="currentColor"/><circle r="8"/>'
                '<circle r="14" opacity=".7"/><circle r="20" opacity=".4"/>',
    # A sine wave and its samples.
    "Nyquist": '<path d="M-21 0H21" opacity=".4"/>'
               + line(lambda x: -14 * math.sin(math.pi * (x + 20) / 20), opacity=".4", stroke_width="1.6")
               + "".join(f'<path d="M{x} 0V{-14 * math.sin(math.pi * (x + 20) / 20):.1f}"/>'
                         f'<circle cx="{x}" cy="{-14 * math.sin(math.pi * (x + 20) / 20):.1f}" r="2.6" fill="currentColor"/>'
                         for x in (-15, -5, 5, 15)),
    # A noisy record and the smooth signal recovered from it.
    "Wiener": line(lambda x: -10 * math.sin(math.pi * (x + 20) / 20) + noise(x / 6), opacity=".45", stroke_width="1.4")
              + line(lambda x: -10 * math.sin(math.pi * (x + 20) / 20)),
    # A turbulent cascade: each eddy feeds a smaller one.
    "Kolmogorov": '<circle cx="-10" cy="-2" r="10"/><circle cx="7" cy="7" r="6" opacity=".8"/>'
                  '<circle cx="16" cy="-3" r="3.6" opacity=".65"/><circle cx="20" cy="-11" r="2" opacity=".5"/>',
    # The binary symmetric channel.
    "Shannon": '<path d="M-15 -10H15M-15 10H15"/><path d="M-15 -10L15 10M-15 10L15 -10" opacity=".55"/>'
               + "".join(f'<circle cx="{x}" cy="{y}" r="3" fill="currentColor"/>' for x in (-15, 15) for y in (-10, 10)),
}

COLOURS = dict(zip(EMBLEMS, (
    "#b98f5a", "#cfa870", "#93a3b8", "#bcc8d6", "#62b8a4", "#48c2da", "#5a9cf2",
    "#8088f6", "#aa7af2", "#da72ca", "#f2728c", "#f49c4c", "#ffd75e")))


def chevrons(level):
    left = "".join(f'<path d="M{50 - 12 * i} 34L{41 - 12 * i} 50L{50 - 12 * i} 66"/>' for i in range(level))
    return left + f'<g transform="translate(200 0) scale(-1 1)">{left}</g>'


def badge(tier, level):
    colour, top = COLOURS[tier], tier == "Shannon"
    crown = ('<path d="M100 3.5l2 4.6 5 .5-3.8 3.3 1.2 4.9-4.4-2.7-4.4 2.7 1.2-4.9-3.8-3.3 5-.5z" '
             f'fill="{colour}" stroke="none"/>') if top else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100" width="200" height="100">
<defs><linearGradient id="p" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1d2a44"/><stop offset="1" stop-color="#0c1525"/></linearGradient></defs>
<rect x="1.5" y="1.5" width="197" height="97" rx="14" fill="url(#p)" stroke="{colour}" stroke-opacity="{.9 if top else .5}" stroke-width="{3 if top else 2}"/>
<g fill="none" stroke="{colour}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round">{chevrons(level)}</g>
<circle cx="100" cy="50" r="37" fill="#0a1220" stroke="{colour}" stroke-width="{3.4 if top else 2.6}"/>
<circle cx="100" cy="50" r="31.5" fill="none" stroke="{colour}" stroke-opacity=".35" stroke-width="1.2"/>
<g transform="translate(100 50) scale(1.15)" color="{colour}" fill="none" stroke="{colour}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">{EMBLEMS[tier]}</g>
{crown}</svg>
'''


def main():
    assert list(EMBLEMS) == [english for _, english in TIERS], "one emblem per tier, in ladder order"
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.svg"):
        old.unlink()
    for _, _, english in RANKS:
        tier, _, division = english.partition(" ")
        level = {"III": 1, "II": 2, "I": 3, "": 3}[division]
        (OUT / (english.lower().replace(" ", "-") + ".svg")).write_text(badge(tier, level), encoding="utf-8", newline="\n")
    print(len(list(OUT.glob("*.svg"))), "badges")


if __name__ == "__main__":
    main()
