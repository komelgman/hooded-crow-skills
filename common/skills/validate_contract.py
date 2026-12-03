"""Dependency-free validation for the version 1.0 skill output contracts."""

from __future__ import annotations

import pathlib
from typing import Any


EXECUTION_FIELDS = (
    "schema_version",
    "operation",
    "status",
    "complete",
    "requested_options",
    "effective_options",
    "artifact_dir",
    "manifest_path",
    "artifact_summary",
    "result",
    "warnings",
    "errors",
)
DESCRIBE_FIELDS = (
    "schema_version",
    "operation",
    "arguments",
    "defaults",
    "side_effects",
    "exit_codes",
)


def _missing(value: dict[str, Any], required: tuple[str, ...]) -> list[str]:
    return [f"missing field: {name}" for name in required if name not in value]


def _is_absolute_path(value: object) -> bool:
    return isinstance(value, str) and pathlib.PurePath(value).is_absolute()


def _is_non_negative_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _validate_version_and_operation(value: dict[str, Any], errors: list[str]) -> None:
    if value.get("schema_version") != "1.0":
        errors.append("unsupported schema_version")
    if not isinstance(value.get("operation"), str) or not value["operation"]:
        errors.append("invalid operation")


def _validate_optional_path(value: object, field: str, errors: list[str]) -> None:
    if value is not None and not _is_absolute_path(value):
        errors.append(f"{field} must be an absolute path or null")


def validate_execution_result(value: dict) -> list[str]:
    """Return deterministic contract violations for an execution result."""
    if not isinstance(value, dict):
        return ["value must be an object"]

    errors = _missing(value, EXECUTION_FIELDS)
    _validate_version_and_operation(value, errors)

    if value.get("status") not in {"success", "partial", "error"}:
        errors.append("invalid status")
    if not isinstance(value.get("complete"), bool):
        errors.append("complete must be a boolean")
    if value.get("status") == "partial" and value.get("complete") is not False:
        errors.append("partial status requires complete=false")

    for field in ("requested_options", "effective_options", "result"):
        if not isinstance(value.get(field), dict):
            errors.append(f"{field} must be an object")
    for field in ("warnings", "errors"):
        if not isinstance(value.get(field), list):
            errors.append(f"{field} must be an array")

    _validate_optional_path(value.get("artifact_dir"), "artifact_dir", errors)
    _validate_optional_path(value.get("manifest_path"), "manifest_path", errors)

    summary = value.get("artifact_summary")
    if not isinstance(summary, dict):
        errors.append("artifact_summary must be an object")
    else:
        for field in ("count", "bytes", "index_path"):
            if field not in summary:
                errors.append(f"missing artifact_summary field: {field}")
        for field in ("count", "bytes"):
            if not _is_non_negative_integer(summary.get(field)):
                errors.append(f"artifact_summary.{field} must be a non-negative integer")
        _validate_optional_path(summary.get("index_path"), "artifact_summary.index_path", errors)

    return errors


def validate_describe(value: dict) -> list[str]:
    """Return deterministic contract violations for a --describe result."""
    if not isinstance(value, dict):
        return ["value must be an object"]

    errors = _missing(value, DESCRIBE_FIELDS)
    _validate_version_and_operation(value, errors)

    arguments = value.get("arguments")
    if not isinstance(arguments, list):
        errors.append("arguments must be an array")
    elif not all(isinstance(argument, dict) for argument in arguments):
        errors.append("arguments must contain only objects")
    if not isinstance(value.get("defaults"), dict):
        errors.append("defaults must be an object")

    side_effects = value.get("side_effects")
    if not isinstance(side_effects, list):
        errors.append("side_effects must be an array")
    elif not all(isinstance(effect, str) for effect in side_effects):
        errors.append("side_effects must contain only strings")
    exit_codes = value.get("exit_codes")
    if not isinstance(exit_codes, dict):
        errors.append("exit_codes must be an object")
    elif not all(
        isinstance(name, str) and name and _is_non_negative_integer(code)
        for name, code in exit_codes.items()
    ):
        errors.append("exit_codes must map non-empty names to non-negative integers")

    return errors
