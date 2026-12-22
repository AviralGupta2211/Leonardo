"""Four seconds at 24 fps, using zero-based frame and 48 kHz audio sample indices.

The plate and CGI share a contact pose at the same frame number. Only the CGI
clock ramps. Each call returns fresh editable data, with no rounding to source
frames and no dependence on media, playback state or the selected camera.
"""

FPS = 24
SAMPLE_RATE = 48_000
FRAME_COUNT = 4 * FPS
INSERT_FRAMES = FPS
RAMP_RADIUS = FPS


def _cg_motion(frame: float, contact: int) -> tuple[float, float]:
    """Return source position and its instantaneous derivative in frames per frame."""
    distance = frame - contact
    if abs(distance) >= RAMP_RADIUS:
        return float(frame), 1.0

    # A cubic taper makes displacement, velocity change and acceleration vanish
    # at both joins. The odd displacement fixes contact, with a 0.5x minimum
    # speed there and gentle catch-up on either side, peaking below 1.33x.
    u2 = (distance / RAMP_RADIUS) ** 2
    taper = 1.0 - u2
    position = frame - 0.5 * distance * taper**3
    speed = 1.0 - 0.5 * taper**2 * (1.0 - 7.0 * u2)
    return position, speed


def make_timeline(contact: int = 48, cut_offset: int = 0, variant: str = "cut") -> dict:
    """Build a JSON-safe edit. Invalid controls raise ValueError, without clamping.

    Contact (32..56) and cut_offset (-3..3) are inclusive integer controls.
    The cut selects the insert on [cut, cut + 24). Continuous keeps the same
    cut marker for comparison but shows the composite throughout. Moving the
    cut never moves the audio cue, the human performance or the CGI motion.
    """
    if type(contact) is not int or not 32 <= contact <= 56:
        raise ValueError("contact must be an integer from 32 through 56")
    if type(cut_offset) is not int or not -3 <= cut_offset <= 3:
        raise ValueError("cut_offset must be an integer from -3 through 3")
    if type(variant) is not str or variant not in ("cut", "continuous"):
        raise ValueError("variant must be 'cut' or 'continuous'")

    cut = contact + cut_offset
    frames = []
    for frame in range(FRAME_COUNT):
        cg_frame, cg_speed = _cg_motion(frame, contact)
        if variant == "continuous":
            shot = "composite"
        else:
            shot = "insert" if cut <= frame < cut + INSERT_FRAMES else "plate"
        frames.append(
            {
                "frame": frame,
                "source_frame": float(frame),
                "cg_frame": cg_frame,
                "cg_speed": cg_speed,
                "shot": shot,
            }
        )

    return {
        "fps": FPS,
        "sample_rate": SAMPLE_RATE,
        "variant": variant,
        "contact": contact,
        "cue_sample": contact * (SAMPLE_RATE // FPS),
        "cut_offset": cut_offset,
        "cut": cut,
        "frames": frames,
    }
