"""Validate the --describe contract used by standalone skill checks."""
from __future__ import annotations

from typing import Any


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


def _is_non_negative_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _validate_version_and_operation(value: dict[str, Any], errors: list[str]) -> None:
    if value.get("schema_version") != "1.0":
        errors.append("unsupported schema_version")
    if not isinstance(value.get("operation"), str) or not value["operation"]:
        errors.append("invalid operation")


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
