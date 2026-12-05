import io
import pytest
from tqdm import tqdm, trange


def test_disabled_tqdm_infers_total_and_bool_from_sized_iterables() -> None:
    buf = io.StringIO()
    with tqdm(["a", "b", "c"], file=buf, disable=True) as non_empty:
        assert non_empty.total == 3
        assert len(non_empty) == 3
        assert bool(non_empty) is True

    with tqdm([], file=buf, disable=True) as empty_seq:
        assert empty_seq.total == 0
        assert len(empty_seq) == 0
        assert bool(empty_seq) is False


def test_disabled_tqdm_preserves_explicit_positive_and_zero_totals() -> None:
    buf = io.StringIO()
    with tqdm(total=4, file=buf, disable=True) as pos_bar:
        assert pos_bar.total == 4
        assert len(pos_bar) == 4
        assert bool(pos_bar) is True

    with trange(0, file=buf, disable=True) as zero_bar:
        assert zero_bar.total == 0
        assert len(zero_bar) == 0
        assert bool(zero_bar) is False


def test_disabled_tqdm_handles_unsized_generator_and_undefined_bool() -> None:
    buf = io.StringIO()
    gen = (idx * 2 for idx in range(5))
    with tqdm(gen, file=buf, disable=True) as gen_bar:
        assert gen_bar.total is None
        assert list(gen_bar) == [0, 2, 4, 6, 8]

    with tqdm(file=buf, disable=True) as bare_bar:
        assert bare_bar.total is None
        with pytest.raises(TypeError):
            bool(bare_bar)
