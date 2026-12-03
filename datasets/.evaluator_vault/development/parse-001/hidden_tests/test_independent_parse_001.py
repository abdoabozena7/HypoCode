import pytest
from telemparse import ingest_csv_batch, split_csv_record


def test_empty_quoted_and_trailing_empty_fields() -> None:
    assert split_csv_record('a,"",b,') == ["a", "", "b", ""]


def test_multiple_consecutive_doubled_quotes_and_unc_paths() -> None:
    raw = (
        "host,install_dir,latency_ms,status_code,note\n"
        'filesrv,"\\\\nas01\\share\\logs\\",9.125,201,"""""quoted"""""\n'
    )
    rows = ingest_csv_batch(raw)
    assert len(rows) == 1
    assert rows[0].install_dir == "\\\\nas01\\share\\logs\\"
    assert rows[0].note == '""quoted""'
    assert rows[0].status_code == 201


def test_unterminated_quote_raises_value_error() -> None:
    with pytest.raises(ValueError):
        split_csv_record('host,"unclosed\\,12.0,200,ok')


def test_custom_delimiter_with_quotes_and_backslashes() -> None:
    cols = split_csv_record('n1|"D:\\bin\\"|42|"x|""y"""', delimiter="|")
    assert cols == ["n1", "D:\\bin\\", "42", 'x|"y"']
