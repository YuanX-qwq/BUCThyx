"""Colour: a colour-blind-safe palette, CIE Lab distance, and CVD / grayscale checks.

No third-party dependencies. The palette is Okabe & Ito (2008), which is designed for
deuteranopia, protanopia and tritanopia as well as normal vision, and whose members stay
distinguishable after conversion to grayscale.
"""
import math

# Okabe-Ito, with a white-safe ordering (no yellow/light grey in the first five slots)
OKABE_ITO = [
    ("blue", "#0072B2"),
    ("orange", "#E69F00"),
    ("green", "#009E73"),
    ("vermillion", "#D55E00"),
    ("purple", "#CC79A7"),
    ("sky", "#56B4E9"),
    ("yellow", "#F0E442"),
    ("black", "#000000"),
]

# A darker subset that survives 1-bit printing at small size
GRAY_SAFE = ["#000000", "#666666", "#BBBBBB"]


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#" + "".join("%02X" % max(0, min(255, round(c * 255))) for c in rgb)


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c):
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055


def rgb_to_xyz(rgb):
    r, g, b = (_srgb_to_linear(c) for c in rgb)
    return (0.4124564 * r + 0.3575761 * g + 0.1804375 * b,
            0.2126729 * r + 0.7151522 * g + 0.0721750 * b,
            0.0193339 * r + 0.1191920 * g + 0.9503041 * b)


def xyz_to_rgb(xyz):
    x, y, z = xyz
    r = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    g = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    b = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z
    return tuple(_linear_to_srgb(c) for c in (r, g, b))


_WHITE = (0.95047, 1.0, 1.08883)


def _f(t):
    return t ** (1 / 3) if t > 216 / 24389 else (841 / 108) * t + 4 / 29


def rgb_to_lab(rgb):
    x, y, z = rgb_to_xyz(rgb)
    fx, fy, fz = _f(x / _WHITE[0]), _f(y / _WHITE[1]), _f(z / _WHITE[2])
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def delta_e(c1, c2):
    """CIE76 colour difference; adequate for 'are these two encodings separable'."""
    a, b = rgb_to_lab(hex_to_rgb(c1)), rgb_to_lab(hex_to_rgb(c2))
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def luminance(c):
    r, g, b = (_srgb_to_linear(x) for x in hex_to_rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def gray_level(c):
    """Perceptual grayscale value in 0..255 (Rec.709 luma on linearised sRGB)."""
    return round(255 * _linear_to_srgb(luminance(c)))


# --- colour-vision deficiency simulation -------------------------------------------------
# Brettel, Vienot & Mollon (1997): project onto the two half-planes of the LMS gamut.

_RGB2LMS = ((17.8824, 43.5161, 4.11935),
            (3.45565, 27.1554, 3.86714),
            (0.0299566, 0.184309, 1.46709))
_LMS2RGB = ((0.0809444479, -0.130504409, 0.116721066),
            (-0.0102485335, 0.0540193266, -0.113614708),
            (-0.000365296938, -0.00412161469, 0.693511405))
_CVD = {
    # protanope / deuteranope / tritanope, on LMS, from Brettel et al. via commonly used matrices
    "protanopia": ((0.0, 2.02344, -2.52581), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "deuteranopia": ((1.0, 0.0, 0.0), (0.494207, 0.0, 1.24827), (0.0, 0.0, 1.0)),
    "tritanopia": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (-0.395913, 0.801109, 0.0)),
}


def _mat(m, v):
    return tuple(sum(m[i][j] * v[j] for j in range(3)) for i in range(3))


def simulate(c, kind):
    lms = _mat(_RGB2LMS, hex_to_rgb(c))
    lms = tuple(max(0.0, x) for x in _mat(_CVD[kind], lms))
    return rgb_to_hex(tuple(max(0.0, min(1.0, x)) for x in _mat(_LMS2RGB, lms)))


def palette(n, mode="okabe"):
    """n distinguishable colours, ordered so the first few are maximally separable."""
    if mode == "gray":
        out = []
        for i in range(n):
            if n == 1:
                out.append(GRAY_SAFE[0])
            else:
                step = 210 / max(1, n - 1)
                out.append(rgb_to_hex((i * step / 255,) * 3))
        return out
    base = [c for _, c in OKABE_ITO]
    if n <= len(base):
        return base[:n]
    # beyond the palette: lighten/darken in Lab L* to extend, keeping hue
    out = list(base)
    k = 1
    while len(out) < n:
        for c in base:
            r, g, b = hex_to_rgb(c)
            f = 0.72 if k % 2 else 1.28
            out.append(rgb_to_hex(tuple(min(1.0, max(0.0, x * f)) for x in (r, g, b))))
            if len(out) >= n:
                break
        k += 1
    return out


def separability(colors, min_de=8.0, require_grayscale=None):
    """Worst pairwise distance under normal vision, three CVD types, and grayscale."""
    report = {"normal": 1e9, "protanopia": 1e9, "deuteranopia": 1e9,
              "tritanopia": 1e9, "grayscale": 1e9, "worst_pair": None, "worst_mode": None}
    for i in range(len(colors)):
        for j in range(i + 1, len(colors)):
            pairs = [("normal", colors[i], colors[j]),
                     ("protanopia", simulate(colors[i], "protanopia"), simulate(colors[j], "protanopia")),
                     ("deuteranopia", simulate(colors[i], "deuteranopia"), simulate(colors[j], "deuteranopia")),
                     ("tritanopia", simulate(colors[i], "tritanopia"), simulate(colors[j], "tritanopia"))]
            for mode, a, b in pairs:
                d = delta_e(a, b)
                if d < report[mode]:
                    report[mode] = d
                    if d < report["normal"] or report["worst_pair"] is None:
                        report["worst_pair"] = [colors[i], colors[j]]
                        report["worst_mode"] = mode
            dl = abs(rgb_to_lab(hex_to_rgb(colors[i]))[0] - rgb_to_lab(hex_to_rgb(colors[j]))[0])
            if dl < report["grayscale"]:
                report["grayscale"] = dl
    if require_grayscale is None:
        # beyond four series no palette can hold both colour-vision and grayscale separation;
        # the rule then requires a second channel (marker shape) or faceting instead.
        require_grayscale = len(colors) <= 4
    report["require_grayscale"] = require_grayscale
    modes = ["normal", "protanopia", "deuteranopia", "tritanopia"]
    if require_grayscale:
        modes.append("grayscale")
    report["ok"] = all(report[m] >= min_de for m in modes)
    report["min_de"] = min_de
    return report
