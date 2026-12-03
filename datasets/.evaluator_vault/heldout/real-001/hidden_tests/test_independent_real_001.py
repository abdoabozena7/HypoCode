from pathlib import Path
import shutil
import pysnooper


def test_snoop_writes_and_appends_to_string_file_path() -> None:
    scratch = Path.cwd() / "_pysnooper_ind_scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        log_file = scratch / "trace_out.log"

        @pysnooper.snoop(str(log_file))
        def compute(a: int, b: int) -> int:
            total = a + b
            return total * 2

        assert compute(3, 4) == 14
        assert compute(1, 2) == 6
        text = log_file.read_text(encoding="utf-8")
        assert "total = a + b" in text
        assert "14" in text
        assert "6" in text
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def test_snoop_accepts_pathlike_object() -> None:
    scratch = Path.cwd() / "_pysnooper_pathlike_scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        log_file = scratch / "pathlike_trace.log"

        @pysnooper.snoop(log_file)
        def greet(name: str) -> str:
            msg = "hi " + name
            return msg

        assert greet("ada") == "hi ada"
        assert "hi ada" in log_file.read_text(encoding="utf-8")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
