from pathlib import Path
import shutil
import pytest

from cookiecutter import exceptions, generate, hooks, utils


def test_run_hook_raises_failed_hook_exception_with_exit_code() -> None:
    scratch = Path.cwd() / "_cc4_ind_hook_err"
    hooks_dir = scratch / "repo" / "hooks"
    proj_dir = scratch / "proj"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    proj_dir.mkdir(parents=True, exist_ok=True)
    try:
        assert hasattr(exceptions, "FailedHookException")
        assert issubclass(exceptions.FailedHookException, exceptions.CookiecutterException)

        hook_script = hooks_dir / "post_gen_project.py"
        hook_script.write_text("import sys\nsys.exit(3)\n", encoding="utf-8")

        with utils.work_in(str(scratch / "repo")):
            with pytest.raises(exceptions.FailedHookException) as exc_info:
                hooks.run_hook("post_gen_project", str(proj_dir), {})
            assert "3" in str(exc_info.value)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def test_generate_files_removes_project_dir_when_pre_gen_hook_fails() -> None:
    scratch = Path.cwd() / "_cc4_ind_gen_cleanup"
    repo_dir = scratch / "template_repo"
    tmpl_dir = repo_dir / "{{cookiecutter.slug}}"
    hooks_dir = repo_dir / "hooks"
    out_dir = scratch / "out"
    tmpl_dir.mkdir(parents=True, exist_ok=True)
    hooks_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        (tmpl_dir / "README.txt").write_text("hello {{cookiecutter.slug}}\n", encoding="utf-8")
        (hooks_dir / "pre_gen_project.py").write_text(
            "import sys\nsys.exit(2)\n",
            encoding="utf-8",
        )

        generate.generate_files(
            repo_dir=str(repo_dir),
            context={"cookiecutter": {"slug": "aborted_pkg"}},
            output_dir=str(out_dir),
        )
        assert not (out_dir / "aborted_pkg").exists()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def test_generate_files_preserves_project_dir_when_hooks_succeed() -> None:
    scratch = Path.cwd() / "_cc4_ind_gen_ok"
    repo_dir = scratch / "template_repo"
    tmpl_dir = repo_dir / "{{cookiecutter.slug}}"
    hooks_dir = repo_dir / "hooks"
    out_dir = scratch / "out"
    tmpl_dir.mkdir(parents=True, exist_ok=True)
    hooks_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        (tmpl_dir / "README.txt").write_text("hello {{cookiecutter.slug}}\n", encoding="utf-8")
        (hooks_dir / "pre_gen_project.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
        (hooks_dir / "post_gen_project.py").write_text(
            "with open('done.txt', 'w') as fh:\n    fh.write('ok')\n",
            encoding="utf-8",
        )

        created = generate.generate_files(
            repo_dir=str(repo_dir),
            context={"cookiecutter": {"slug": "healthy_pkg"}},
            output_dir=str(out_dir),
        )
        assert Path(created).is_dir()
        assert (out_dir / "healthy_pkg" / "README.txt").is_file()
        assert (out_dir / "healthy_pkg" / "done.txt").read_text(encoding="utf-8") == "ok"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
