"""Exercise the OIDN bridge without loading any native denoiser or device."""

import copy
import ctypes as ct
from array import array
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from experiments import lathe_oidn
from experiments.lathe_oidn import Denoiser

LIBRARY = Path("fake-oidn")
COLOR = array("f", [0, 0.5, 24, 0.25, 1, 2]).tobytes()
ALBEDO = array("f", [1, 0.5, 0.1, 1, 1, 1]).tobytes()
NORMAL = array("f", [0, -1, 0, 0, 0, 1]).tobytes()


@pytest.fixture
def lib(monkeypatch):
    fake = Mock()
    monkeypatch.setattr(lathe_oidn.ct, "CDLL", Mock(return_value=fake))
    fake.oidnNewDevice.return_value = 10
    fake.oidnGetDeviceError.return_value = 0
    fake.oidnNewBuffer.side_effect = [20, 21, 22, 23]
    fake.oidnNewFilter.return_value = 30
    return fake


def test_no_second_owner(lib):
    with Denoiser(LIBRARY, 2, 1) as device:
        for clone in (copy.copy, copy.deepcopy):
            with pytest.raises(TypeError, match="single owner"):
                clone(device)
    lib.oidnReleaseDevice.assert_called_once_with(10)
    with pytest.raises(RuntimeError, match="closed"):
        device.filter(COLOR)
    lib.oidnWriteBuffer.assert_not_called()


def test_hdr_filter_reuses_device_and_buffers(lib):
    # Return different binary data on each read, including embedded zeros.
    outputs = iter([ALBEDO, COLOR])

    def read(buffer, offset, size, destination):
        assert (buffer, offset, size) == (21, 0, 24)
        ct.memmove(destination, next(outputs), size)

    lib.oidnReadBuffer.side_effect = read
    with Denoiser(LIBRARY, 2, 1) as denoiser:
        first = denoiser.filter(COLOR)
        second = denoiser.filter(ALBEDO)
        assert (first, second) == (ALBEDO, COLOR)
        lib.oidnReleaseDevice.assert_not_called()
    denoiser.close()
    lib.oidnNewDevice.assert_called_once_with(5)
    lib.oidnCommitDevice.assert_called_once_with(10)
    assert lib.oidnNewBuffer.call_args_list == [call(10, 24)] * 2
    lib.oidnNewFilter.assert_called_once_with(10, b"RT")
    assert lib.oidnSetFilterImage.call_args_list == [
        call(30, b"color", 20, 3, 2, 1, 0, 0, 0),
        call(30, b"output", 21, 3, 2, 1, 0, 0, 0),
    ]
    lib.oidnSetFilterBool.assert_called_once_with(30, b"hdr", True)
    lib.oidnCommitFilter.assert_called_once_with(30)
    assert lib.oidnWriteBuffer.call_args_list == [call(20, 0, 24, x) for x in (COLOR, ALBEDO)]
    assert lib.oidnExecuteFilter.call_args_list == [call(30)] * 2
    assert lib.oidnReadBuffer.call_count == 2
    assert lib.method_calls[-4:] == [
        call.oidnReleaseFilter(30),
        call.oidnReleaseBuffer(21),
        call.oidnReleaseBuffer(20),
        call.oidnReleaseDevice(10),
    ]
    lib.oidnReleaseDevice.assert_called_once()
    with pytest.raises(RuntimeError, match="closed"):
        denoiser.filter(COLOR)


def test_ctypes_abi(lib):
    with Denoiser(LIBRARY, 2, 1):
        ptr, size = ct.c_void_p, ct.c_size_t
        for create in (lib.oidnNewDevice, lib.oidnNewBuffer, lib.oidnNewFilter):
            assert create.restype is ptr
        assert lib.oidnGetDeviceError.argtypes == [ptr, ct.POINTER(ct.c_char_p)]
        assert lib.oidnSetFilterImage.argtypes == [ptr, ct.c_char_p, ptr, ct.c_int] + [size] * 5
        assert lib.oidnSetFilterBool.argtypes == [ptr, ct.c_char_p, ct.c_bool]
        for transfer in (lib.oidnReadBuffer, lib.oidnWriteBuffer):
            assert transfer.argtypes == [ptr, size, size, ptr]
            assert transfer.restype is None


