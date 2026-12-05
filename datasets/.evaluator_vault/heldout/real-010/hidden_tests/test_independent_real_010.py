from tqdm import tqdm
from tqdm.utils import disp_trim


def test_format_meter_returns_rendered_string_when_ncols_omitted() -> None:
    rendered_with_total = tqdm.format_meter(25, 100, 5.0)
    assert isinstance(rendered_with_total, str)
    assert "25%" in rendered_with_total
    assert "25/100" in rendered_with_total

    rendered_custom_no_total = tqdm.format_meter(
        7,
        None,
        2.0,
        bar_format="{n_fmt} items|{bar}|elapsed {elapsed}",
    )
    assert isinstance(rendered_custom_no_total, str)
    assert "7 items|" in rendered_custom_no_total
    assert "|elapsed 00:02" in rendered_custom_no_total


def test_disp_trim_ansi_reset_deduplication_and_stripped_ansi() -> None:
    exact_reset_boundary = disp_trim("hello\033[32mworld\033[0m!!", 10)
    assert exact_reset_boundary == "hello\033[32mworld\033[0m"
    assert not exact_reset_boundary.endswith("\033[0m\033[0m")

    trimmed_before_ansi = disp_trim("plain\033[31mred\033[0m", 4)
    assert trimmed_before_ansi == "plai"
    assert "\033" not in trimmed_before_ansi

    trimmed_mid_ansi = disp_trim("\033[34mabcdef\033[0m", 3)
    assert trimmed_mid_ansi == "\033[34mabc\033[0m"


def test_format_meter_ncols_trimming_with_ansi_segments() -> None:
    out_at_reset = tqdm.format_meter(
        5,
        10,
        1.0,
        ncols=8,
        bar_format="ab\033[33mdefghi\033[0mjk{bar:6}",
    )
    assert out_at_reset == "ab\033[33mdefghi\033[0m"

    out_before_ansi = tqdm.format_meter(
        5,
        10,
        1.0,
        ncols=3,
        bar_format="abcd\033[33mefgh\033[0m{bar:6}",
    )
    assert out_before_ansi == "abc"
