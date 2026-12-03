from chronoparse import normalize_iso_to_utc


def test_positive_half_hour_and_negative_whole_hour_offsets() -> None:
    assert normalize_iso_to_utc("2026-05-10T17:30:00+05:30") == "2026-05-10T12:00:00Z"
    assert normalize_iso_to_utc("2026-05-10T08:00:00-04:00") == "2026-05-10T12:00:00Z"


def test_negative_half_hour_offsets_normalize_accurately() -> None:
    assert normalize_iso_to_utc("2026-05-10T12:00:00-03:30") == "2026-05-10T15:30:00Z"
    assert normalize_iso_to_utc("2026-05-10T12:00:00-00:30") == "2026-05-10T12:30:00Z"
