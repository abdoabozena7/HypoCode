from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dslquery.scanner import Token, tokenize


@dataclass(frozen=True)
class ComparisonExpr:
    field: str
    op: str
    literal: Any


def _coerce_unquoted_scalar(raw: str) -> Any:
    lowered = raw.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in ("null", "none"):
        return None
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def build_comparison(field_tok: Token, op_tok: Token, val_tok: Token) -> ComparisonExpr:
    if field_tok.kind != "WORD" or field_tok.quoted:
        raise ValueError(f"Invalid field identifier: {field_tok.value!r}")
    if op_tok.kind != "OP":
        raise ValueError(f"Expected operator, got: {op_tok.value!r}")
    if val_tok.kind != "WORD":
        raise ValueError(f"Expected literal value, got: {val_tok.value!r}")
    literal_val = _coerce_unquoted_scalar(val_tok.value)
    return ComparisonExpr(field=field_tok.value, op=op_tok.value, literal=literal_val)


def parse_query(expr: str) -> list[ComparisonExpr]:
    tokens = tokenize(expr)
    if not tokens:
        return []
    clauses: list[ComparisonExpr] = []
    idx = 0
    while idx < len(tokens):
        if idx + 3 > len(tokens):
            raise ValueError("Incomplete comparison clause")
        clauses.append(build_comparison(tokens[idx], tokens[idx + 1], tokens[idx + 2]))
        idx += 3
        if idx < len(tokens):
            if tokens[idx].kind != "AND":
                raise ValueError(f"Expected AND conjunction, got {tokens[idx].value!r}")
            idx += 1
            if idx >= len(tokens):
                raise ValueError("Trailing AND in query")
    return clauses
