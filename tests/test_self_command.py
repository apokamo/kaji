"""Small tests: argv that launches the running kaji as a child (Issue #590)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import kaji_harness
from kaji_harness.errors import HarnessError
from kaji_harness.self_command import (
    KAJI_CLI_BOOTSTRAP,
    SelfCommandError,
    kaji_argv,
    kaji_command_prefix,
    kaji_import_root,
)

pytestmark = pytest.mark.small

CHECKOUT = Path(__file__).resolve().parents[1]


def test_import_root_is_the_checkout_under_test() -> None:
    assert kaji_import_root() == CHECKOUT
    assert kaji_import_root() == Path(kaji_harness.__file__).resolve().parent.parent


def test_prefix_uses_running_python_and_import_root() -> None:
    assert kaji_command_prefix() == [
        sys.executable,
        "-P",
        "-c",
        KAJI_CLI_BOOTSTRAP,
        str(CHECKOUT),
    ]


def test_bootstrap_is_a_constant_without_embedded_values() -> None:
    assert KAJI_CLI_BOOTSTRAP == (
        "import sys; sys.path.insert(0, sys.argv.pop(1)); "
        "from kaji_harness.cli_main import main; sys.exit(main())"
    )


def test_argv_appends_subcommand_in_order() -> None:
    prefix = kaji_command_prefix()
    argv = kaji_argv(prefix, "run", ".kaji/wf/official/dev.yaml", "101", "--quiet")
    assert argv == [*prefix, "run", ".kaji/wf/official/dev.yaml", "101", "--quiet"]
    assert "kaji" not in argv
    assert argv[0] == sys.executable


@pytest.mark.parametrize("executable", ["", None])
def test_unknown_executable_raises(monkeypatch: pytest.MonkeyPatch, executable: str | None) -> None:
    monkeypatch.setattr(sys, "executable", executable)
    with pytest.raises(SelfCommandError, match="sys.executable is empty"):
        kaji_command_prefix()


def test_error_is_a_harness_error() -> None:
    assert issubclass(SelfCommandError, HarnessError)
