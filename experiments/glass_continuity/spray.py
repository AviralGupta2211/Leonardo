"""The spray: fine mist carried by the air it drags along, and larger drops that fly on.

python -m experiments.glass_continuity.spray SHOT.json OUT_DIR
Writes one density grid and one set of streaks for each frame. NumPy and Blender's OpenVDB.
"""

import argparse
from pathlib import Path

import numpy as np

from experiments.glass_continuity import motion

CELL = 0.0125
LOW, SIZE = np.array([-0.05, -0.85, 0.35]), (196, 112, 96)


def swirl(rng, n=48):
    """A divergence-free flow that repeats at the edges, with most of its force in large eddies."""
    k = np.fft.fftfreq(n) * n
    kx, ky, kz = np.meshgrid(k, k, k, indexing="ij")
    kk = kx**2 + ky**2 + kz**2
    kk[0, 0, 0] = 1
    force = kk ** (-11 / 12) * np.exp(-kk / 14**2) * (kk > 1.5)
    f = [np.fft.fftn(rng.standard_normal((n, n, n))) * force for _ in range(3)]
    dot = (kx * f[0] + ky * f[1] + kz * f[2]) / kk
    v = np.stack([np.fft.ifftn(a - b * dot).real for a, b in zip(f, (kx, ky, kz))], -1)
    return (v / v.std()).astype(np.float32)


def sample(field, p):
    n = field.shape[0]
    p = p % n
    i = np.floor(p).astype(np.int32)
    f = (p - i).astype(np.float32)
    i %= n
    j = (i + 1) % n
    out = 0
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                w = ((f[:, 0] if a else 1 - f[:, 0]) * (f[:, 1] if b else 1 - f[:, 1])
                     * (f[:, 2] if c else 1 - f[:, 2]))
                at = field[(j if a else i)[:, 0], (j if b else i)[:, 1], (j if c else i)[:, 2]]
                out = out + w[:, None] * at
    return out


def nozzle(shot, frame):
    s = shot["spray"]
    yaw, rise = np.radians([s["yaw"], s["rise"]])
    way = np.array([np.cos(yaw) * np.cos(rise), np.sin(yaw) * np.cos(rise), np.sin(rise)])
    z = 1.012 - shot["press"]["depth"] * motion.press(shot, frame)
    return np.array([0.08 * np.cos(yaw), 0.08 * np.sin(yaw), z]), way


def cone(rng, way, count, spread):
    """Directions around the axis, denser in the middle."""
    side = np.cross(way, [0, 0, 1.0])
    side /= np.linalg.norm(side)
    up = np.cross(side, way)
    a, r = rng.uniform(0, 2 * np.pi, count), np.tan(np.radians(spread)) * rng.beta(1.5, 1.7, count)
    d = way + side * (r * np.cos(a))[:, None] + up * (r * np.sin(a))[:, None]
    return d / np.linalg.norm(d, axis=1)[:, None]


def born(shot, rng, count):
    """Birth frames: the valve opens at once and closes a little softer."""
    s = shot["spray"]
    u = rng.beta(1.0, 1.35, count)
    return s["first"] + u * (s["last"] - s["first"] + 1)


