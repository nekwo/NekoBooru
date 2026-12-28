"""Haruka Lite: Haruka Tagger with its weights kept at 8 bits, from foidfinder's compressed copy.

The download is foidfinder's own format, which onnxruntime cannot read. The first load rewrites
it, next to the download, for onnxruntime's 8-bit matrix operator (MatMulNBits). The two .onnx
files beside this one hold the operations, in full and in half precision, and find each
weight in the rewritten file by its offset. scripts/build-haruka-lite-graph.py makes them from
write_weights(): run it again after a change to what is written here, or in which order.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
import zlib
from pathlib import Path
from typing import BinaryIO

from ..core import AutoTagOptions, AutoTagResult
from ..local_models import model_cache_status, repo_cache_path
from ..options import load_options
from ..registry import HARUKA_LITE_CONFIG_FILE, HARUKA_LITE_MODEL_ID, HARUKA_LITE_WEIGHTS_FILE
from .haruka_tagger import HarukaTagger
from .onnx_inputs import _cached_file

FULL_GRAPH_FILE = Path(__file__).with_name("haruka_lite.onnx")
# For a GPU: nearly twice as fast there, in less memory, and slower on a CPU.
HALF_GRAPH_FILE = Path(__file__).with_name("haruka_lite_half.onnx")
CONVERTED_WEIGHTS_FILE = "haruka_lite.weights"
SOURCE_FORMAT = "foidfinder-haruka-rowstep1"

# Weights that share one scale, the block size onnxruntime has fast 8-bit code for.
BLOCK_SIZE = 32
# On a GPU onnxruntime may expand a matrix while it multiplies. The classifier is more than
# half of the model, so it is cut in slices and only one is ever expanded.
CLASSIFIER = "head.weight"
CLASSIFIER_SLICES = 8

_ALIGNMENT = 4096
_WEIGHTS_AT_ONCE = 4_000_000


def _read_haruka_lite_vocabulary(path: Path) -> tuple[list[str], list[str]]:
    """Tag names and categories in output order."""
    config = json.loads(path.read_text(encoding="utf-8"))
    return [str(tag) for tag in config["tags"]], [str(category).lower() for category in config["categories"]]


class _GzipPlane:
    """One gzip stream inside a file, unpacked a piece at a time."""

    def __init__(self, fh: BinaryIO, start: int, end: int) -> None:
        self._fh, self._at, self._end = fh, start, end
        self._unzip = zlib.decompressobj(16 + zlib.MAX_WBITS)

    def read(self, size: int) -> bytes:
        out = bytearray()
        while len(out) < size:
            packed = self._unzip.unconsumed_tail
            if not packed:
                self._fh.seek(self._at)
                packed = self._fh.read(min(1 << 20, self._end - self._at))
                self._at += len(packed)
            piece = self._unzip.decompress(packed, size - len(out))
            if not piece and not packed:
                raise ValueError("Haruka Lite's weights end too early")
            out += piece
        return bytes(out)


def write_weights(source: Path, config: Path, target: Path) -> dict[str, tuple[int, int]]:
    """Rewrite the download for MatMulNBits; where each weight went, as offset and length in bytes."""
    import numpy as np  # type: ignore

    quantization = json.loads(config.read_text(encoding="utf-8"))["quantization"]
    if quantization["format"] != SOURCE_FORMAT:
        raise ValueError(f"Haruka Lite's weights are in an unknown format: {quantization['format']}")
    places: dict[str, tuple[int, int]] = {}
    end = 0

    def place(name: str, length: int) -> int:
        nonlocal end
        start = -(-end // _ALIGNMENT) * _ALIGNMENT
        places[name] = (start, length)
        end = start + length
        return start

    with open(source, "rb") as fh, open(target, "wb") as out:
        header_length = struct.unpack("<Q", fh.read(8))[0]
        header = json.loads(fh.read(header_length))

        def span(name: str) -> tuple[int, int]:
            start, stop = header[name]["data_offsets"]
            return 8 + header_length + start, 8 + header_length + stop

        def floats(name: str):
            start, stop = span(name)
            fh.seek(start)
            return np.frombuffer(fh.read(stop - start), dtype="<f2").astype("<f4")

        for name in sorted(header):
            if header[name].get("dtype") == "F16" and not name.endswith(".step"):
                values = floats(name).tobytes()
                out.seek(place(name, len(values)))
                out.write(values)

        for name, layer in sorted(quantization["layers"].items()):
            rows, columns = layer["shape"]
            blocks = columns // BLOCK_SIZE
            steps = floats(f"{name}.step")
            planes = [_GzipPlane(fh, *span(f"{name}.plane{index}")) for index in range(layer["planes"])]
            slices = CLASSIFIER_SLICES if name == CLASSIFIER else 1
            for index in range(slices):
                first, last = rows * index // slices, rows * (index + 1) // slices
                values_at = place(f"{name}.{index}.values", (last - first) * columns)
                scales_at = place(f"{name}.{index}.scales", (last - first) * blocks * 4)
                for row in range(first, last, _WEIGHTS_AT_ONCE // columns):
                    count = min(_WEIGHTS_AT_ONCE // columns, last - row)
                    zigzag = np.zeros(count * columns, dtype=np.int32)
                    for shift, plane in enumerate(planes):
                        zigzag |= np.frombuffer(plane.read(count * columns), dtype=np.uint8).astype(np.int32) << (8 * shift)
                    codes = ((zigzag >> 1) ^ -(zigzag & 1)).reshape(count, blocks, BLOCK_SIZE)
                    # Nearly every block fits 8 bits as it is; the others get a coarser scale.
                    coarser = np.maximum(np.abs(codes).max(axis=-1) / 127.0, 1.0).astype("<f4")
                    values = np.clip(np.rint(codes / coarser[..., None]), -127, 127) + 128
                    out.seek(values_at + (row - first) * columns)
                    out.write(values.astype(np.uint8).tobytes())
                    out.seek(scales_at + (row - first) * blocks * 4)
                    out.write((steps[row:row + count, None] * coarser).astype("<f4").tobytes())
    return places


def _converted_model(source: Path, config: Path) -> Path:
    """The folder with what onnxruntime opens. It is in the download's own, so deleting the model takes it along."""
    graphs = {path.name: path.read_bytes() for path in (FULL_GRAPH_FILE, HALF_GRAPH_FILE)}
    kept = repo_cache_path(HARUKA_LITE_MODEL_ID) / "converted"
    folder = kept / hashlib.sha256(b"".join(graphs.values()) + source.parent.name.encode()).hexdigest()[:16]
    if not folder.exists():
        # What is there is from another version, or was cut short.
        shutil.rmtree(kept, ignore_errors=True)
        unfinished = kept / "unfinished"
        unfinished.mkdir(parents=True)
        try:
            write_weights(source, config, unfinished / CONVERTED_WEIGHTS_FILE)
            for name, graph in graphs.items():
                (unfinished / name).write_bytes(graph)
            unfinished.rename(folder)
        except BaseException:
            shutil.rmtree(kept, ignore_errors=True)
            raise
    return folder


