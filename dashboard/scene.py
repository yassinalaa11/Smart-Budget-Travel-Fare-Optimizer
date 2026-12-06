"""Look and feel for the SmartFare dashboard.

Draws a stylized sky behind the page, a skyline for the chosen destination, and sends an
airliner climbing out from behind the skyline on every mouse click. Everything is drawn in
code (no photos needed). Call `apply_theme()` once, then `set_scene("dubai")` on every run.
"""

import json
import math
import random
import re

import streamlit as st

# ----------------------------------------------------------------------------------------
# Skylines. Each is an SVG path in a 1600 x 320 box, ground line at y = 320.
# ----------------------------------------------------------------------------------------
W, H = 1600, 320


def _rect(x, y, w, h=None):
    h = (H - y) if h is None else h
    return f"M{x:.0f} {y:.0f}h{w:.0f}v{h:.0f}h-{w:.0f}z"


def _blocks(seed, hmin, hmax, wmin, wmax, gaps=(), step=(0, 6)):
    """Random rows of plain buildings; `gaps` are x-ranges left empty for landmarks."""
    rnd = random.Random(seed)
    d, x = [], 0
    while x < W:
        w = rnd.randint(wmin, wmax)
        if not any(a - w < x < b for a, b in gaps):
            d.append(_rect(x, H - rnd.randint(hmin, hmax), w))
        x += w + rnd.randint(*step)
    return "".join(d)


def _hills(seed, base, amp, period, wmin=10, wmax=22, lift=(8, 34)):
    """Houses stacked up a rolling hillside (used for Amman)."""
    rnd = random.Random(seed)
    d, x = [], 0
    while x < W:
        w = rnd.randint(wmin, wmax)
        top = base - amp * math.sin(x / period) - rnd.randint(*lift)
        d.append(_rect(x, top, w))
        x += w + rnd.randint(0, 3)
    return "".join(d)


def _dome(cx, base, r, squash=0.85):
    return f"M{cx - r:.0f} {base:.0f}a{r} {r * squash:.1f} 0 0 1 {2 * r:.0f} 0z"


def _minaret(x, top, w=7, base=H):
    return (
        f"M{x - w / 2:.1f} {base}V{top + 26}h{w}V{base}z"          # shaft
        f"M{x - w / 2 - 2:.1f} {top + 26}h{w + 4}v-5h-{w + 4}z"     # balcony
        f"M{x - w / 2 + 0.5:.1f} {top + 21}L{x:.1f} {top}L{x + w / 2 - 0.5:.1f} {top + 21}z"  # cap
    )


def _poly(*pts):
    return "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in pts) + "z"


def _sky_city(far, near):
    return (
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice" aria-hidden="true">'
        f'<path class="far" d="{far}"/><path class="near" d="{near}"/></svg>'
    )


def _dubai():
    burj = _poly(
        (772, H), (775, 205), (783, 205), (785, 150), (792, 150), (794, 105), (798, 105),
        (800, 14), (802, 105), (806, 105), (808, 150), (815, 150), (817, 205), (825, H),
    )
    sail = _poly((1138, H), (1146, 175), (1152, 112), (1196, 205), (1188, H)) + _rect(1120, 300, 90, 20)
    towers = "".join(_poly((x, H), (x, t + 24), (x + w, t), (x + w, H)) for x, t, w in
                     [(640, 120, 30), (690, 170, 26), (905, 150, 34), (960, 100, 28), (1020, 190, 30), (1260, 140, 32)])
    gaps = [(760, 840), (1110, 1220)]
    return _sky_city(_blocks(11, 40, 130, 20, 44, gaps), burj + sail + towers + _blocks(12, 10, 70, 24, 56, gaps))


def _jeddah():
    tower = _poly((884, H), (893, 70), (902, 12), (911, 70), (920, H))
    fountain = _poly((449, H), (449.8, 40), (450.2, 40), (451, H)) + _poly((430, H), (449.6, 90), (470, H))
    mosque = _rect(1240, 292, 80, 28) + _dome(1280, 292, 20) + _minaret(1248, 190) + _minaret(1312, 190)
    waves = "M0 312 Q 40 304 80 312 T 160 312 T 240 312 T 320 312 T 400 312 T 480 312 T 560 312 T 640 312 T 720 312 T 800 312 T 880 312 T 960 312 T 1040 312 T 1120 312 T 1200 312 T 1280 312 T 1360 312 T 1440 312 T 1520 312 T 1600 312 V320 H0z"
    gaps = [(860, 940), (1230, 1330)]
    return _sky_city(_blocks(21, 30, 110, 22, 50, gaps), tower + fountain + mosque + _blocks(22, 8, 60, 26, 60, gaps) + waves)


def _riyadh():
    kingdom = "M738 320V70Q770 160 802 70V320z" + _rect(764, 118, 12, 6)
    faisaliyah = _rect(1096, 150, 12) + "M1090 150a18 18 0 1 1 30 0z" + _poly((1099, 112), (1102, 40), (1105, 112)) + \
        "M1102 128m-17 0a17 17 0 1 0 34 0a17 17 0 1 0 -34 0z"
    masmak = _rect(420, 200, 36) + _rect(414, 190, 48, 10) + _rect(420, 175, 10, 15) + _rect(446, 175, 10, 15)
    gaps = [(720, 820), (1080, 1130), (400, 480)]
    return _sky_city(_blocks(31, 30, 120, 22, 46, gaps), kingdom + faisaliyah + masmak + _blocks(32, 8, 62, 26, 58, gaps))


