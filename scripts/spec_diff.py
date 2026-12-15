#!/usr/bin/env python3
"""Compare FastAPI's generated OpenAPI schema against docs/api/openapi.ml.yaml (E00-S4, NFR8).

Ignores `info.version`, descriptions/examples, and OpenAPI 3.0.3 (`nullable: true`) vs
OpenAPI 3.1.0 (`anyOf: [T, {type: null}]`) representation differences while strictly enforcing
paths, HTTP methods, operationIds, security schemes, request/response schemas, required fields,
types, enums, and numeric/string bounds.
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTRACT_PATH = REPO_ROOT / "docs" / "api" / "openapi.ml.yaml"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}


def _resolve_ref(spec: dict[str, Any], node: Any) -> Any:
    if isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            return node
        target: Any = spec
        for part in ref[2:].split("/"):
            target = target[part]
        merged = {k: v for k, v in node.items() if k != "$ref"}
        resolved = _resolve_ref(spec, target)
        if isinstance(resolved, dict) and merged:
            return {**resolved, **merged}
        return resolved
    return node


def _normalize_schema(spec: dict[str, Any], raw: Any) -> dict[str, Any]:
    node = _resolve_ref(spec, raw)
    if not isinstance(node, dict):
        return {}

    nullable = bool(node.get("nullable", False))
    if "anyOf" in node:
        branches = [_resolve_ref(spec, b) for b in node["anyOf"]]
        non_null = [b for b in branches if b.get("type") != "null"]
        if len(non_null) < len(branches):
            nullable = True
        if len(non_null) == 1:
            node = non_null[0]

    out: dict[str, Any] = {}
    if "type" in node:
        out["type"] = node["type"]
    if nullable:
        out["nullable"] = True
    if "format" in node and node["format"] != "int64":
        # FastAPI/Pydantic emits integer without int64 format; keep date/email/etc.
        out["format"] = node["format"]
    if "enum" in node:
        out["enum"] = sorted(node["enum"], key=str)
    for bound in ("minimum", "maximum", "minLength", "maxLength"):
        if bound in node:
            out[bound] = node[bound]

    if node.get("type") == "object" or "properties" in node or "additionalProperties" in node:
        out["type"] = "object"
        props = node.get("properties", {})
        if props:
            out["properties"] = {
                k: _normalize_schema(spec, v) for k, v in sorted(props.items())
            }
        req = sorted(node.get("required", []))
        if req:
            out["required"] = req
        addl = node.get("additionalProperties")
        if isinstance(addl, dict):
            out["additionalProperties"] = _normalize_schema(spec, addl)
    elif node.get("type") == "array":
        out["items"] = _normalize_schema(spec, node.get("items", {}))

    return out


def _effective_security(spec: dict[str, Any], op: dict[str, Any]) -> list[str]:
    sec = op.get("security")
    if sec is None:
        sec = spec.get("security", [])
    names: list[str] = []
    for item in sec:
        if isinstance(item, dict):
            names.extend(sorted(item.keys()))
    return sorted(set(names))


def diff_specs(contract: dict[str, Any], generated: dict[str, Any]) -> list[str]:
    """Return a list of human-readable drift messages (empty list means contract matches)."""
    diffs: list[str] = []

    if contract.get("info", {}).get("title") != generated.get("info", {}).get("title"):
        diffs.append(
            f"info.title mismatch: contract={contract.get('info', {}).get('title')!r} "
            f"generated={generated.get('info', {}).get('title')!r}"
        )

    c_schemes = contract.get("components", {}).get("securitySchemes", {})
    g_schemes = generated.get("components", {}).get("securitySchemes", {})
    for name, c_def in sorted(c_schemes.items()):
        if name not in g_schemes:
            diffs.append(f"securitySchemes.{name}: missing in FastAPI spec")
            continue
        for field in ("type", "in", "name"):
            if c_def.get(field) != g_schemes[name].get(field):
                diffs.append(
                    f"securitySchemes.{name}.{field}: contract={c_def.get(field)!r} "
                    f"generated={g_schemes[name].get(field)!r}"
                )

    c_paths = contract.get("paths", {})
    g_paths = generated.get("paths", {})
    if set(c_paths.keys()) != set(g_paths.keys()):
        diffs.append(
            f"paths mismatch: contract={sorted(c_paths.keys())} "
            f"generated={sorted(g_paths.keys())}"
        )

    for path in sorted(set(c_paths.keys()) & set(g_paths.keys())):
        c_methods = {k.lower(): v for k, v in c_paths[path].items() if k.lower() in HTTP_METHODS}
        g_methods = {k.lower(): v for k, v in g_paths[path].items() if k.lower() in HTTP_METHODS}
        if set(c_methods.keys()) != set(g_methods.keys()):
            diffs.append(
                f"{path}: methods mismatch contract={sorted(c_methods)} "
                f"generated={sorted(g_methods)}"
            )
            continue

        for method in sorted(c_methods.keys()):
            c_op = c_methods[method]
            g_op = g_methods[method]
            label = f"{method.upper()} {path}"

            if c_op.get("operationId") != g_op.get("operationId"):
                diffs.append(
                    f"{label} operationId: contract={c_op.get('operationId')!r} "
                    f"generated={g_op.get('operationId')!r}"
                )

            c_sec = _effective_security(contract, c_op)
            g_sec = _effective_security(generated, g_op)
            if c_sec != g_sec:
                diffs.append(f"{label} security: contract={c_sec} generated={g_sec}")

            c_req = (
                c_op.get("requestBody", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema")
            )
            g_req = (
                g_op.get("requestBody", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema")
            )
            if bool(c_req) != bool(g_req):
                diffs.append(f"{label} requestBody presence mismatch")
            elif c_req is not None:
                c_norm = _normalize_schema(contract, c_req)
                g_norm = _normalize_schema(generated, g_req)
                if c_norm != g_norm:
                    diffs.append(
                        f"{label} requestBody schema drift:\n"
                        f"  contract:  {c_norm}\n"
                        f"  generated: {g_norm}"
                    )

            c_resps = c_op.get("responses", {})
            g_resps = g_op.get("responses", {})
            for code in sorted(c_resps.keys()):
                if code.upper() == "4XX":
                    continue
                if code not in g_resps:
                    diffs.append(f"{label} response {code}: missing in FastAPI spec")
                    continue
                c_schema = (
                    c_resps[code].get("content", {}).get("application/json", {}).get("schema")
                )
                g_schema = (
                    g_resps[code].get("content", {}).get("application/json", {}).get("schema")
                )
                if c_schema is not None:
                    c_norm = _normalize_schema(contract, c_schema)
                    g_norm = _normalize_schema(generated, g_schema)
                    if c_norm != g_norm:
                        diffs.append(
                            f"{label} response {code} schema drift:\n"
                            f"  contract:  {c_norm}\n"
                            f"  generated: {g_norm}"
                        )

    return diffs


def main() -> int:
    sys.path.insert(0, str(REPO_ROOT / "services" / "ml"))
    from app.main import app  # noqa: PLC0415

    contract = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    generated = app.openapi()
    diffs = diff_specs(contract, generated)
    if diffs:
        print("FAIL: FastAPI /openapi.json differs from docs/api/openapi.ml.yaml:")
        for d in diffs:
            print(f" - {d}")
        return 1
    print("ok   FastAPI /openapi.json matches docs/api/openapi.ml.yaml (ignoring info.version)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
