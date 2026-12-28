#!/usr/bin/env python3
"""Make haruka_lite.onnx and haruka_lite_half.onnx, the operations of the Haruka Lite tagger.

They go beside backend/app/ai/auto_tagger/taggers/haruka_lite.py. They hold no weights, but name the place of each in the file that haruka_lite.py's
write_weights() makes, so run this again whenever that changes. Needs the onnx package on top of
the AI runtime, and a folder with the model's files from Hugging Face:

    python scripts/build-haruka-lite-graph.py <folder with model.safetensors and config.json>
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.ai.auto_tagger.taggers import haruka_lite  # noqa: E402

nodes: list = []
initializers: list = []
places: dict[str, tuple[int, int]] = {}
# Half precision for the GPU, where it is nearly twice as fast. The weights file is the same: onnxruntime
# converts what it reads once, while loading.
half = False


def constant(name: str, value, keep: bool = False) -> str:
    if name not in {tensor.name for tensor in initializers}:
        value = np.asarray(value)
        initializers.append(numpy_helper.from_array(value.astype(np.float16) if half and not keep and value.dtype == np.float32 else value, name))
    return name


def weight(name: str, shape: list[int], kind: int = TensorProto.FLOAT) -> str:
    """A tensor in the converted weights file."""
    offset, length = places[name]
    assert length == int(np.prod(shape)) * (1 if kind == TensorProto.UINT8 else 4), name
    tensor = TensorProto(name=name, data_type=kind, dims=shape, data_location=TensorProto.EXTERNAL)
    for key, value in (("location", haruka_lite.CONVERTED_WEIGHTS_FILE), ("offset", offset), ("length", length)):
        tensor.external_data.add(key=key, value=str(value))
    initializers.append(tensor)
    return op("Cast", name, to=TensorProto.FLOAT16) if half and kind == TensorProto.FLOAT else name


def op(kind: str, *inputs: str, outputs: int = 1, domain: str = "", **attributes):
    names = [f"v{len(nodes)}_{index}" for index in range(outputs)]
    nodes.append(helper.make_node(kind, list(inputs), names, name=f"{kind}_{len(nodes)}", domain=domain, **attributes))
    return names[0] if outputs == 1 else names


def numbers(*values: int) -> str:
    return constant("n_" + "_".join(map(str, values)), np.array(values, dtype=np.int64))


def reshape(x: str, *shape: int) -> str:
    return op("Reshape", x, numbers(*shape))


def matmul(x: str, name: str, layers: dict) -> str:
    rows, columns = layers[f"{name}.weight"]["shape"]
    blocks = columns // haruka_lite.BLOCK_SIZE
    slices = haruka_lite.CLASSIFIER_SLICES if f"{name}.weight" == haruka_lite.CLASSIFIER else 1
    parts = []
    for index in range(slices):
        count = rows * (index + 1) // slices - rows * index // slices
        part = f"{name}.weight.{index}"
        parts.append(op(
            "MatMulNBits", x,
            weight(f"{part}.values", [count, blocks, haruka_lite.BLOCK_SIZE], TensorProto.UINT8),
            weight(f"{part}.scales", [count * blocks]),
            # Level 4: on a CPU, multiply in 8 bits instead of expanding the weights.
            domain="com.microsoft", K=columns, N=count, bits=8, block_size=haruka_lite.BLOCK_SIZE, accuracy_level=4,
        ))
    joined = op("Concat", *parts, axis=-1) if slices > 1 else parts[0]
    return op("Add", joined, weight(f"{name}.bias", [rows]))


def layer_norm(x: str, name: str, size: int) -> str:
    return op("LayerNormalization", x, weight(f"{name}.weight", [size]), weight(f"{name}.bias", [size]), axis=-1, epsilon=1e-6)


def build(config: dict) -> onnx.ModelProto:
    """The model as foidfinder runs it: EVA02 with its input normalizing and attention scales in the weights."""
    model, layers = config["model"], config["quantization"]["layers"]
    dim, heads, hidden, patch = model["dim"], model["heads"], model["mlp_hidden"], model["patch_size"]
    grid = model["img_size"] // patch
    tokens, head_dim = grid * grid + 1, dim // heads

    kernel = op("Transpose", weight("patch_w", [dim, patch, patch, 3]), perm=[0, 3, 1, 2])
    x = op("Conv", op("Cast", "images", to=TensorProto.FLOAT16) if half else "images", kernel, strides=[patch, patch], kernel_shape=[patch, patch])
    x = op("Transpose", reshape(x, 1, dim, tokens - 1), perm=[0, 2, 1])
    x = op("Concat", weight("cls", [1, 1, dim]), op("Add", x, weight("patch_b", [1, tokens - 1, dim])), axis=1)

    # Rotary positions: half of the angles from the row, half from the column, none for the first token.
    bands = head_dim // 4
    speeds = 1 / (10000 ** (np.arange(bands, dtype=np.float32) / bands)).astype(np.float32)
    places_1d = np.arange(grid, dtype=np.float32) / grid * model["rope_ref_grid"]
    angles = (places_1d[:, None] * speeds).astype(np.float32)
    by_row = op("Expand", constant("row_angles", angles[:, None, :], keep=True), numbers(grid, grid, bands))
    by_column = op("Expand", constant("column_angles", angles[None, :, :], keep=True), numbers(grid, grid, bands))
    angle = reshape(op("Concat", by_row, by_column, axis=2), tokens - 1, head_dim // 2)
    angle = op("Concat", constant("first_angle", np.zeros((1, head_dim // 2), dtype=np.float32), keep=True), angle, axis=0)
    angle = op("Expand", reshape(angle, tokens, head_dim // 2, 1), numbers(tokens, head_dim // 2, 2))
    angle = reshape(angle, tokens, head_dim)
    # In full precision either way: only then does onnxruntime work them out once, while loading.
    cos, sin = op("Cos", angle), op("Sin", angle)
    if half:
        cos, sin = (op("Cast", table, to=TensorProto.FLOAT16) for table in (cos, sin))

    def rotate(q: str) -> str:
        a, b = op("Split", reshape(q, 1, heads, tokens, head_dim // 2, 2), numbers(1, 1), outputs=2, axis=4)
        turned = reshape(op("Concat", op("Neg", b), a, axis=4), 1, heads, tokens, head_dim)
        return op("Add", op("Mul", q, cos), op("Mul", turned, sin))

    def split_heads(t: str, count: int, by: int, perm: list[int]) -> str:
        return op("Transpose", reshape(t, 1, count, by, dim // by), perm=perm)

    for index in range(model["depth"]):
        block = f"blocks.{index}"
        qkv = op("Split", matmul(layer_norm(x, f"{block}.norm1", dim), f"{block}.qkv", layers), numbers(dim, dim, dim), outputs=3, axis=2)
        q, k, v = (split_heads(t, tokens, heads, [0, 2, 1, 3]) for t in qkv)
        attention = op("Softmax", op("MatMul", rotate(q), op("Transpose", rotate(k), perm=[0, 1, 3, 2])), axis=-1)
        y = reshape(op("Transpose", op("MatMul", attention, v), perm=[0, 2, 1, 3]), 1, tokens, dim)
        x = op("Add", x, matmul(y, f"{block}.proj", layers))
        gate, value = op(
            "Split", matmul(layer_norm(x, f"{block}.norm2", dim), f"{block}.fc1", layers), numbers(hidden, hidden), outputs=2, axis=2,
        )
        y = op("Mul", op("Mul", gate, op("Sigmoid", gate)), value)
        x = op("Add", x, matmul(layer_norm(y, f"{block}.mlp_norm", hidden), f"{block}.fc2", layers))

    # The pool: 6 coarse queries, then 3 finer ones under each.
    pool_heads, coarse, leaves, leaf_dim = (model[key] for key in ("pool_heads", "coarse_queries", "leaf_queries", "leaf_dim"))
    x = layer_norm(layer_norm(x, "norm", dim), "pool.norm", dim)
    keys, values = op("Split", matmul(x, "pool.kv", layers), numbers(dim, dim), outputs=2, axis=2)
    keys, values = split_heads(keys, tokens, pool_heads, [0, 2, 3, 1]), split_heads(values, tokens, pool_heads, [0, 2, 1, 3])

    def pool(queries: str, bias: str, count: int) -> tuple[str, str]:
        scores = op("MatMul", split_heads(queries, count, pool_heads, [0, 2, 1, 3]), keys)
        attention = op("Mul", op("Softmax", scores, axis=2), op("Sigmoid", op("Add", scores, weight(bias, [1, 1, count, 1]))))
        return attention, reshape(op("Transpose", op("MatMul", attention, values), perm=[0, 2, 1, 3]), 1, count, dim)

    _, found = pool(weight("pool.q_coarse", [1, coarse, dim]), "pool.q_coarse_bias", coarse)
    parents = constant("parents", np.arange(leaves, dtype=np.int64) // (leaves // coarse))
    parent = op("Gather", layer_norm(found, "pool.trunk_norm", dim), parents, axis=1)
    queries = layer_norm(op("Add", parent, weight("pool.q_child", [1, leaves, dim])), "pool.child_q_norm", dim)
    attention, found = pool(queries, "pool.q_child_bias", leaves)
    mass = op("ReduceMean", op("ReduceSum", attention, numbers(3), keepdims=1), axes=[1], keepdims=0)
    share = op("Div", mass, op("Add", mass, constant("four", np.array(4, dtype=np.float32))))
    found = op("Mul", layer_norm(op("Add", parent, found), "pool.leaf_norm", dim), share)
    leaf = op("MatMul", reshape(found, leaves, 1, dim), weight("pool.leaf.weight", [leaves, dim, leaf_dim]))
    leaf = op("Add", reshape(leaf, leaves, leaf_dim), weight("pool.leaf.bias", [leaves, leaf_dim]))
    logits = matmul(reshape(leaf, 1, leaves * leaf_dim), "head", layers)
    nodes.append(helper.make_node("Cast", [logits], ["logits"], name="logits", to=TensorProto.FLOAT))

    size = model["img_size"]
    graph = helper.make_graph(
        nodes, "haruka_lite",
        [helper.make_tensor_value_info("images", TensorProto.FLOAT, [1, 3, size, size])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, len(config["tags"])])],
        initializers,
    )
    return helper.make_model(
        graph, ir_version=9, opset_imports=[helper.make_opsetid("", 17), helper.make_opsetid("com.microsoft", 1)],
    )


def main() -> None:
    global half
    source, config = Path(sys.argv[1]) / "model.safetensors", Path(sys.argv[1]) / "config.json"
    with tempfile.TemporaryDirectory() as folder:
        places.update(haruka_lite.write_weights(source, config, Path(folder) / haruka_lite.CONVERTED_WEIGHTS_FILE))
    for path, half in ((haruka_lite.FULL_GRAPH_FILE, False), (haruka_lite.HALF_GRAPH_FILE, True)):
        nodes.clear()
        initializers.clear()
        path.write_bytes(build(json.loads(config.read_text(encoding="utf-8"))).SerializeToString())
        print(f"Wrote {path.name}, {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