def _doha():
    aspire = _rect(1002, 110, 12) + "M985 88a23 40 0 1 0 46 0a23 40 0 1 0 -46 0z" + _poly((1006, 50), (1008, 6), (1010, 50))
    west_bay = "".join(_poly((x, H), (x, t + 30), (x + w, t), (x + w, H)) for x, t, w in
                       [(560, 110, 34), (606, 70, 38), (656, 140, 32), (700, 100, 36), (760, 150, 30), (810, 90, 34)])
    cyl = _rect(1150, 130, 40) + _dome(1170, 130, 20, 0.35)
    dhow = "M200 314Q270 336 350 314L338 305H214z" + _poly((282, 305), (276, 232), (352, 305)) + _poly((270, 305), (268, 250), (230, 305))
    gaps = [(550, 850), (975, 1040), (1140, 1200)]
    return _sky_city(_blocks(41, 30, 120, 20, 42, gaps), aspire + west_bay + cyl + dhow + _blocks(42, 8, 56, 24, 52, gaps))


def _amman():
    far = _hills(51, 220, 36, 190, 12, 26, (6, 22))
    near = _hills(52, 262, 24, 140, 10, 20, (4, 18))
    mosque = _rect(520, 232, 52, 88) + _dome(546, 232, 26, 0.9) + _minaret(512, 150) + _minaret(580, 150)
    temple = _rect(1168, 262, 90, 6) + "".join(_rect(1172 + i * 24, 220, 7, 42) for i in range(4)) + _poly((1166, 220), (1213, 196), (1260, 220))
    return _sky_city(far, near + mosque + temple + _rect(0, 300, W, 20))


def _istanbul():
    ayasofya = (
        _rect(700, 238, 160, 82) + _dome(780, 238, 52, 0.95) + _dome(722, 250, 24, 0.9) + _dome(838, 250, 24, 0.9)
        + _minaret(678, 150, 8) + _minaret(882, 150, 8) + _rect(760, 180, 40, 10)
    )
    blue = _rect(340, 262, 120, 58) + _dome(400, 262, 36, 0.9) + _dome(362, 270, 18, 0.9) + _dome(438, 270, 18, 0.9) \
        + _minaret(330, 170, 7) + _minaret(470, 170, 7) + _minaret(344, 200, 6) + _minaret(456, 200, 6)
    galata = _rect(1182, 130, 30, 190) + _rect(1176, 124, 42, 10) + _poly((1176, 124), (1197, 82), (1218, 124)) + _rect(1190, 100, 14, 24)
    gaps = [(320, 500), (670, 910), (1160, 1240)]
    water = _rect(0, 308, W, 12)
    return _sky_city(_hills(61, 240, 26, 210, 12, 26, (4, 20)), ayasofya + blue + galata + _blocks(62, 8, 46, 24, 50, gaps) + water)


def _cairo():
    pyramids = _poly((300, H), (420, 190), (540, H)) + _poly((480, H), (560, 224), (640, H)) + _poly((620, H), (676, 256), (732, H))
    tower = _poly((1010, H), (1018, 130), (1034, 130), (1042, H)) + "M1026 130m-24 0a24 20 0 1 0 48 0z" + _rect(1024, 70, 4, 40)
    mosque = _rect(1180, 252, 70, 68) + _dome(1215, 252, 24) + _minaret(1170, 160) + _minaret(1260, 160)
    gaps = [(290, 740), (1000, 1050), (1160, 1280)]
    return _sky_city(_blocks(71, 20, 100, 22, 46, gaps), pyramids + tower + mosque + _blocks(72, 6, 48, 26, 56, gaps))


def _ring(cx, cy, r, t):
    """A hollow circle (used for the London Eye)."""
    ri = r - t
    return (f"M{cx - r} {cy}a{r} {r} 0 1 1 {2 * r} 0a{r} {r} 0 1 1 -{2 * r} 0z"
            f"M{cx - ri} {cy}a{ri} {ri} 0 1 0 {2 * ri} 0a{ri} {ri} 0 1 0 -{2 * ri} 0z")


def _hole(x, y, w, h):
    """A rectangular window cut out of a building."""
    return f"M{x} {y}v{h}h{w}v-{h}z"


def _london():
    big_ben = _rect(522, 100, 28, 220) + _poly((518, 100), (536, 36), (554, 100)) + _rect(516, 92, 40, 10) + _rect(534, 20, 4, 18)
    parliament = _rect(380, 262, 140, 58) + "".join(_rect(392 + i * 36, 238, 10, 26) + _poly((390 + i * 36, 238), (397 + i * 36, 214), (404 + i * 36, 238)) for i in range(3))
    eye = _ring(1160, 206, 112, 5) + _rect(1156, 206, 8, 114) + _poly((1120, 320), (1160, 206), (1200, 320), (1190, 320), (1160, 230), (1130, 320))
    shard = _poly((940, 320), (978, 14), (1016, 320))
    bridge = _rect(1280, 170, 30, 150) + _poly((1278, 170), (1295, 130), (1312, 170)) + _rect(1396, 170, 30, 150) + _poly((1394, 170), (1411, 130), (1428, 170)) \
        + _rect(1310, 196, 86, 6) + _rect(1250, 262, 60, 7) + _rect(1396, 262, 60, 7)
    gaps = [(370, 570), (930, 1030), (1040, 1280), (1270, 1470)]
    return _sky_city(_blocks(81, 30, 100, 22, 46, gaps), big_ben + parliament + shard + eye + bridge + _blocks(82, 8, 56, 26, 58, gaps))


def _paris():
    pts = [(690, 320), (710, 320), (742, 252), (758, 252), (790, 320), (810, 320), (778, 196), (770, 150), (764, 100), (758, 50), (750, 6),
           (742, 50), (736, 100), (730, 150), (722, 196)]
    eiffel = _poly(*pts) + _rect(722, 196, 56, 5) + _rect(732, 140, 36, 4)
    sacre = _rect(1180, 250, 80, 70) + _dome(1220, 250, 30, 1.1) + _dome(1188, 258, 12) + _dome(1252, 258, 12) + _rect(1217, 190, 6, 14)
    invalides = _rect(380, 262, 90, 58) + _dome(425, 262, 28, 1.1) + _rect(423, 205, 4, 16)
    gaps = [(670, 830), (1170, 1270), (370, 480)]
    return _sky_city(_blocks(91, 24, 70, 22, 40, gaps), eiffel + sacre + invalides + _blocks(92, 8, 50, 24, 44, gaps))


