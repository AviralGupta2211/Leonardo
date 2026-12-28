"""Source domains used by the editable mesh and packed maps."""

import hashlib
import io
import json
import warnings

import pytest
from PIL import Image

np = pytest.importorskip("numpy")
from experiments.after_rain import membrane, scales


def test_signed_noise_coordinates_are_portable():
    x = np.array([-501, -3, -1, 0, 13, 2**32 - 1], dtype="i8")
    y = x[::-1].copy()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        values = scales._hash(x, y)
        wrapped = scales._hash(x + 2**32, y - 2**32)
    np.testing.assert_array_equal(values, wrapped)
    assert np.isfinite(values).all() and abs(values).max() <= 1


@pytest.mark.parametrize("fore", [True, False])
@pytest.mark.parametrize("side", [-1, 1])
def test_closed_rim_mesh_double_coordinates(fore, side):
    with np.errstate(invalid="raise"):
        points, cells, uv = membrane.positions(fore, side, (104, 192))
    assert uv.dtype == np.float64 and np.all(uv.max(axis=0) == 1) and np.all(uv.min(axis=0) == 0)
    assert points.shape == (105 * 193, 3) and cells.shape == (104 * 192, 4)
    assert np.isfinite(points).all()
    assert cells.min() == 0 and cells.max() == len(points) - 1


def test_atlas_and_no_overwrite(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("error", category=RuntimeWarning)
        first = scales.atlas(tmp_path / "a", 256)
        again = scales.atlas(tmp_path / "b", 256)
    assert first == again == json.loads((tmp_path / "a" / "maps.json").read_bytes())
    assert len(first["files"]) == 6
    for name, expected in first["files"].items():
        data = (tmp_path / "a" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == expected
        im = Image.open(io.BytesIO(data))
        assert im.mode == "RGB" and im.size == (256, 256) and np.asarray(im).std() > 12
    with pytest.raises(FileExistsError):
        scales.atlas(tmp_path / "a", 256)
    with pytest.raises(ValueError):
        scales.atlas(tmp_path / "c", 500)


def test_bottom_first_samples():
    a = np.arange(36, dtype=np.uint8).reshape(4, 3, 3)
    np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(scales.pack(a)))), a[::-1])
    with pytest.raises(ValueError):
        scales.pack(a.astype("f"))
