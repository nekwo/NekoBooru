"""What the installed AI packages can do, told without importing them.

Importing torch takes 10-20 s after a start and holds up every other request
meanwhile, so a status page reads this until something needs torch anyway.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import sys
from importlib.util import find_spec
from pathlib import Path

logger = logging.getLogger(__package__)

_NVML_LIBRARY = "nvml.dll" if os.name == "nt" else "libnvidia-ml.so.1"
# The providers each build of onnxruntime is made with, in its own order.
_ONNX_PROVIDERS = {
    "onnxruntime": ["AzureExecutionProvider", "CPUExecutionProvider"],
    "onnxruntime-gpu": ["TensorrtExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"],
}

_gpus: tuple[int, list[dict]] | None = None


def is_imported(package: str) -> bool:
    """Whether a package is ready to use; one that another thread is importing now is not."""
    module = sys.modules.get(package)
    return module is not None and not getattr(getattr(module, "__spec__", None), "_initializing", False)


def installed_torch() -> dict | None:
    """The answer of ``torch_runtime_info()``, or None if only torch itself can tell."""
    values = _package_values("torch", "version.py")
    if "__version__" not in values or values.get("hip"):
        return None  # A build for AMD cards: NVML does not know those.
    cuda = values.get("cuda")
    driver_cuda, gpus = _nvidia_gpus() if cuda else (0, [])
    # Any driver of the same major version runs a CUDA build.
    usable = bool(cuda and gpus and driver_cuda >= int(cuda.split(".")[0]))
    return {
        "available": True,
        "version": values["__version__"],
        "cudaAvailable": usable,
        "cudaVersion": str(cuda),
        "deviceCount": len(gpus) if usable else 0,
        "devices": [dict(gpu) for gpu in gpus] if usable else [],
    }


def installed_onnx_providers() -> list[str] | None:
    """What ``get_available_providers()`` would say, or None if only onnxruntime itself can tell."""
    if sys.platform == "darwin":
        return None
    package = _package_values("onnxruntime", "capi/build_and_package_info.py").get("package_name")
    providers = _ONNX_PROVIDERS.get(package or "")
    return list(providers) if providers else None


def _package_values(package: str, file: str) -> dict[str, str]:
    """The ``name = 'text'`` lines of a file its build wrote into a package."""
    spec = find_spec(package)
    if not spec or not spec.origin:
        return {}
    try:
        text = (Path(spec.origin).parent / file).read_text(encoding="utf-8")
    except OSError:
        return {}
    return dict(re.findall(r"^(\w+)(?:\s*:[^=\n]+)?\s*=\s*['\"]([^'\"\n]*)['\"]", text, re.MULTILINE))


class _NvmlMemory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


def _nvidia_gpus() -> tuple[int, list[dict]]:
    """The driver's CUDA major version and the cards torch would see, from the driver's own library."""
    global _gpus
    if _gpus is None:
        try:
            _gpus = _ask_nvml()
        except (OSError, AttributeError) as exc:  # no driver, or a very old one
            logger.debug("No NVIDIA driver to ask: %s", exc)
            return 0, []
    driver_cuda, gpus = _gpus
    chosen = os.environ.get("CUDA_VISIBLE_DEVICES")
    if chosen is None:
        return driver_cuda, gpus
    visible = []
    for name in chosen.split(","):
        # CUDA itself ignores everything after the first card it does not know.
        if not name.strip().isdigit() or int(name) >= len(gpus):
            break
        visible.append({**gpus[int(name)], "index": len(visible)})
    return driver_cuda, visible


def _ask_nvml() -> tuple[int, list[dict]]:
    nvml = ctypes.CDLL(_NVML_LIBRARY)
    if nvml.nvmlInit_v2():
        raise OSError("NVML did not start")
    try:
        version, count = ctypes.c_int(), ctypes.c_uint()
        if nvml.nvmlSystemGetCudaDriverVersion(ctypes.byref(version)) or nvml.nvmlDeviceGetCount_v2(ctypes.byref(count)):
            raise OSError("NVML did not answer")
        gpus = []
        for index in range(count.value):
            device, name, memory = ctypes.c_void_p(), ctypes.create_string_buffer(96), _NvmlMemory()
            if (
                nvml.nvmlDeviceGetHandleByIndex_v2(index, ctypes.byref(device))
                or nvml.nvmlDeviceGetName(device, name, len(name))
                or nvml.nvmlDeviceGetMemoryInfo(device, ctypes.byref(memory))
            ):
                raise OSError(f"NVML did not describe card {index}")
            gpus.append({
                "index": index,
                "name": name.value.decode("utf-8", "replace"),
                "totalMemoryGb": round(memory.total / 1024**3, 2),
                "allocatedGb": 0.0,
                "reservedGb": 0.0,
            })
        return version.value // 1000, gpus
    finally:
        nvml.nvmlShutdown()
