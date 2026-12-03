from unittest.mock import patch

import click
from click.testing import CliRunner

from cookiecutter.prompt import read_user_choice


def test_read_user_choice_cli_runner_omits_duplicate_click_choices() -> None:
    options = ["MIT", "Apache-2.0", "BSD-3-Clause"]

    @click.command()
    def _cmd() -> None:
        selected = read_user_choice("open_source_license", options)
        click.echo(f"SELECTED={selected}")

    runner = CliRunner()
    res_default = runner.invoke(_cmd, input="\n")
    assert res_default.exit_code == 0
    assert "SELECTED=MIT" in res_default.output
    assert "(1, 2, 3)" not in res_default.output

    res_second = runner.invoke(_cmd, input="2\n")
    assert res_second.exit_code == 0
    assert "SELECTED=Apache-2.0" in res_second.output


def test_read_user_choice_forwards_show_choices_false_to_click_prompt() -> None:
    options = ["postgres", "sqlite"]
    with patch("cookiecutter.prompt.click.prompt", return_value="2") as mock_prompt:
        chosen = read_user_choice("database_engine", options)
    assert chosen == "sqlite"
    assert mock_prompt.call_count == 1
    _, kwargs = mock_prompt.call_args
    assert kwargs.get("show_choices") is False
    assert kwargs.get("default") == "1"
