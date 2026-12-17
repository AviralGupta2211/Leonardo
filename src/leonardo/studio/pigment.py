"""Small editable reflectance palette, stored in scene-linear RGB."""

PALETTE = {
    "red": (0.54, 0.030, 0.019),
    "blue": (0.028, 0.12, 0.38),
    "green": (0.021, 0.20, 0.087),
    "amber": (0.63, 0.23, 0.038),
    "white": (0.84, 0.83, 0.78),
    "black": (0.011, 0.009, 0.008),
    "ivory": (0.82, 0.71, 0.51),
    "rust": (0.42, 0.065, 0.026),
    "cobalt": (0.018, 0.064, 0.49),
    "charcoal": (0.032, 0.033, 0.039),
    "peach": (0.97, 0.40, 0.206),
    "lavender": (0.49, 0.32, 0.91),
    "teal": (0.018, 0.24, 0.21),
    "gold": (0.91, 0.56, 0.16),
    "silver": (0.66, 0.68, 0.71),
    "cream": (0.80, 0.68, 0.42),
    "pink": (0.85, 0.22, 0.32),
    "purple": (0.25, 0.05, 0.44),
    "orange": (0.76, 0.15, 0.018),
    "yellow": (0.90, 0.61, 0.035),
    "brown": (0.19, 0.065, 0.027),
    "navy": (0.012, 0.027, 0.093),
    "gray": (0.21, 0.22, 0.23),
}


def rgb(name):
    if name not in PALETTE:
        raise ValueError(f"Unknown pigment {name!r}")
    return PALETTE[name]
