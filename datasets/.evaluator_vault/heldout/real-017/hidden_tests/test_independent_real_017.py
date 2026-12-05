from io import StringIO

from tqdm import tqdm


def test_format_meter_numeric_unit_scale_when_total_is_none() -> None:
    rendered_int_scale = tqdm.format_meter(
        n=15,
        total=None,
        elapsed=3.0,
        unit_scale=4,
        unit="B",
    )
    assert "60B" in rendered_int_scale
    assert "20.00B/s" in rendered_int_scale

    rendered_float_scale = tqdm.format_meter(
        n=8,
        total=None,
        elapsed=2.0,
        rate=4.0,
        unit_scale=2.5,
        unit="blk",
    )
    assert "20.0blk" in rendered_float_scale or "20blk" in rendered_float_scale
    assert "10.00blk/s" in rendered_float_scale


def test_format_meter_numeric_unit_scale_with_valid_and_overrun_total() -> None:
    within_total = tqdm.format_meter(
        n=6,
        total=10,
        elapsed=2.0,
        unit_scale=5,
        ascii=True,
    )
    assert "30/50" in within_total
    assert "60%" in within_total

    overrun_total = tqdm.format_meter(
        n=12,
        total=10,
        elapsed=3.0,
        unit_scale=5,
        ascii=True,
    )
    assert "60it" in overrun_total
    assert "20.00it/s" in overrun_total


def test_tqdm_unsized_generator_with_custom_numeric_unit_scale() -> None:
    buf = StringIO()
    items = list(
        tqdm(
            (idx for idx in range(6)),
            file=buf,
            unit_scale=25,
            miniters=1,
            mininterval=0,
        )
    )
    assert items == [0, 1, 2, 3, 4, 5]
    assert "150it" in buf.getvalue()
