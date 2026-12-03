import pytest
from chronoparse import normalize_iso_to_utc, parse_epoch_seconds, parse_offset_seconds


def test_compact_offsets_without_colon() -> None:
    assert parse_offset_seconds("-0930") == -(9 * 3600 + 30 * 60)
    assert parse_offset_seconds("-0045") == -2700
    assert parse_offset_seconds("+1245") == 12 * 3600 + 45 * 60
    assert normalize_iso_to_utc("2026-01-01T00:15:00-0930") == "2026-01-01T09:45:00Z"


def test_date_rollover_across_negative_fractional_offset() -> None:
    assert normalize_iso_to_utc("2026-03-31T21:45:00-03:30") == "2026-04-01T01:15:00Z"


def test_equivalent_instants_produce_identical_epoch() -> None:
    t_utc = parse_epoch_seconds("2026-08-15T18:00:00Z")
    t_nfld = parse_epoch_seconds("2026-08-15T15:30:00-02:30")
    t_india = parse_epoch_seconds("2026-08-15T23:30:00+05:30")
    assert t_utc == t_nfld == t_india


def test_invalid_offsets_rejected() -> None:
    with pytest.raises(ValueError):
        parse_offset_seconds("-15:00")
    with pytest.raises(ValueError):
        parse_offset_seconds("+03:65")
    with pytest.raises(ValueError):
        parse_offset_seconds("+14:30")
