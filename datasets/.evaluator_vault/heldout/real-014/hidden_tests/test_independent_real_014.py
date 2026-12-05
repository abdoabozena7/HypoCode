from pathlib import Path

import black


def test_decode_bytes_and_format_str_handle_empty_and_bom_only_streams() -> None:
    content, encoding, newline = black.decode_bytes(b"")
    assert content == ""
    assert encoding == "utf-8"
    assert newline == "\n"

    bom_content, bom_encoding, bom_newline = black.decode_bytes(b"\xef\xbb\xbf")
    assert bom_content == ""
    assert bom_encoding == "utf-8-sig"
    assert bom_newline == "\n"

    assert black.format_str("", line_length=88) == ""
    parsed = black.lib2to3_parse("")
    assert parsed is not None


def test_format_file_in_place_on_empty_python_file_reports_unchanged(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty_mod.py"
    empty_file.write_bytes(b"")

    changed_write = black.format_file_in_place(
        empty_file,
        line_length=88,
        fast=False,
        write_back=black.WriteBack.YES,
    )
    assert changed_write is False
    assert empty_file.read_bytes() == b""

    changed_check = black.format_file_in_place(
        empty_file,
        line_length=88,
        fast=False,
        write_back=black.WriteBack.NO,
    )
    assert changed_check is False


def test_decode_bytes_still_preserves_crlf_and_lf_for_non_empty_sources() -> None:
    crlf_src, crlf_enc, crlf_nl = black.decode_bytes(b"value = 1\r\n")
    assert crlf_src == "value = 1\n"
    assert crlf_enc == "utf-8"
    assert crlf_nl == "\r\n"

    lf_src, lf_enc, lf_nl = black.decode_bytes(b"# -*- coding: latin-1 -*-\nx = 2\n")
    assert "x = 2\n" in lf_src
    assert lf_enc == "iso-8859-1"
    assert lf_nl == "\n"
