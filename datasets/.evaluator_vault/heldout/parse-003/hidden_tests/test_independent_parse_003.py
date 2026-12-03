from dslquery import filter_records, parse_query


def test_quoted_true_and_null_strings_do_not_match_booleans_or_none() -> None:
    rows = [
        {"k": 1, "label": "true", "flag": True, "tag": "null"},
        {"k": 2, "label": "other", "flag": True, "tag": None},
    ]
    res = filter_records(rows, "label == 'true' AND tag == 'null'")
    assert [r["k"] for r in res] == [1]

    unquoted_null = filter_records(rows, "tag == null")
    assert [r["k"] for r in unquoted_null] == [2]


def test_unquoted_int_does_not_match_string_field_and_vice_versa() -> None:
    rows = [
        {"id": "0042", "count": 42},
        {"id": 42, "count": 10},
    ]
    assert [r["count"] for r in filter_records(rows, 'id == "0042"')] == [42]
    assert [r["count"] for r in filter_records(rows, "id == 42")] == [10]


def test_float_and_negative_number_comparisons_still_work() -> None:
    rows = [
        {"sensor": "s1", "delta": -1.5},
        {"sensor": "s2", "delta": 0.25},
    ]
    assert [r["sensor"] for r in filter_records(rows, "delta < 0.0")] == ["s1"]
    clauses = parse_query("delta >= -2.5 AND sensor != 's0'")
    assert clauses[0].literal == -2.5
    assert clauses[1].literal == "s0"
