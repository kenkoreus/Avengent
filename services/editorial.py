"""Structured draft patches, weighted editorial checks and targeted revision plans."""

import math
from copy import deepcopy

from core.exceptions import ValidationError

TEXT = {"type": "string"}


def array(item):
    return {"type": "array", "items": item}


def obj(fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def validate(value, schema, path="$", *, integer_check=None):
    kind = schema["type"]
    if kind == "object":
        if not isinstance(value, dict):
            raise ValidationError(path, "object")
        for key, sub in schema["properties"].items():
            if key not in value:
                raise ValidationError(f"{path}.{key}", "missing")
            validate(value[key], sub, f"{path}.{key}", integer_check=integer_check)
        if len(value) != len(schema["properties"]):
            raise ValidationError(path, "unexpected_field")
    elif kind == "array":
        if not isinstance(value, list) or len(value) > 100:
            raise ValidationError(path, "array")
        for i, item in enumerate(value):
            validate(item, schema["items"], f"{path}[{i}]", integer_check=integer_check)
    elif kind == "integer":
        if integer_check:
            integer_check(value, path)
        elif type(value) is not int:
            raise ValidationError(path, "integer")
    elif kind != "string":
        raise ValueError("Unsupported field type")
    elif not isinstance(value, str) or not value.strip():
        raise ValidationError(path, "text")


def select_fields(fields, selected):
    return deepcopy({key: fields[key] for key in selected})


def merge_patch(fields, prior, patch, *, integer_check=None):
    if patch.keys() - fields.keys():
        raise ValidationError("$", "unexpected_field")
    merged = {
        key: patch[key] if key in patch else prior[key] for key in fields if key in patch or key in prior
    }
    validate(merged, obj(fields), integer_check=integer_check)
    return deepcopy(merged)


def score_issues(issues, weights, *, proportional, unit_key, unit_count):
    deductions = {}
    for code, weight in weights.items():
        affected = {i[unit_key] for i in issues if i["code"] == code}
        if affected:
            if code in proportional:
                weight = math.ceil(weight * len(affected) / unit_count)
            deductions[code] = weight
    return 100 - sum(deductions.values()), deductions


def revision_plan(report, fixes, *, extra_sections=None):
    fields = set()
    instructions = []
    for code in report["deductions"]:
        names, guidance = fixes[code]
        fields.update(names.split())
        if extra_sections:
            fields.update(extra_sections(code, report["issues"]))
        instructions.append(guidance)
    return sorted(fields), instructions
