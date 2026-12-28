"""A satin ribbon opens, catches a travelling gust and settles under a close lens.

World units are metres, Z up. The shot runs at 24 fps with shutter offsets
[-0.21, +0.21] frames around centres 1 through 24. Use a centred 36 x 20.25 mm
gate at 1920 x 1080 with square pixels and clipping planes at 0.001 and 40 m.
"""

import numpy as np

_STATIONS = 81
_ACROSS = 9
_START, _END = 0.79, 24.21


def faces() -> np.ndarray:
    """Return zero-based int32 triangles wound towards -Y on the untwisted ribbon."""
    grid = np.arange(_STATIONS * _ACROSS, dtype=np.int32).reshape(_STATIONS, _ACROSS)
    a = grid[:-1, :-1].ravel()
    b = a + _ACROSS
    return np.column_stack((a, b, b + 1, a, b + 1, a + 1)).reshape(-1, 3)


def _ribbon(times: np.ndarray) -> np.ndarray:
    t = times[:, None, None]
    u = np.linspace(0.0, 1.0, _STATIONS)[None, :, None]
    v = np.linspace(-1.0, 1.0, _ACROSS)[None, None, :]

    # Release the fold towards the tip. A gust crosses the 150 mm strip
    # in six frames, rolling the satin at the crest before a softer recoil.
    folded = 0.5 * (1.0 - np.tanh((t - 1.0 - 7.0 * u) / 2.8))
    lag = t - 8.0 - 6.0 * u
    crest = np.exp(-0.5 * (lag / 0.95) ** 2)
    wake = np.exp(-0.5 * ((lag - 2.1) / 1.3) ** 2)
    wave = 2.0 * np.pi * u
    y = 0.009 * np.cos(wave) + 0.016 * u * folded - 0.007 * crest
    z = 0.028 * (u - 0.5) + 0.009 * np.sin(wave - 0.5) - 0.030 * u * folded
    z += 0.012 * crest - 0.006 * wake
    roll = (0.48 * np.sin(wave) + 0.4 * folded) * (1.0 - crest) + 1.2 * crest - 0.3 * wake

    # Each section lies in its own X plane. |roll| <= 1.2 radians keeps
    # dZ/dv >= 0.012*cos(1.2) - 0.0024 > 0 even with the shallow camber.
    width = 0.012 * v
    camber = 0.0012 * (1.0 - v**2)
    sine, cosine = np.sin(roll), np.cos(roll)
    y = y + width * sine - camber * cosine
    z = z + width * cosine + camber * sine
    x = np.broadcast_to(0.150 * (u - 0.5), z.shape)
    return np.stack((x, y, z), axis=-1).reshape(times.size, -1, 3)


def _camera(times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    phase = np.pi * (times - _START) / (_END - _START)
    travel = 0.5 * (1.0 - np.cos(phase))
    yaw = 0.26 * (travel - 0.5)
    pitch = 0.12 + 0.05 * np.sin(phase)
    distance = 0.405 - 0.025 * travel
    lenses = 56.0 + 7.0 * travel

    # Columns are local right, up, back and origin. Follow the rising tip
    # with a small shift of the point of interest during the push-in.
    poses = np.zeros((times.size, 4, 4))
    poses[:, 3, 3] = 1.0
    right = poses[:, :3, 0]
    back = poses[:, :3, 2]
    right[:, 0], right[:, 1] = np.cos(yaw), np.sin(yaw)
    back[:, :2] = np.column_stack((right[:, 1], -right[:, 0])) * np.cos(pitch)[:, None]
    back[:, 2] = np.sin(pitch)
    poses[:, :3, 1] = np.cross(back, right)
    poses[:, :3, 3] = back * distance[:, None]
    poses[:, 0, 3] += 0.010 * (travel - 0.5)
    poses[:, 2, 3] += 0.010 * travel - 0.009
    return poses, lenses


def sample(times: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate increasing frame numbers, including arbitrary shutter and gap times.

    Return float64 world vertices (T, 729, 3), camera-to-world matrices
    (T, 4, 4) acting on column vectors (-Z view, +Y up), and focal mm (T,).
    """
    if type(times) is not np.ndarray or times.dtype != np.float64:
        raise TypeError("expected a plain float64 ndarray of frame numbers")
    if times.ndim != 1 or times.size < 2:
        raise ValueError("expected a vector of at least two frame numbers")
    if not np.isfinite(times).all() or not np.all(times[1:] > times[:-1]):
        raise ValueError("frame numbers must be finite and strictly increasing")
    if times[0] < _START or times[-1] > _END:
        raise ValueError(f"frame numbers must lie in [{_START}, {_END}]")
    poses, lenses = _camera(times)
    return _ribbon(times), poses, lenses
