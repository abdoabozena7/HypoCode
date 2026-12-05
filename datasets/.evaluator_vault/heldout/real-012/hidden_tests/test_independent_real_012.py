import io
from tqdm import tqdm
from tqdm._tqdm import format_meter, format_sizeof


def test_format_sizeof_rounding_promotion_across_thresholds() -> None:
    assert format_sizeof(9.994, suffix="B") == "9.99B"
    assert format_sizeof(9.996, suffix="B") == "10.0B"
    assert format_sizeof(99.94, suffix="B") == "99.9B"
    assert format_sizeof(99.96, suffix="B") == "100B"
    assert format_sizeof(999.4, suffix="B") == "999B"
    assert format_sizeof(999.96, suffix="B") == "1.00KB"
    assert format_sizeof(999999, suffix="B") == "1.00MB"


def test_format_sizeof_negative_magnitudes_and_meter_integration() -> None:
    assert format_sizeof(-9.996) == "-10.0"
    assert format_sizeof(-9999, suffix="iB") == "-10.0KiB"
    meter = format_meter(50, 99999, 2.0, unit_scale=True, unit="B")
    assert "50.0/100K " in meter


def test_manual_total_tqdm_len_without_iterable_and_with_iterable() -> None:
    buf = io.StringIO()
    manual_bar = tqdm(total=7, file=buf, miniters=1)
    try:
        assert len(manual_bar) == 7
        manual_bar.update(3)
        assert manual_bar.n == 3
        assert len(manual_bar) == 7
    finally:
        manual_bar.close()

    seq_bar = tqdm([10, 20, 30, 40], file=buf)
    try:
        assert len(seq_bar) == 4
    finally:
        seq_bar.close()