class HarukaLiteTagger(HarukaTagger):
    name = "haruka-lite"
    kind = "haruka_lite"

    def _reset(self) -> None:
        super()._reset()
        self._run_options = None
        self._full_precision = False

    def _load(self, progress=None) -> None:
        import onnxruntime as ort  # type: ignore

        if tuple(int(part) for part in ort.__version__.split(".")[:2]) < (1, 23):
            raise RuntimeError(
                f"Haruka Lite needs onnxruntime 1.23 or newer, and {ort.__version__} is installed. "
                "Install the AI runtime again to update it."
            )
        files = model_cache_status("haruka_lite").get("files") or {}
        source = _cached_file(files, HARUKA_LITE_WEIGHTS_FILE)
        config = _cached_file(files, HARUKA_LITE_CONFIG_FILE)
        if not source or not config:
            raise RuntimeError("Haruka Lite model files are not downloaded")

        if progress:
            progress("read_tags", 20, "Reading Haruka Lite vocabulary")
        self._names, self._categories = _read_haruka_lite_vocabulary(Path(config))
        if progress:
            progress("load_weights", 40, "Preparing Haruka Lite's weights")
        folder = _converted_model(Path(source), Path(config))
        self._full_precision = load_options().harukaLiteFullPrecision
        half = "CUDAExecutionProvider" in ort.get_available_providers() and not self._full_precision
        for graph in (HALF_GRAPH_FILE, FULL_GRAPH_FILE) if half else (FULL_GRAPH_FILE,):
            self._open_session(ort, str(folder / graph.name), gpu_options={"arena_extend_strategy": "kSameAsRequested"})
            if "CUDAExecutionProvider" in self.providers:
                break  # otherwise the GPU did not start, and a CPU wants full precision
        # Without this onnxruntime keeps what an image needed, which is more than the model itself.
        self._run_options = ort.RunOptions()
        device = "gpu:0" if "CUDAExecutionProvider" in self.providers else "cpu:0"
        self._run_options.add_run_config_entry("memory.enable_memory_arena_shrinkage", device)

    def tag_image(self, path: Path, opts: AutoTagOptions) -> AutoTagResult:
        # The setting may have changed since the model was loaded. A CPU always runs in full precision.
        if "CUDAExecutionProvider" in self.providers and self._full_precision != load_options().harukaLiteFullPrecision:
            self.unload()
        return super().tag_image(path, opts)

    def _image_tensor(self, image):
        """RGB as 0-255: the model's first layer does the normalizing."""
        import numpy as np  # type: ignore

        return np.asarray(image, dtype=np.float32).transpose(2, 0, 1)[None, ...]

    def _run(self, tensor) -> list:
        return self._session.run(None, {self._input_name: tensor}, self._run_options)


_haruka_lite_tagger = HarukaLiteTagger()
