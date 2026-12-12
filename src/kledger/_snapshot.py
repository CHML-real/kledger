"""Lossless JSON values for ledger snapshots."""
from __future__ import annotations

from base64 import b64decode, b64encode
from typing import Any

_TAG = "__kledger_type__"


def encode(value: Any) -> Any:
    if value is None or type(value) in (bool, int, float, str):
        return value
    if type(value) is bytes:
        return {_TAG: "bytes", "data": b64encode(value).decode("ascii")}
    if type(value) is list:
        return [encode(item) for item in value]
    if type(value) in (tuple, frozenset):
        return {_TAG: type(value).__name__, "items": [encode(item) for item in value]}
    if type(value) is dict:
        if _TAG not in value and all(type(key) is str for key in value):
            return {key: encode(item) for key, item in value.items()}
        return {_TAG: "dict", "items": [[encode(key), encode(item)] for key, item in value.items()]}
    if type(value).__module__ == "numpy" and type(value).__name__ == "ndarray":
        if not value.dtype.hasobject and value.dtype.fields is None and value.dtype.metadata is None:
            return {
                _TAG: "ndarray",
                "dtype": value.dtype.str,
                "shape": list(value.shape),
                "data": b64encode(value.tobytes()).decode("ascii"),
            }
    raise TypeError(f"unsupported snapshot value: {type(value).__name__}")


def decode(value: Any) -> Any:
    if isinstance(value, list):
        return [decode(item) for item in value]
    if not isinstance(value, dict):
        return value
    kind = value.get(_TAG)
    if kind is None:
        return {key: decode(item) for key, item in value.items()}
    if kind == "bytes":
        return b64decode(value["data"], validate=True)
    if kind == "tuple":
        return tuple(decode(item) for item in value["items"])
    if kind == "frozenset":
        return frozenset(decode(item) for item in value["items"])
    if kind == "dict":
        return {decode(key): decode(item) for key, item in value["items"]}
    if kind == "ndarray":
        import numpy as np

        dtype = np.dtype(value["dtype"])
        data = b64decode(value["data"], validate=True)
        return np.frombuffer(data, dtype=dtype).reshape(value["shape"]).copy()
    raise ValueError(f"unknown snapshot value type: {kind}")