def _frankfurt():
    towers = ""
    for x, top, w in [(560, 90, 44), (620, 150, 40), (690, 60, 46), (760, 120, 36), (880, 40, 50), (950, 130, 42), (1020, 100, 40), (1090, 160, 38)]:
        towers += _rect(x, top, w) + _rect(x + w // 2 - 1, top - 26, 2, 26)
    main = _rect(1150, 70, 46) + _poly((1150, 70), (1173, 40), (1196, 70)) + _rect(1172, 6, 2, 36)
    gaps = [(550, 1200)]
    water = _rect(0, 310, W, 10)
    return _sky_city(_blocks(101, 30, 90, 24, 50, gaps), towers + main + _blocks(102, 8, 50, 26, 56, gaps) + water)


def _rome():
    colosseum = _rect(260, 220, 250, 100) + "".join(_hole(272 + i * 24, y, 12, 17) for i in range(10) for y in (232, 262, 292))
    peters = _rect(930, 210, 150, 110) + _dome(1005, 210, 62, 1.0) + _rect(1001, 128, 8, 22) + _rect(1003, 116, 4, 14)
    pines = "".join(_rect(x, 252, 5, 68) + _dome(x + 2, 262, 30, 0.45) for x in (600, 640, 700, 1130, 1200))
    gaps = [(250, 520), (920, 1090), (590, 730), (1120, 1240)]
    return _sky_city(_hills(111, 250, 24, 200, 12, 26, (6, 24)), colosseum + peters + pines + _blocks(112, 6, 46, 26, 54, gaps))


def _athens():
    rock = _poly((340, 320), (400, 236), (720, 236), (790, 320))
    columns = "".join(_rect(436 + i * 34, 188, 10, 40) for i in range(8))
    parthenon = rock + _rect(424, 226, 276, 12) + columns + _rect(424, 176, 276, 12) + _poly((424, 176), (562, 142), (700, 176))
    gaps = [(330, 800)]
    return _sky_city(_hills(121, 250, 26, 220, 10, 22, (4, 22)), parthenon + _blocks(122, 10, 44, 22, 46, gaps))


def _abu_dhabi():
    mosque = _rect(560, 262, 480, 58) + _dome(800, 262, 66, 1.0) + _dome(690, 262, 34, 1.0) + _dome(910, 262, 34, 1.0) \
        + _dome(610, 270, 20, 1.0) + _dome(990, 270, 20, 1.0) + _rect(796, 168, 8, 16) \
        + _minaret(540, 130, 9) + _minaret(1060, 130, 9) + _minaret(580, 160, 7) + _minaret(1020, 160, 7)
    etihad = "".join(_poly((x, H), (x, t + 40), (x + 36, t), (x + 36, H)) for x, t in [(1180, 90), (1226, 50), (1272, 120), (1318, 70)])
    gaps = [(530, 1080), (1170, 1360)]
    return _sky_city(_blocks(131, 20, 90, 24, 50, gaps), mosque + etihad + _blocks(132, 8, 48, 26, 56, gaps))


def _new_york():
    empire = _rect(700, 170, 56) + _rect(710, 128, 36) + _rect(718, 96, 20) + _poly((722, 96), (728, 30), (734, 96)) + _rect(727, 6, 2, 26)
    wtc = _poly((880, 320), (890, 90), (910, 90), (920, 320)) + _poly((890, 90), (900, 6), (910, 90))
    chrysler = _rect(1080, 150, 44) + _poly((1080, 150), (1102, 70), (1124, 150)) + _poly((1096, 70), (1102, 8), (1108, 70))
    gaps = [(690, 770), (870, 930), (1070, 1135)]
    return _sky_city(_blocks(141, 50, 170, 20, 40, gaps), empire + wtc + chrysler + _blocks(142, 30, 130, 22, 44, gaps))


def _toronto():
    cn = _poly((792, 320), (797, 124), (803, 124), (808, 320)) + _poly((774, 108), (826, 108), (814, 126), (786, 126)) + _rect(780, 100, 40, 10) \
        + _poly((797, 100), (800, 4), (803, 100))
    dome = _dome(960, 292, 52, 0.55) + _rect(908, 292, 104, 28)
    gaps = [(760, 840), (900, 1020)]
    return _sky_city(_blocks(151, 40, 140, 20, 42, gaps), cn + dome + _blocks(152, 20, 100, 22, 46, gaps) + _rect(0, 312, W, 8))


def _mumbai():
    gateway = _rect(560, 236, 110, 84) + "M606 320h18v-34a9 9 0 0 0 -18 0z" + _dome(615, 232, 16, 1.0) + _dome(572, 238, 10) + _dome(658, 238, 10) + _rect(556, 232, 118, 6)
    pylons = "".join(_rect(x, 60, 10, 260) for x in (1040, 1230))
    cables = "".join(_poly((px + 5, 62), (px + 5 + d, 296), (px + 7 + d, 296)) for px in (1040, 1230) for d in range(-150, 151, 30) if d)
    sea_link = pylons + cables + _rect(880, 292, 560, 8) + _rect(0, 312, W, 8)
    gaps = [(550, 680), (870, 1450)]
    return _sky_city(_blocks(161, 40, 150, 22, 44, gaps), gateway + sea_link + _blocks(162, 20, 90, 24, 50, gaps))


# ----------------------------------------------------------------------------------------
# Scenes: sky colours, light source, cloud tint, skyline tints.
# ----------------------------------------------------------------------------------------
SCENES = {
    "cairo": dict(sky="#0f2a5c 0%,#2f6db0 45%,#8ec5ea 80%,#ffe2b8 100%", sun=(58, 80, "255,226,170"), stars=0.0,
                  cloud="255,255,255,.55", far="#4a82b4", near="#10284a", city=_cairo()),
    "dubai": dict(sky="#15123f 0%,#4b2a7a 36%,#c8478a 66%,#ff9a5a 88%,#ffd08a 100%", sun=(72, 78, "255,170,110"), stars=0.5,
                  cloud="255,170,160,.5", far="#6a3a82", near="#1a1233", city=_dubai()),
    "jeddah": dict(sky="#0e3a6b 0%,#1e7fa8 40%,#5fc0c9 70%,#ffd9a0 100%", sun=(26, 74, "255,224,160"), stars=0.0,
                   cloud="255,255,255,.6", far="#3a8da6", near="#0d3550", city=_jeddah()),
    "riyadh": dict(sky="#27203f 0%,#8a4a5d 35%,#e58a54 68%,#ffd27a 100%", sun=(50, 80, "255,214,140"), stars=0.2,
                   cloud="255,200,150,.5", far="#a8645a", near="#3a1e2a", city=_riyadh()),
    "doha": dict(sky="#050c24 0%,#0c2a5a 45%,#14607f 80%,#2cb5b5 100%", sun=(80, 22, "225,235,255"), stars=1.0,
                 cloud="120,170,220,.28", far="#164470", near="#040d22", city=_doha()),
    "amman": dict(sky="#3b4f8a 0%,#8f7fb0 38%,#f0a77a 72%,#ffd9a1 100%", sun=(22, 68, "255,214,150"), stars=0.0,
                  cloud="255,225,200,.6", far="#b98a82", near="#4a3447", city=_amman()),
    "istanbul": dict(sky="#2a2d6b 0%,#7a4f9a 35%,#f08a8a 68%,#ffc58a 100%", sun=(34, 76, "255,200,150"), stars=0.15,
                     cloud="255,190,200,.55", far="#93628f", near="#2a1e4a", city=_istanbul()),
    "london": dict(sky="#1d2540 0%,#4a5a85 40%,#c88aa0 72%,#ffc9a0 100%", sun=(30, 80, "255,190,160"), stars=0.15,
                   cloud="210,215,235,.5", far="#5d6a94", near="#161b33", city=_london()),
    "paris": dict(sky="#241a4a 0%,#7c4a8c 38%,#f08aa0 70%,#ffd2a0 100%", sun=(62, 78, "255,200,180"), stars=0.2,
                  cloud="255,205,215,.55", far="#8a5a90", near="#241a40", city=_paris()),
    "frankfurt": dict(sky="#0f2748 0%,#2f5f93 45%,#7fb0cf 75%,#f2d7b0 100%", sun=(75, 80, "255,225,180"), stars=0.0,
                      cloud="235,242,255,.55", far="#4d7ca6", near="#0f2240", city=_frankfurt()),
    "rome": dict(sky="#3a1f3f 0%,#9a4a4a 38%,#f08a4a 70%,#ffd08a 100%", sun=(45, 78, "255,190,110"), stars=0.1,
                 cloud="255,190,150,.5", far="#b0604a", near="#3a1a28", city=_rome()),
    "athens": dict(sky="#12427a 0%,#2f86c0 42%,#8ccfe0 74%,#ffe0a8 100%", sun=(68, 72, "255,232,170"), stars=0.0,
                   cloud="255,255,255,.6", far="#5aa0c0", near="#1d3d5c", city=_athens()),
    "abudhabi": dict(sky="#15305a 0%,#2f7f9a 40%,#f2a98a 76%,#ffe0b0 100%", sun=(40, 78, "255,214,160"), stars=0.1,
                     cloud="255,215,190,.5", far="#5f9aa8", near="#17304a", city=_abu_dhabi()),
    "newyork": dict(sky="#0c1034 0%,#2f2f78 38%,#b0507f 68%,#ff9c5a 100%", sun=(55, 80, "255,170,110"), stars=0.6,
                    cloud="230,160,190,.4", far="#52407e", near="#0c1030", city=_new_york()),
    "toronto": dict(sky="#0a1b3c 0%,#1f4f86 45%,#5f9fc0 78%,#e6c7a0 100%", sun=(20, 26, "230,238,255"), stars=0.5,
                    cloud="170,200,230,.35", far="#2e5a86", near="#09162e", city=_toronto()),
    "mumbai": dict(sky="#2b1d4a 0%,#8a3f6a 36%,#f07a5a 68%,#ffc47a 100%", sun=(35, 76, "255,190,120"), stars=0.2,
                   cloud="255,180,160,.5", far="#a0506a", near="#2e1830", city=_mumbai()),
}

# Which scene goes with which airport code the API uses.
CITY_SCENE = {
    "DXB": "dubai", "JED": "jeddah", "RUH": "riyadh", "DOH": "doha", "AMM": "amman", "IST": "istanbul",
    "LHR": "london", "CDG": "paris", "FRA": "frankfurt", "FCO": "rome", "ATH": "athens",
    "AUH": "abudhabi", "JFK": "newyork", "YYZ": "toronto", "BOM": "mumbai",
}

# ----------------------------------------------------------------------------------------
# Page styling (glass cards, type, widgets).
# ----------------------------------------------------------------------------------------
CSS = """
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600;9..144,700&family=DM+Sans:wght@400;500;600;700&display=swap');
:root{
  --ink:#f5f7ff; --ink-2:rgba(236,241,255,.74); --ink-3:rgba(236,241,255,.52);
  --glass:rgba(14,20,48,.46); --glass-2:rgba(14,20,48,.40); --edge:rgba(255,255,255,.18);
  --gold:#ffc27a; --good:#6ee7c8; --warn:#ffb86b; --calm:#8fd0ff; --radius:22px;
}
html, body, .stApp, [class*="st-"], button, input, textarea { font-family:'DM Sans',system-ui,sans-serif; }
html, body { background:#0b1530; }
.stApp { background:transparent !important; z-index:1; color:var(--ink); }
[data-testid="stHeader"], [data-testid="stToolbar"] { background:transparent !important; }
#MainMenu, footer, [data-testid="stAppDeployButton"], [data-testid="stDecoration"] { display:none !important; }
.block-container { max-width:1120px; padding:3.2rem 1.4rem 6rem; }
h1,h2,h3,h4 { font-family:'Fraunces',Georgia,serif !important; color:var(--ink) !important; letter-spacing:-.01em; font-weight:600 !important; }
p, label, li, span, div { color:inherit; }
a { color:var(--gold) !important; }

/* hero */
.sf-brand { display:flex; align-items:center; gap:.55rem; font-weight:700; letter-spacing:.02em; color:var(--ink); opacity:.95; font-size:1rem; }
.sf-brand svg { width:22px; height:22px; }
.sf-hero h1 { font-size:clamp(2.6rem,7vw,4.8rem) !important; line-height:1.02 !important; margin:.35rem 0 .5rem !important; padding:0 !important;
  text-shadow:0 2px 30px rgba(0,0,0,.35); }
.sf-hero { margin-bottom:1.3rem; }
[data-testid="stHeadingActionElements"], .sf-hero h1 a { display:none !important; }
.sf-hero p { font-size:1.12rem; max-width:34rem; color:var(--ink-2); margin:0 0 1.1rem; text-shadow:0 1px 14px rgba(0,0,0,.35); }
.sf-note { display:inline-flex; gap:.5rem; align-items:center; font-size:.82rem; color:var(--ink-2); background:var(--glass-2);
  border:1px solid var(--edge); border-radius:999px; padding:.3rem .8rem; backdrop-filter:blur(10px); -webkit-backdrop-filter:blur(10px); }

/* destination pills */
[data-testid="stPills"] button, [data-testid="stSegmentedControl"] button {
  background:var(--glass) !important; border:1px solid var(--edge) !important; color:var(--ink) !important; border-radius:999px !important;
  backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px); padding:.35rem 1rem !important; font-weight:600 !important; }
[data-testid="stPills"] button[aria-checked="true"], [data-testid="stPills"] button[aria-pressed="true"], [data-testid="stPills"] button[kind="pillsActive"] {
  background:var(--gold) !important; color:#2a1a08 !important; border-color:var(--gold) !important; }

/* glass surfaces */
.sf-glass, [data-testid="stForm"], [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] [data-testid="stPlotlyChart"]), [data-testid="stExpander"], div[data-testid="stMetric"] {
  background:var(--glass) !important; border:1px solid var(--edge) !important; border-radius:var(--radius) !important;
  backdrop-filter:blur(22px) saturate(1.35); -webkit-backdrop-filter:blur(22px) saturate(1.35);
  box-shadow:0 18px 50px rgba(3,8,28,.28), inset 0 1px 0 rgba(255,255,255,.22); }
.sf-glass { padding:1.2rem 1.35rem; margin-bottom:1rem; }
[data-testid="stForm"] { padding:1.2rem 1.35rem; }
div[data-testid="stMetric"] { padding:.9rem 1.1rem; }
div[data-testid="stMetricLabel"] p { color:var(--ink-2) !important; }
div[data-testid="stMetricValue"] { font-family:'Fraunces',serif; }

/* tabs */
[data-baseweb="tab-list"] { gap:1.7rem !important; border-bottom:1px solid var(--edge); margin-top:.6rem; }
button[data-baseweb="tab"] { color:var(--ink-2) !important; font-weight:600; padding:.8rem .1rem !important; background:transparent !important; }
button[data-baseweb="tab"] p { font-size:1.02rem; }
button[data-baseweb="tab"][aria-selected="true"] { color:var(--ink) !important; }
[data-baseweb="tab-highlight"] { background:var(--gold) !important; height:3px !important; border-radius:3px; }
[data-baseweb="tab-border"] { background:transparent !important; }

/* inputs */
[data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="base-input"], [data-testid="stDateInputField"], textarea, input {
  background:rgba(8,14,38,.5) !important; color:var(--ink) !important; border-color:var(--edge) !important; border-radius:14px !important; }
[data-testid="stWidgetLabel"] p, label p { color:var(--ink-2) !important; font-weight:500; }
.stButton > button, .stFormSubmitButton > button, [data-testid="stLinkButton"] a, [data-testid="stBaseLinkButton-secondary"] {
  background:rgba(255,255,255,.10) !important; color:var(--ink) !important; border:1px solid var(--edge) !important; border-radius:14px !important;
  font-weight:600 !important; backdrop-filter:blur(10px); transition:transform .15s, background .15s; }
.stButton > button:hover, [data-testid="stLinkButton"] a:hover { background:rgba(255,255,255,.2) !important; transform:translateY(-1px); }
.stFormSubmitButton > button, button[kind="primary"] { background:var(--gold) !important; color:#2a1a08 !important; border-color:var(--gold) !important; }
[data-testid="stAlert"] { background:var(--glass) !important; border:1px solid var(--edge); border-radius:16px; backdrop-filter:blur(16px); }

/* verdict */
.sf-verdict { display:flex; gap:1.1rem; align-items:center; padding:1.3rem 1.5rem; border-radius:var(--radius); margin-bottom:1rem;
  background:var(--glass); border:1px solid var(--edge); backdrop-filter:blur(22px) saturate(1.35); -webkit-backdrop-filter:blur(22px) saturate(1.35);
  box-shadow:0 18px 50px rgba(3,8,28,.28), inset 0 1px 0 rgba(255,255,255,.22); }
.sf-verdict .dot { width:14px; height:14px; border-radius:50%; flex:none; box-shadow:0 0 0 6px color-mix(in srgb, var(--c) 25%, transparent); background:var(--c); }
.sf-verdict h3 { margin:0 !important; font-size:1.7rem !important; color:var(--c) !important; }
.sf-verdict p { margin:.2rem 0 0; color:var(--ink-2); }

/* stat tiles, deal rows */
.sf-stats { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:.8rem; margin-bottom:1rem; }
.sf-stat { padding:.9rem 1.1rem; border-radius:18px; background:var(--glass-2); border:1px solid var(--edge); backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px); }
.sf-stat small { display:block; color:var(--ink-3); font-size:.8rem; margin-bottom:.15rem; }
.sf-stat b { font-family:'Fraunces',serif; font-size:1.55rem; font-weight:600; }
.sf-stat span { display:block; color:var(--ink-3); font-size:.78rem; margin-top:.1rem; }
.sf-row { display:grid; grid-template-columns:1fr auto; gap:.2rem 1rem; align-items:center; padding:.85rem 1.1rem; margin-bottom:.55rem; border-radius:18px;
  background:var(--glass-2); border:1px solid var(--edge); backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px); }
.sf-row .t { font-weight:600; font-size:1.02rem; } .sf-row .s { color:var(--ink-3); font-size:.84rem; grid-column:1; }
.sf-row .p { font-family:'Fraunces',serif; font-weight:600; font-size:1.3rem; text-align:right; grid-row:1 / span 2; grid-column:2; color:var(--gold); }
.sf-row.best { border-color:rgba(255,194,122,.7); box-shadow:0 0 0 1px rgba(255,194,122,.35), 0 10px 34px rgba(255,160,90,.14); }
.sf-tag { display:inline-block; font-size:.72rem; font-weight:700; padding:.1rem .55rem; border-radius:999px; background:rgba(255,194,122,.2); color:var(--gold); margin-left:.5rem; vertical-align:middle; }
.sf-tag.g { background:rgba(110,231,200,.18); color:var(--good); }
.sf-h { text-shadow:0 1px 14px rgba(5,8,28,.55); margin:1.4rem 0 .6rem; font-family:'Fraunces',serif; font-size:1.35rem; font-weight:600; }
.sf-sub { text-shadow:0 1px 12px rgba(5,8,28,.7); color:var(--ink-2); font-size:.88rem; margin:-.3rem 0 .8rem; }

/* layers drawn by the script */
#sf-sky, #sf-clouds, #sf-fx, #sf-city { position:fixed; inset:0; pointer-events:none; z-index:0; overflow:hidden; }
.sf-bg { position:absolute; inset:0; opacity:0; transition:opacity 1.4s ease; }
.sf-bg.on { opacity:1; }
.sf-glow { position:absolute; width:90vmax; height:90vmax; border-radius:50%; transform:translate(-50%,-50%); }
.sf-stars { position:absolute; inset:0 0 40% 0; }
.sf-stars i { position:absolute; width:2px; height:2px; border-radius:50%; background:#fff; animation:twinkle 4s ease-in-out infinite; }
@keyframes twinkle { 0%,100%{opacity:.25} 50%{opacity:1} }
.sf-cloudrow { position:absolute; left:0; width:200vw; will-change:transform; color:rgba(255,255,255,.5); transition:color 1.4s; }
.sf-cloudrow svg { width:100%; height:100%; display:block; }
@keyframes drift { from{transform:translateX(0)} to{transform:translateX(-50%)} }
.sf-cityl { position:absolute; left:0; right:0; bottom:0; height:min(34vh,400px); opacity:0; transition:opacity 1.4s ease; }
.sf-cityl.on { opacity:1; }
.sf-cityl svg { width:100%; height:100%; display:block; }
.sf-cityl .far { fill:var(--far); opacity:.8; } .sf-cityl .near { fill:var(--near); }
.sf-plane { position:absolute; left:0; top:0; will-change:transform, opacity; filter:drop-shadow(0 8px 14px rgba(0,0,0,.25)); }
@media (prefers-reduced-motion: reduce) { .sf-cloudrow { animation:none !important; } .sf-stars i { animation:none; } }
"""

# ----------------------------------------------------------------------------------------
# The airliner (faces right). White body, soft shading, coloured tail.
# ----------------------------------------------------------------------------------------
PLANE_SVG = """
<svg viewBox="0 0 400 120" width="400" height="120" xmlns="http://www.w3.org/2000/svg">
<defs>
 <linearGradient id="sfb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset=".55" stop-color="#e9eef6"/><stop offset="1" stop-color="#aab6c8"/></linearGradient>
 <linearGradient id="sfw" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#dfe6f0"/><stop offset="1" stop-color="#8d9bb2"/></linearGradient>
 <linearGradient id="sft" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffb066"/><stop offset="1" stop-color="#e0553d"/></linearGradient>
 <linearGradient id="sfe" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f4f7fb"/><stop offset="1" stop-color="#8793a8"/></linearGradient>
</defs>
<path d="M72 42 L38 4 L66 4 L112 44 Z" fill="url(#sft)"/>
<path d="M60 70 L18 60 L30 54 L92 62 Z" fill="url(#sfw)"/>
<path d="M118 66 L196 64 L146 96 L132 96 Z" fill="url(#sfw)" opacity=".92"/>
<path d="M16 44 C 40 43 80 40 130 38 L292 36 C 336 36 372 48 392 62 C 372 78 330 84 280 85 L120 86 C 76 85 40 72 16 44 Z" fill="url(#sfb)"/>
<path d="M40 66 C 90 80 230 82 336 74 C 316 82 290 85 270 85 L120 86 C 84 85 56 78 40 66Z" fill="#9aa8bd" opacity=".55"/>
<path d="M48 62 L388 62" stroke="#dc6a45" stroke-width="2.2" opacity=".9" fill="none"/>
<path d="M350 46 C 366 46 380 52 388 60 L346 60 Z" fill="#33445f"/>
<g fill="#33445f">
 <rect x="104" y="50" width="7" height="8" rx="3"/><rect x="118" y="50" width="7" height="8" rx="3"/><rect x="132" y="50" width="7" height="8" rx="3"/>
 <rect x="146" y="50" width="7" height="8" rx="3"/><rect x="160" y="50" width="7" height="8" rx="3"/><rect x="174" y="50" width="7" height="8" rx="3"/>
 <rect x="188" y="50" width="7" height="8" rx="3"/><rect x="202" y="50" width="7" height="8" rx="3"/><rect x="216" y="50" width="7" height="8" rx="3"/>
 <rect x="230" y="50" width="7" height="8" rx="3"/><rect x="244" y="50" width="7" height="8" rx="3"/><rect x="258" y="50" width="7" height="8" rx="3"/>
 <rect x="272" y="50" width="7" height="8" rx="3"/><rect x="286" y="50" width="7" height="8" rx="3"/><rect x="300" y="50" width="7" height="8" rx="3"/>
</g>
<path d="M150 66 L262 60 L222 100 L196 100 Z" fill="url(#sfw)"/>
<path d="M150 66 L262 60" stroke="#fff" stroke-width="1.5" opacity=".7"/>
<ellipse cx="206" cy="92" rx="30" ry="10.5" fill="url(#sfe)"/><ellipse cx="236" cy="92" rx="5" ry="9" fill="#5b6780"/>
<ellipse cx="205" cy="92" rx="22" ry="3" fill="#fff" opacity=".35"/>
<g id="sf-gear" stroke="#4a566c" stroke-width="3" stroke-linecap="round"><path d="M290 84 L292 102 M170 96 L172 106"/><circle cx="292" cy="106" r="4.5" fill="#2c3547"/><circle cx="172" cy="109" r="5" fill="#2c3547"/></g>
<circle cx="390" cy="61" r="1.6" fill="#ff5b4a"/>
</svg>
"""

# ----------------------------------------------------------------------------------------
# Browser script. Installs once, then only switches the scene on later runs.
# ----------------------------------------------------------------------------------------
JS = r"""
(function () {
  const SCENES = __SCENES__, PLANE = __PLANE__, KEY = __KEY__;
  if (window.__sf) { window.__sf.setScene(KEY, SCENES[KEY]); return; }
  const doc = document, body = doc.body;
  const mk = (id) => { const d = doc.createElement('div'); d.id = id; body.appendChild(d); return d; };
  const sky = mk('sf-sky'), clouds = mk('sf-clouds'), fx = mk('sf-fx'), city = mk('sf-city');
  const NS = 'http://www.w3.org/2000/svg';

  // clouds: soft noise-shaped puffs in two drifting rows
  function cloudRow(top, height, seed, speed, opacity) {
    const row = doc.createElement('div'); row.className = 'sf-cloudrow';
    row.style.cssText = `top:${top}vh;height:${height}vh;opacity:${opacity};animation:drift ${speed}s linear infinite`;
    let blobs = '';
    let s = seed; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 8; i++) {
      const cx = (i + r() * .6) * 6.2, cy = 50 + (r() - .5) * 30, rx = 3 + r() * 3.5, ry = 5 + r() * 6;
      for (const off of [0, 50]) blobs += `<ellipse cx="${cx + off}%" cy="${cy}%" rx="${rx}%" ry="${ry}%" fill="currentColor"/>`;
    }
    row.innerHTML = `<svg preserveAspectRatio="none" xmlns="${NS}"><defs><filter id="cf${seed}" x="-20%" y="-60%" width="140%" height="220%">
      <feTurbulence type="fractalNoise" baseFrequency=".006 .016" numOctaves="4" seed="${seed}" result="n"/>
      <feDisplacementMap in="SourceGraphic" in2="n" scale="90"/><feGaussianBlur stdDeviation="11"/></filter></defs>
      <g filter="url(#cf${seed})">${blobs}</g></svg>`;
    clouds.appendChild(row);
    return row;
  }
  cloudRow(8, 26, 7, 260, .85); cloudRow(30, 22, 19, 190, .6); cloudRow(52, 16, 31, 140, .45);

  // two slots per layer so scenes crossfade
  function slot(parent, cls) { const d = doc.createElement('div'); d.className = cls; parent.appendChild(d); return d; }
  const bgs = [slot(sky, 'sf-bg'), slot(sky, 'sf-bg')], cts = [slot(city, 'sf-cityl'), slot(city, 'sf-cityl')];
  let cur = -1, key = null;

  function setScene(k, sc) {
    if (!sc || k === key) return; key = k;
    const n = (cur + 1) % 2, bg = bgs[n], ct = cts[n];
    const [sx, sy, sc_] = [sc.sun[0], sc.sun[1], sc.sun[2]];
    let stars = '';
    for (let i = 0; i < Math.round(70 * sc.stars); i++)
      stars += `<i style="left:${Math.random() * 100}%;top:${Math.random() * 100}%;animation-delay:${(Math.random() * 4).toFixed(2)}s;opacity:${(Math.random() * .8 + .2).toFixed(2)}"></i>`;
    bg.style.background = `linear-gradient(180deg, ${sc.sky})`;
    bg.innerHTML = `<div class="sf-glow" style="left:${sx}%;top:${sy}%;background:radial-gradient(circle, rgba(${sc_},.75) 0%, rgba(${sc_},.28) 8%, rgba(${sc_},0) 38%)"></div>
      <div class="sf-glow" style="left:${sx}%;top:${sy}%;width:7vmax;height:7vmax;background:radial-gradient(circle, rgba(255,255,255,.95), rgba(${sc_},.9) 55%, rgba(${sc_},0) 72%)"></div>
      <div class="sf-stars">${stars}</div>`;
    ct.innerHTML = sc.city; ct.style.setProperty('--far', sc.far); ct.style.setProperty('--near', sc.near);
    clouds.style.setProperty('color', `rgba(${sc.cloud})`);
    clouds.querySelectorAll('.sf-cloudrow').forEach(r => r.style.color = `rgba(${sc.cloud})`);
    requestAnimationFrame(() => {
      bgs.forEach((b, i) => b.classList.toggle('on', i === n)); cts.forEach((c, i) => c.classList.toggle('on', i === n));
    });
    cur = n;
  }

  // planes: roll along the skyline, rotate, climb away on a curve, leave a fading trail
  const cv = doc.createElement('canvas'); cv.style.cssText = 'position:absolute;inset:0;width:100%;height:100%';
  fx.appendChild(cv); const ctx = cv.getContext('2d'); let planes = [], running = false, dpr = 1;
  function fit() { dpr = Math.min(window.devicePixelRatio || 1, 2); cv.width = innerWidth * dpr; cv.height = innerHeight * dpr; }
  fit(); addEventListener('resize', fit);
  const bez = (a, b, c, t) => (1 - t) * (1 - t) * a + 2 * (1 - t) * t * b + t * t * c;

  function launch() {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches || planes.length > 3) return;
    const W = innerWidth, H = innerHeight, dir = Math.random() < .62 ? 1 : -1;
    const el = doc.createElement('div'); el.className = 'sf-plane'; el.innerHTML = PLANE; fx.appendChild(el);
    const base = Math.min(W * .24, 330), y0 = H * (.74 + Math.random() * .05);
    const p = { el, dir, base, t0: performance.now(), dur: 5200 + Math.random() * 1200, trail: [],
      x0: dir > 0 ? -base * .6 : W + base * .6, y0,
      cx: W * (dir > 0 ? .38 : .62), cy: y0 - H * .02,
      x1: W * (dir > 0 ? 1.08 : -.08), y1: H * (.06 + Math.random() * .16) };
    planes.push(p); if (!running) { running = true; requestAnimationFrame(frame); }
  }

  function frame(now) {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, innerWidth, innerHeight);
    planes = planes.filter(p => {
      const k = (now - p.t0) / p.dur; if (k >= 1) { p.el.remove(); return false; }
      // ground roll for the first 22%, then climb along the curve
      const roll = .22, e = k < roll ? 0 : (k - roll) / (1 - roll), g = k < roll ? k / roll : 1;
      const ease = e * e * (3 - 2 * e) * .55 + e * .45;
      let x, y, ang;
      const sx = p.x0 + (p.cx - p.x0) * .5;
      if (k < roll) { x = p.x0 + (sx - p.x0) * g * g; y = p.y0; ang = 0; }
      else {
        x = bez(sx, p.cx, p.x1, ease); y = bez(p.y0, p.cy, p.y1, ease);
        const dx = 2 * (1 - ease) * (p.cx - sx) + 2 * ease * (p.x1 - p.cx), dy = 2 * (1 - ease) * (p.cy - p.y0) + 2 * ease * (p.y1 - p.cy);
        ang = Math.min(Math.atan2(-dy, Math.abs(dx)), .5) * Math.min(1, e * 5);
      }
      const scale = (1 - .72 * Math.pow(e, .8)) * p.base / 400, fade = e > .8 ? 1 - (e - .8) / .2 : 1;
      p.el.style.opacity = fade;
      p.el.style.transformOrigin = '200px 60px';
      p.el.style.transform = `translate(${x - 200}px, ${y - 60}px) rotate(${-ang * p.dir}rad) scale(${scale * p.dir}, ${scale})`;
      const g1 = p.el.querySelector('#sf-gear'); if (g1) g1.style.opacity = e > .06 ? 0 : 1;
      if (k >= roll) p.trail.push({ x: x - p.dir * 170 * scale * Math.cos(ang), y: y + 170 * scale * Math.sin(ang) + 8 * scale, w: 6 * scale + 2, t: now });
      for (let i = 1; i < p.trail.length; i++) {
        const a = p.trail[i - 1], b = p.trail[i], age = (now - b.t) / 2400; if (age > 1) continue;
        ctx.strokeStyle = `rgba(255,255,255,${(1 - age) * .5 * fade})`; ctx.lineWidth = b.w * (1 + age * 2.2); ctx.lineCap = 'round';
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      }
      p.trail = p.trail.filter(q => now - q.t < 2400);
      return true;
    });
    if (planes.length) requestAnimationFrame(frame); else { running = false; ctx.clearRect(0, 0, innerWidth, innerHeight); }
  }

  addEventListener('pointerdown', launch, { passive: true });
  window.__sf = { setScene, launch };
  setScene(KEY, SCENES[KEY]);
})();
"""


def apply_theme() -> None:
    """Add the page styling."""
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


def set_scene(key: str) -> None:
    """Show the sky and skyline for `key` and make clicks launch planes."""
    key = key if key in SCENES else "cairo"
    payload = {key: SCENES[key]}  # only the scene being shown is sent
    script = (
        JS.replace("__SCENES__", json.dumps(payload))
        .replace("__PLANE__", json.dumps(PLANE_SVG))
        .replace("__KEY__", json.dumps(key))
    )
    # Streamlit's HTML cleaner drops any <script> whose text looks like it contains a tag, so every
    # "<" that starts a tag inside a JavaScript string is written as the escape \x3c instead.
    script = re.sub(r"<(?=[A-Za-z/!])", lambda _: "\\x3c", script)
    st.html(f"<script>{script}</script>", unsafe_allow_javascript=True)
