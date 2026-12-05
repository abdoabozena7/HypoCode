import io
import pysnooper


def test_single_predicate_and_formatter_pair_in_custom_repr() -> None:
    buf = io.StringIO()

    @pysnooper.snoop(
        buf,
        custom_repr=(
            lambda val: isinstance(val, dict) and "secret" in val,
            lambda d: f"<redacted dict keys={len(d)}>",
        ),
    )
    def build_payload(user: str, tok_parts: tuple[str, ...]) -> int:
        payload = {"user": user, "secret": "".join(tok_parts)}
        return len(payload)

    assert build_payload("alice", ("s", "3", "c", "r", "3", "t")) == 2
    trace_text = buf.getvalue()
    assert "<redacted dict keys=2>" in trace_text
    assert "s3cr3t" not in trace_text


def test_single_type_and_formatter_pair_in_custom_repr() -> None:
    buf = io.StringIO()

    @pysnooper.snoop(buf, custom_repr=(set, lambda s: f"SET({len(s)})"))
    def count_unique(items: list[int]) -> int:
        uniq = set(items)
        return len(uniq)

    assert count_unique([1, 2, 2, 3]) == 3
    assert "SET(3)" in buf.getvalue()


def test_two_pair_custom_repr_tuple_remains_intact() -> None:
    buf = io.StringIO()

    @pysnooper.snoop(
        buf,
        custom_repr=(
            (list, lambda xs: f"LIST[{len(xs)}]"),
            (tuple, lambda xs: f"TUPLE[{len(xs)}]"),
        ),
    )
    def transform() -> int:
        items_list = [10, 20, 30]
        items_tuple = (40, 50)
        return len(items_list) + len(items_tuple)

    assert transform() == 5
    trace_text = buf.getvalue()
    assert "LIST[3]" in trace_text
    assert "TUPLE[2]" in trace_text
