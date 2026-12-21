"""Optional synchronous Open Image Denoise 2.x bridge for linear HDR frames."""

import ctypes as ct
import sys
from contextlib import ExitStack
from pathlib import Path
from threading import Lock
from typing import Self

# OpenImageDenoise/oidn.h
_CPU = 1
_METAL = 5
_FLOAT3 = 3


def _load(library: Path) -> ct.CDLL:
    ptr, size, string = ct.c_void_p, ct.c_size_t, ct.c_char_p
    signatures = {
        "oidnNewDevice": (ptr, ct.c_int),
        "oidnGetDeviceError": (ct.c_int, ptr, ct.POINTER(string)),
        "oidnCommitDevice": (None, ptr),
        "oidnReleaseDevice": (None, ptr),
        "oidnNewBuffer": (ptr, ptr, size),
        "oidnWriteBuffer": (None, ptr, size, size, ptr),
        "oidnReadBuffer": (None, ptr, size, size, ptr),
        "oidnReleaseBuffer": (None, ptr),
        "oidnNewFilter": (ptr, ptr, string),
        "oidnSetFilterImage": (None, ptr, string, ptr, ct.c_int, size, size, size, size, size),
        "oidnSetFilterBool": (None, ptr, string, ct.c_bool),
        "oidnCommitFilter": (None, ptr),
        "oidnExecuteFilter": (None, ptr),
        "oidnReleaseFilter": (None, ptr),
    }
    try:
        lib = ct.CDLL(str(library.expanduser().absolute()))
        for name, (result, *args) in signatures.items():
            func = getattr(lib, name)
            func.restype = result
            func.argtypes = args
    except (OSError, AttributeError) as exc:
        raise RuntimeError(f"Cannot load OIDN 2.x from {library}: {exc}") from exc
    return lib


class Denoiser:
    """Reuse one RT filter across frames. Use as a context manager or call close().

    Metal is required by default. Set metal=False to explicitly select the CPU.
    With guides=True, supply both linear albedo and signed XYZ normals every frame.
    """

    def __init__(
        self, library: Path, width: int, height: int, *, metal: bool = True, guides: bool = False
    ) -> None:
        if any(type(n) is not int or n <= 0 for n in (width, height)):
            raise ValueError("width and height must be positive integers")
        self._size = width * height * 12
        if self._size > sys.maxsize:
            raise ValueError("frame is too large")
        self._guides = guides
        self._lock = Lock()
        self._lib = lib = _load(library)
        self._buffers = {}
        names = ("color", "albedo", "normal", "output") if guides else ("color", "output")
        with ExitStack() as stack:

            def own(handle, release, operation):
                if handle:
                    stack.callback(release, handle)
                self._check(operation)
                if not handle:
                    raise RuntimeError(f"OIDN {operation} returned a null handle")

            self._device = lib.oidnNewDevice(_METAL if metal else _CPU)
            # A null device selects OIDN's per-thread global error slot.
            backend = "Metal" if metal else "CPU"
            own(self._device, lib.oidnReleaseDevice, f"create {backend} device")
            lib.oidnCommitDevice(self._device)
            self._check("commit device")

            for name in names:
                buffer = lib.oidnNewBuffer(self._device, self._size)
                own(buffer, lib.oidnReleaseBuffer, f"allocate {name}")
                self._buffers[name] = buffer

            self._filter = lib.oidnNewFilter(self._device, b"RT")
            own(self._filter, lib.oidnReleaseFilter, "create RT filter")
            for name, buffer in self._buffers.items():
                lib.oidnSetFilterImage(
                    self._filter, name.encode(), buffer, _FLOAT3, width, height, 0, 0, 0
                )
                self._check(f"bind {name}")
            lib.oidnSetFilterBool(self._filter, b"hdr", True)
            self._check("set HDR")
            lib.oidnCommitFilter(self._filter)
            self._check("commit filter")
            self._output = ct.create_string_buffer(self._size)
            self._resources = stack.pop_all()

    def __copy__(self):
        raise TypeError("OIDN handles have a single owner")

    def __deepcopy__(self, memo):
        raise TypeError("OIDN handles have a single owner")

    def _check(self, operation: str) -> None:
        message = ct.c_char_p()
        code = self._lib.oidnGetDeviceError(self._device, ct.byref(message))
        if code:
            detail = (message.value or b"unknown error").decode("utf-8", errors="replace")
            raise RuntimeError(f"OIDN {operation} failed ({code}): {detail}")

    def _require_open(self) -> None:
        if self._resources is None:
            raise RuntimeError("Denoiser is closed")

    def filter(
        self, color: bytes, albedo: bytes | None = None, normal: bytes | None = None
    ) -> bytes:
        """Filter one frame. All images are tightly packed native-endian RGB float32."""
        # CDLL releases the GIL. Keep transfers, execution and teardown mutually exclusive.
        with self._lock:
            self._require_open()
            inputs = {"color": color}
            if self._guides:
                if albedo is None or normal is None:
                    raise ValueError("guides=True requires both albedo and normal")
                inputs.update(albedo=albedo, normal=normal)
            elif albedo is not None or normal is not None:
                raise ValueError("albedo and normal require guides=True")
            for name, data in inputs.items():
                if type(data) is not bytes:
                    raise TypeError(f"{name} must be bytes")
                if len(data) != self._size:
                    raise ValueError(f"{name} must contain exactly {self._size} bytes")

            lib = self._lib
            for name, data in inputs.items():
                lib.oidnWriteBuffer(self._buffers[name], 0, self._size, data)
                self._check(f"write {name}")
            lib.oidnExecuteFilter(self._filter)
            self._check("execute filter")
            lib.oidnReadBuffer(self._buffers["output"], 0, self._size, self._output)
            self._check("read output")
            return self._output.raw

    def close(self) -> None:
        """Release the filter, buffers and device once, in dependency order."""
        with self._lock:
            if self._resources is not None:
                resources, self._resources = self._resources, None
                self._output = None
                resources.close()

    def __enter__(self) -> Self:
        self._require_open()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
