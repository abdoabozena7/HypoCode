from pathlib import Path
import shutil
from cookiecutter import hooks


def test_find_hook_collects_multiple_matching_scripts_and_ignores_backups() -> None:
    scratch = Path.cwd() / "_cookiecutter_ind_scratch"
    hooks_dir = scratch / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    try:
        py_hook = hooks_dir / "pre_gen_project.py"
        sh_hook = hooks_dir / "pre_gen_project.sh"
        backup = hooks_dir / "pre_gen_project.py~"
        py_hook.write_text("print('py')\n", encoding="utf-8")
        sh_hook.write_text("#!/bin/sh\necho sh\n", encoding="utf-8")
        backup.write_text("ignored\n", encoding="utf-8")

        found = hooks.find_hook("pre_gen_project", hooks_dir=str(hooks_dir))
        assert isinstance(found, list)
        assert set(found) == {str(py_hook.resolve()), str(sh_hook.resolve())}
        assert hooks.find_hook("post_gen_project", hooks_dir=str(hooks_dir)) is None
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
