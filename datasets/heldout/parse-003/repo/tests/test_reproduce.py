from dslquery import filter_records


def test_numeric_and_boolean_unquoted_clauses() -> None:
    rows = [
        {"id": 1, "retries": 4, "active": True},
        {"id": 2, "retries": 1, "active": True},
        {"id": 3, "retries": 5, "active": False},
    ]
    matched = filter_records(rows, "retries >= 3 AND active == true")
    assert [r["id"] for r in matched] == [1]


def test_quoted_leading_zero_zip_and_scientific_sku_preserved_as_strings() -> None:
    rows = [
        {"order_id": "A1", "postal_code": "07030", "bin_code": "2e4"},
        {"order_id": "A2", "postal_code": "10001", "bin_code": "9b1"},
    ]
    by_zip = filter_records(rows, 'postal_code == "07030"')
    by_bin = filter_records(rows, 'bin_code == "2e4"')

    assert [r["order_id"] for r in by_zip] == ["A1"]
    assert [r["order_id"] for r in by_bin] == ["A1"]
