"""Canonical logical requests for incremental sync. Legacy encodings live in journal."""

import hashlib
import json
import math
import re
from decimal import Decimal

SAFE = 2**53 - 1
SCOPE = {"protocol", "environment", "deployment", "endpoint", "dataset", "epoch"}
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def identifier(value):
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise ValueError("Expected lowercase UUID")
    return value


def counter(value):
    if type(value) is not int or not 0 <= value <= SAFE:
        raise ValueError("Invalid sync counter")
    return value


def _number(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("Non-finite JSON number")
    if n == 0:
        return "0"
    # Python repr supplies the nearest shortest round-tripping binary64 decimal.
    d = Decimal(repr(n))
    if 1e-6 <= abs(n) < 1e21:
        return format(d, "f").removesuffix(".0")
    mantissa, exponent = format(d, "e").split("e")
    return f"{mantissa}e{int(exponent):+d}"


def _encode(value):
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) in (int, float):
        return _number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(map(_encode, value)) + "]"
    if isinstance(value, dict):
        return (
            "{"
            + ",".join(
                _encode(k) + ":" + _encode(value[k])
                for k in sorted(value, key=lambda k: k.encode("utf-16-be"))
            )
            + "}"
        )
    raise ValueError("Expected JSON value")


def canonical(value):
    return _encode(value).encode("utf-8")


def parse(raw):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("Duplicate JSON member")
            result[k] = v
        return result

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if canonical(value) != raw:
        raise ValueError("Expected canonical UTF-8 JSON")
    return value


def logical(kind, scope, source, payload):
    if kind not in ("push", "conflict-report", "resolve") or set(scope) != SCOPE:
        raise ValueError("Invalid logical sync request")
    if counter(scope["protocol"]) != 1:
        raise ValueError("Unsupported protocol")
    for key in ("dataset", "epoch"):
        identifier(scope[key])
    for key in ("environment", "deployment", "endpoint"):
        if not isinstance(scope[key], str) or not scope[key]:
            raise ValueError("Invalid scope")
    if source != "laptop":
        identifier(source)
    return canonical(
        {
            "version": 1,
            "type": kind,
            "scope": scope,
            "source": source,
            "payload": payload,
        }
    )


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_group(group):
    if not isinstance(group, dict) or set(group) != {
        "transaction",
        "operations",
        "review",
    }:
        raise ValueError("Invalid mutation group")
    identifier(group["transaction"])
    ops = group["operations"]
    if (
        not isinstance(ops, list)
        or not ops
        or (group["review"] is not None and not isinstance(group["review"], dict))
    ):
        raise ValueError("Invalid mutation group")
    for op in ops:
        if not isinstance(op, dict) or set(op) != {
            "operation",
            "table",
            "id",
            "action",
            "baseRevision",
            "document",
            "predecessor",
            "dependencies",
        }:
            raise ValueError("Invalid operation")
        identifier(op["operation"])
        identifier(op["id"])
        counter(op["baseRevision"])
        if op["action"] not in ("create", "update", "delete"):
            raise ValueError("Invalid action")
        if (op["action"] == "delete" and op["document"] is not None) or (
            op["action"] != "delete" and not isinstance(op["document"], dict)
        ):
            raise ValueError("Invalid document")
        if op["predecessor"] is not None:
            identifier(op["predecessor"])
        if not isinstance(op["dependencies"], list):
            raise TypeError("Invalid dependencies")
        for dependency in op["dependencies"]:
            identifier(dependency)
    if len({op["operation"] for op in ops}) != len(ops):
        raise ValueError("Duplicate operation")
    return ops
