"""Small tests for how ``kaji issue edit`` reads the ``gh`` arguments (Issue #719).

The rules follow the option parser of ``gh`` (cobra and pflag). What happens with the body is
covered by ``tests/test_issue_edit_cli.py``.
"""

from __future__ import annotations

import pytest

from kaji_harness.commands.issue_edit import (
    EditOptions,
    _choose_delivery,
    _is_blank,
    _with_value,
    parse_edit_options,
)

pytestmark = pytest.mark.small


def _parse(*args: str) -> EditOptions:
    options = parse_edit_options(["edit", "1", *args])
    assert options is not None
    return options


def _body_file(options: EditOptions) -> str | None:
    return None if options.body_file is None else options.body_file.value


class TestBodyOptions:
    @pytest.mark.parametrize(
        ("args", "value"),
        [
            (["--body", "X"], "X"),
            (["--body=X"], "X"),
            (["-b", "X"], "X"),
            (["-bX"], "X"),
            (["-b=X"], "X"),
            (["--body", ""], ""),
            (["--body="], ""),
            (["-b", ""], ""),
            (["--body", "-x"], "-x"),
            (["--body", "--title"], "--title"),
            (["--body", "--"], "--"),
            (["--body=a=b"], "a=b"),
            (["-b=="], "="),
            # pflag reads the "=" as the value here.
            (["-b="], "="),
        ],
    )
    def test_body(self, args: list[str], value: str) -> None:
        assert _parse(*args) == EditOptions(body=value)

    @pytest.mark.parametrize(
        ("args", "rewritten"),
        [
            (["--body-file", "X"], ["--body-file", "NEW"]),
            (["--body-file=X"], ["--body-file=NEW"]),
            (["-F", "X"], ["-F", "NEW"]),
            (["-FX"], ["-FNEW"]),
            (["-F=X"], ["-F=NEW"]),
        ],
    )
    def test_body_file(self, args: list[str], rewritten: list[str]) -> None:
        full = ["edit", "1", *args, "--repo", "o/r"]
        options = parse_edit_options(full)
        assert options is not None and options.body_file is not None
        assert (options.body, options.body_file.value) == (None, "X")
        assert _with_value(full, options.body_file, "NEW") == [
            *("edit", "1"),
            *rewritten,
            *("--repo", "o/r"),
        ]

    @pytest.mark.parametrize(
        "args",
        [
            [],
            ["--title", "--body"],
            ["-t", "--body", "--add-label", "-b"],
            ["--add-blocked-by", "--body-file", "--attach=--body"],
            ["--title", "x", "--", "--body", ""],
            ["--body-file", ""],
            ["--body-file="],
            ["-F", ""],
            ["-", "", "body", "b"],
            ["-tb", "-mF", "-Rb"],
        ],
    )
    def test_other_arguments_are_not_a_body(self, args: list[str]) -> None:
        options = _parse(*args)
        assert (options.body, options.body_file) == (None, None)

    def test_the_last_value_wins(self) -> None:
        assert _parse("--body", "x", "-b", "").body == ""
        assert _parse("-b", "", "--body=x").body == "x"
        assert _body_file(_parse("--body-file", "a", "-Fb")) == "b"
        assert _body_file(_parse("-F", "a", "--body-file=")) is None
        assert _body_file(_parse("--body-file=", "-F", "a")) == "a"

    def test_both_options(self) -> None:
        options = _parse("--body", "", "-F", "a")
        assert (options.body, _body_file(options)) == ("", "a")

    @pytest.mark.parametrize("args", [["--attach", "a.png"], ["--attach=a.png#alt"]])
    def test_attach(self, args: list[str]) -> None:
        assert _parse(*args, "-F", "a").has_attach
        assert not _parse("-F", "a", "--title", "--attach").has_attach

    @pytest.mark.parametrize(
        "args",
        [["--body"], ["-b"], ["--body", "", "--title"], ["---body", ""], ["--=x", "--body", ""]],
    )
    def test_malformed_arguments_are_left_to_gh(self, args: list[str]) -> None:
        assert parse_edit_options(["edit", "1", *args]) is None

    @pytest.mark.parametrize(
        "args", [["--new"], ["--new", "x"], ["--new=x"], ["-n"], ["-n", "x"], ["-n=b"]]
    )
    def test_body_after_an_unknown_option(self, args: list[str]) -> None:
        assert _parse(*args, "--body", "").body == ""

    def test_short_option_in_a_group(self) -> None:
        assert _parse("-nb", "").body == ""


class TestSubcommand:
    @pytest.mark.parametrize(
        "args",
        [
            ["edit", "1", "--body", ""],
            ["-R", "o/r", "edit", "1", "--body", ""],
            ["--repo", "edit", "edit", "1", "--body", ""],
            ["-Ro/r", "edit", "1", "--body", ""],
            ["--repo=o/r", "edit", "1", "--body", ""],
            ["--help", "edit", "1", "--body", ""],
            ["--body", "", "edit", "1"],
            ["--new", "x", "edit", "1", "--body", ""],
        ],
    )
    def test_edit_is_found_behind_options(self, args: list[str]) -> None:
        options = parse_edit_options(args)
        assert options is not None
        assert options.body == ""

    @pytest.mark.parametrize(
        "args",
        [
            [],
            ["comment", "1", "--body", ""],
            ["create", "--title", "edit", "--body", ""],
            ["-R", "edit", "comment", "1", "--body", ""],
            ["view", "edit"],
            ["--", "edit", "1", "--body", ""],
            ["-R", "edit"],
        ],
    )
    def test_other_subcommands(self, args: list[str]) -> None:
        assert parse_edit_options(args) is None


@pytest.mark.parametrize("text", ["", "\n", "\r\n", "\t", " ", "\u3000", " \n\u3000\r\n\t"])
def test_blank(text: str) -> None:
    assert _is_blank(text)


@pytest.mark.parametrize("text", [" x\n", "\n\u3000本文", "0", "\ufffd"])
def test_not_blank(text: str) -> None:
    assert not _is_blank(text)


@pytest.mark.parametrize(
    ("path", "is_regular", "has_attach", "expected"),
    [
        # The name of an open input wins over the file type and --attach.
        ("-", False, False, "stdin"),
        ("-", True, True, "stdin"),
        ("/dev/stdin", True, True, "stdin"),
        ("/dev/fd/63", False, True, "stdin"),
        ("/proc/self/fd/0", True, False, "stdin"),
        ("body.md", True, False, "same-path"),
        ("body.md", True, True, "same-path"),
        ("/dev/shm/body.md", True, True, "same-path"),
        # Only complete names count.
        ("/dev/fd/notes/3", True, True, "same-path"),
        ("/tmp/dev/stdin", True, True, "same-path"),
        ("/dev/stdin\n", True, True, "same-path"),
        ("in.pipe", False, False, "stdin"),
        ("in.pipe", False, True, "stored-file"),
        ("/dev/stdin.pipe", False, True, "stored-file"),
    ],
)
def test_delivery(path: str, is_regular: bool, has_attach: bool, expected: str) -> None:
    assert _choose_delivery(path, is_regular=is_regular, has_attach=has_attach) == expected