def test_explicit_cpu_and_guides(lib):
    with Denoiser(LIBRARY, 2, 1, metal=False, guides=True) as denoiser:
        denoiser.filter(COLOR, ALBEDO, NORMAL)
        denoiser.filter(ALBEDO, COLOR, NORMAL)
    lib.oidnNewDevice.assert_called_once_with(1)
    assert lib.oidnSetFilterImage.call_args_list == [
        call(30, name, handle, 3, 2, 1, 0, 0, 0)
        for handle, name in enumerate((b"color", b"albedo", b"normal", b"output"), 20)
    ]
    assert lib.oidnWriteBuffer.call_args_list == [
        call(handle, 0, 24, data)
        for frame in ((COLOR, ALBEDO, NORMAL), (ALBEDO, COLOR, NORMAL))
        for handle, data in enumerate(frame, 20)
    ]
    assert lib.oidnReleaseBuffer.call_count == 4


@pytest.mark.parametrize("width,height", [(0, 1), (1, -1), (1.5, 1), (True, 1), (2**63, 1)])
def test_invalid_dimensions_before_loading(lib, width, height):
    with pytest.raises(ValueError):
        Denoiser(LIBRARY, width, height)
    lathe_oidn.ct.CDLL.assert_not_called()


@pytest.mark.parametrize(
    "guided,frame",
    [
        (False, (COLOR[:-1],)),
        (False, (COLOR, ALBEDO)),
        (False, (COLOR, None, NORMAL)),
        (True, (COLOR, ALBEDO)),
        (True, (COLOR, None, NORMAL)),
        (True, (COLOR, ALBEDO + b"x", NORMAL)),
        (True, (COLOR, ALBEDO, NORMAL[:-4])),
    ],
)
def test_invalid_frame_before_upload(lib, guided, frame):
    with Denoiser(LIBRARY, 2, 1, guides=guided) as denoiser:
        with pytest.raises(ValueError):
            denoiser.filter(*frame)
        with pytest.raises(TypeError):
            denoiser.filter(bytearray(COLOR), *([ALBEDO, NORMAL] if guided else []))
    lib.oidnWriteBuffer.assert_not_called()
    lib.oidnExecuteFilter.assert_not_called()


def test_missing_library_or_symbol(lib):
    lathe_oidn.ct.CDLL.side_effect = OSError("missing library")
    with pytest.raises(RuntimeError, match="missing library"):
        Denoiser(LIBRARY, 2, 1)
    lathe_oidn.ct.CDLL.side_effect = None
    del lib.oidnReadBuffer
    with pytest.raises(RuntimeError, match="oidnReadBuffer"):
        Denoiser(LIBRARY, 2, 1)
    lib.oidnNewDevice.assert_not_called()


def test_no_fallback_on_device_failure(lib):
    def global_error(device, message):
        assert device is None
        ct.cast(message, ct.POINTER(ct.c_char_p))[0] = b"unsupported hardware"
        return 5

    lib.oidnNewDevice.return_value = None
    lib.oidnGetDeviceError.side_effect = global_error
    with pytest.raises(RuntimeError, match="Metal.*5.*unsupported hardware"):
        Denoiser(LIBRARY, 2, 1)
    lib.oidnNewDevice.assert_called_once_with(5)
    lib.oidnCommitDevice.assert_not_called()
    lib.oidnReleaseDevice.assert_not_called()


def test_partial_allocation_cleanup(lib):
    lib.oidnNewBuffer.side_effect = [20, None]
    with pytest.raises(RuntimeError, match="output.*null"):
        Denoiser(LIBRARY, 2, 1)
    lib.oidnReleaseBuffer.assert_called_once_with(20)
    lib.oidnReleaseDevice.assert_called_once_with(10)
    lib.oidnNewFilter.assert_not_called()


@pytest.mark.parametrize(
    "operation,skipped",
    [
        ("oidnCommitFilter", "oidnWriteBuffer"),
        ("oidnWriteBuffer", "oidnExecuteFilter"),
        ("oidnExecuteFilter", "oidnReadBuffer"),
        ("oidnReadBuffer", None),
    ],
)
def test_native_error_stops_pipeline_and_releases_everything(lib, operation, skipped):
    def fail(*args):
        lib.oidnGetDeviceError.return_value = 3

    getattr(lib, operation).side_effect = fail
    with (
        pytest.raises(RuntimeError, match=r"OIDN .* failed \(3\)"),
        Denoiser(LIBRARY, 2, 1) as denoiser,
    ):
        denoiser.filter(COLOR)
    assert lib.oidnGetDeviceError.call_args.args[0] == 10
    if skipped:
        getattr(lib, skipped).assert_not_called()
    lib.oidnReleaseFilter.assert_called_once_with(30)
    assert lib.oidnReleaseBuffer.call_count == 2
    lib.oidnReleaseDevice.assert_called_once_with(10)
