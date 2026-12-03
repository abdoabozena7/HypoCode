from __future__ import annotations

from typing import Any

from dslquery.ast_nodes import ComparisonExpr, parse_query


def _matches_clause(record: dict[str, Any], clause: ComparisonExpr) -> bool:
    if clause.field not in record:
        return False
    actual = record[clause.field]
    expected = clause.literal

    if clause.op == "==":
        if isinstance(actual, bool) != isinstance(expected, bool):
            return False
        return type(actual) is type(expected) and actual == expected
    if clause.op == "!=":
        if isinstance(actual, bool) != isinstance(expected, bool):
            return True
        return type(actual) is not type(expected) or actual != expected

    if actual is None or expected is None or type(actual) is not type(expected):
        return False
    if clause.op == ">":
        return bool(actual > expected)
    if clause.op == ">=":
        return bool(actual >= expected)
    if clause.op == "<":
        return bool(actual < expected)
    if clause.op == "<=":
        return bool(actual <= expected)
    raise ValueError(f"Unsupported operator: {clause.op}")


def filter_records(records: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    clauses = parse_query(query)
    return [rec for rec in records if all(_matches_clause(rec, c) for c in clauses)]