def simulate(shot, out, until=None):
    import bpy

    bpy.utils.expose_bundled_modules()
    import openvdb

    s = shot["spray"]
    rng = np.random.default_rng(s["seed"])
    out.mkdir(parents=True, exist_ok=True)
    big, small = swirl(rng), swirl(rng)
    n = s["grains"]
    birth = np.sort(born(shot, rng, n))
    p, v = np.zeros((n, 3), np.float32), np.zeros((n, 3), np.float32)
    aim = cone(rng, nozzle(shot, s["first"])[1], n, 15)
    pulse = 0.85 + 0.15 * np.sin(birth * 4.1) + 0.12 * np.sin(birth * 9.7 + 1)
    speed = 0.60 * pulse * (0.38 + 0.74 * rng.beta(1.6, 1.3, n))
    life = rng.gamma(3.0, 7.0, n) + 6
    steps, shutter = 8, shot["camera"]["shutter"]
    dt = 1 / steps
    pull = np.exp(-0.42 * dt)
    m = int(s.get("drops", 1500))
    db = born(shot, rng, m)
    dd = cone(rng, nozzle(shot, s["first"])[1], m, 19)
    dv = 0.60 * rng.uniform(0.55, 1.25, m)
    size = 0.0008 + 0.0010 * rng.beta(1.3, 6, m)
    for frame in range(s["first"], (until or shot["frames"]) + 1):
        grid = np.zeros(SIZE, np.float32)
        shots = 0
        for k in range(steps):
            t = frame - 0.5 + (k + 0.5) * dt
            fresh = (birth <= t) & (birth > t - dt)
            if fresh.any():
                start, _ = nozzle(shot, t)
                age = (t - birth[fresh])[:, None]
                p[fresh] = start + aim[fresh] * (speed[fresh][:, None] * age)
                v[fresh] = aim[fresh] * speed[fresh][:, None]
            # A grain that was born in this step has already gone its first bit of way.
            on = np.flatnonzero((birth <= t - dt) & (t - birth < 1.6 * life))
            age = (t - birth[on])[:, None]
            grow = np.minimum(age / 7, 1) * np.exp(-age / 45)
            air = 0.017 * grow * sample(big, p[on] * 25 + [0.10 * t, 0, 0.06 * t])
            air += 0.010 * grow * sample(small, p[on] * 58 + [0, 0.2 * t, 0.1 * t])
            air += np.array([-0.0010, 0.0, -0.0032])
            v[on] = air + (v[on] - air) * pull
            p[on] += v[on] * dt
            on = np.concatenate([on, np.flatnonzero(fresh)])
            if len(on) and abs(t - frame) <= shutter / 2:
                fade = np.exp(-((t - birth[on]) / life[on]) ** 2)
                shots += 1
                c = (p[on] - LOW) / CELL + rng.standard_normal((len(on), 3)) * 0.45
                i = np.floor(c).astype(int)
                f = c - i
                spots, loads = [], []
                for corner in np.ndindex(2, 2, 2):
                    j = i + corner
                    ok = ((j >= 0) & (j < SIZE)).all(1)
                    w = np.prod(np.where(corner, f, 1 - f), axis=1) * fade
                    spots.append(np.ravel_multi_index(j[ok].T, SIZE))
                    loads.append(w[ok])
                full = np.bincount(np.concatenate(spots), np.concatenate(loads), grid.size)
                grid += full.reshape(SIZE)
        grid *= 700000 / n / max(shots, 1) / 60
        if grid.max() > 1e-3:
            g = openvdb.FloatGrid()
            g.copyFromArray(grid, tolerance=2e-4)
            g.name, g.saveFloatAsHalf = "density", True
            g.transform = openvdb.createLinearTransform(CELL)
            g.transform.postTranslate(LOW.tolist())
            openvdb.write(str(out / f"mist-{frame:03d}.vdb"), grids=[g])
        else:
            continue
        np.savez(out / f"drops-{frame:03d}.npz", **streaks(shot, frame, db, dd, dv, size, shutter))
        print(frame, round(float(grid.max()), 3), flush=True)


def streaks(shot, frame, birth, way, speed, size, shutter):
    """Drops keep their speed longer than mist, and fall. Each is drawn along its own path."""
    def where(t):
        age = np.maximum(t - birth, 0)[:, None]
        start = np.stack([nozzle(shot, b)[0] for b in np.linspace(birth.min(), birth.max(), 9)])
        at = np.stack([np.interp(birth, np.linspace(birth.min(), birth.max(), 9), start[:, i])
                       for i in range(3)], 1)
        far = (1 - np.exp(-0.17 * age)) / 0.17
        fall = 0.0021 * (age - far) / 0.17
        return at + way * speed[:, None] * far - np.array([0, 0, 1.0]) * fall

    a, b = where(frame - shutter / 2), where(frame + shutter / 2)
    ok = (birth < frame) & (b[:, 2] > 0.004) & (b[:, 0] < 3)
    a, b, r = a[ok], b[ok], size[ok]
    along = b - a
    length = np.linalg.norm(along, axis=1)
    along /= np.maximum(length, 1e-6)[:, None]
    # A streak is a drop spread over its path, so a fast one looks thinner.
    r = r * np.clip((2 * r / np.maximum(length, 2 * r)) ** 0.35, 0.3, 1)
    u = np.cross(along, [0.3, 0.2, 1.0])
    u /= np.linalg.norm(u, axis=1)[:, None]
    w = np.cross(along, u)
    verts, faces = [], []
    for angle in np.arange(4) * np.pi / 2:
        out = (u * np.cos(angle) + w * np.sin(angle)) * r[:, None]
        verts += [a + out, b + out]
    tips = [a - along * r[:, None], b + along * r[:, None]]
    v = np.stack(verts + tips, 1).reshape(-1, 3)
    base = np.arange(len(a))[:, None] * 10
    for i in range(4):
        j = (i + 1) % 4
        x, y, p, q = 2 * i, 2 * j, 2 * i + 1, 2 * j + 1
        faces += [(x, y, q), (x, q, p), (8, y, x), (9, p, q)]
    f = (base[:, None] + np.array(faces)[None]).reshape(-1, 3)
    return {"verts": v.astype(np.float32), "faces": f.astype(np.int32)}


if __name__ == "__main__":
    from experiments.glass_continuity.scene import changes, load

    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("shot", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--set", action="append")
    a.add_argument("--until", type=int)
    a = a.parse_args()
    simulate(load(a.shot, changes(a.set)), a.out, a.until)
