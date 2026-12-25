"""Refuse an empty body in ``kaji issue edit`` before ``gh`` runs (Issue #719).

``gh issue edit`` treats an empty body as an instruction to clear the Issue. A failed step in a
skill also leaves an empty file or an empty pipe, so kaji checks the body first.

The check reads the arguments that ``gh`` really receives, with the rules of its option parser
(cobra finds the subcommand, pflag reads the options). ``argparse`` is not used because it takes
some values that start with ``-`` for options.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import select
import stat
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Literal

from .exit_codes import EXIT_INVALID_INPUT, EXIT_RUNTIME_ERROR
from .pr import _run_gh

#: Options of ``gh issue edit`` that take a value (gh v2.100.0 and v2.108.0). An option that is
#: not listed is read as one without a value, so the value of a future option can hide a body
#: option when it is spelled like an option in this list.
_VALUE_OPTIONS = frozenset(
    {
        "add-assignee",
        "add-blocked-by",
        "add-blocking",
        "add-label",
        "add-project",
        "add-sub-issue",
        "attach",
        "body",
        "body-file",
        "milestone",
        "parent",
        "remove-assignee",
        "remove-blocked-by",
        "remove-blocking",
        "remove-label",
        "remove-project",
        "remove-sub-issue",
        "repo",
        "title",
        "type",
    }
)
_SHORT_OPTIONS = {"b": "body", "F": "body-file", "m": "milestone", "R": "repo", "t": "title"}

#: Names of an input that is already open. They can often be read only once.
_OPEN_INPUT_RE = re.compile(r"-|/dev/stdin|/dev/fd/[0-9]+|/proc/self/fd/[0-9]+")

_READ_SIZE = 65_536

_Delivery = Literal["same-path", "stdin", "stored-file"]

_EMPTY_BODY_ERROR = (
    "Error: 'kaji issue edit' refused an empty body (empty or whitespace only). "
    "The Issue was not updated.\n"
    "Fetch the current Issue body again and redo the edit. "
    "To clear the body on purpose, use 'gh issue edit' directly.\n"
)


class _MalformedOptionError(ValueError):
    """The option parser of ``gh`` rejects the arguments."""


@dataclass(frozen=True)
class _Option:
    """One option with a value.

    Attributes:
        name: Long name without the dashes.
        value: Value of the option.
        index: Position of the argument that holds the value.
        prefix: Text before the value in that argument (``--body-file=`` or ``-F``).
    """

    name: str
    value: str
    index: int
    prefix: str = ""


@dataclass(frozen=True)
class EditOptions:
    """Options of ``gh issue edit`` that decide how the body is handled.

    Attributes:
        body: Value of ``--body``, or None without the option.
        body_file: ``--body-file``, or None without the option or with an empty value, which
            ``gh`` also treats as not given.
        has_attach: Whether ``--attach`` is given.
    """

    body: str | None = None
    body_file: _Option | None = None
    has_attach: bool = False


def parse_edit_options(args: list[str]) -> EditOptions | None:
    """Read the body options of ``gh issue edit``.

    Args:
        args: The arguments that ``gh issue`` receives.

    Returns:
        The options, or None when the subcommand is not ``edit`` or ``gh`` rejects the options.
    """
    edit_index = _find_subcommand(args)
    if edit_index is None or args[edit_index] != "edit":
        return None
    options = EditOptions()
    try:
        for option in _iter_value_options(args, skip=edit_index):
            if option.name == "body":
                options = replace(options, body=option.value)
            elif option.name == "body-file":
                options = replace(options, body_file=option if option.value else None)
            elif option.name == "attach":
                options = replace(options, has_attach=True)
    except _MalformedOptionError:
        return None
    return options


def _find_subcommand(args: list[str]) -> int | None:
    """Return the position of the subcommand, found like ``stripFlags`` of cobra.

    Before the subcommand, cobra takes every option for one with a value, except ``--help``.
    """
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            return None
        if arg and not arg.startswith("-"):
            return index
        separate_value = (arg.startswith("--") or len(arg) == 2) and "=" not in arg
        index += 2 if separate_value and arg != "--help" else 1
    return None


def _iter_value_options(args: list[str], *, skip: int) -> Iterator[_Option]:
    """Yield the options with a value, read like ``parseArgs`` of pflag.

    Args:
        args: The arguments that ``gh issue`` receives.
        skip: Position of the subcommand, which cobra removes before pflag reads the rest.

    Raises:
        _MalformedOptionError: If an option has a bad syntax or lacks its value.
    """
    rest = iter([(index, arg) for index, arg in enumerate(args) if index != skip])
    for index, arg in rest:
        if arg == "--":
            return
        if not arg.startswith("-") or arg == "-":
            continue
        if arg.startswith("--"):
            option = _read_long_option(arg, index, rest)
        else:
            option = _read_short_options(arg, index, rest)
        if option is not None:
            yield option


def _read_long_option(arg: str, index: int, rest: Iterator[tuple[int, str]]) -> _Option | None:
    """Read ``--name value`` or ``--name=value``; return None for an option without a value."""
    if arg[2] in "-=":
        raise _MalformedOptionError(arg)
    name, equals, value = arg[2:].partition("=")
    if name not in _VALUE_OPTIONS:
        return None
    if equals:
        return _Option(name, value, index, f"--{name}=")
    return _next_argument_as_value(name, rest)


def _read_short_options(arg: str, index: int, rest: Iterator[tuple[int, str]]) -> _Option | None:
    """Read ``-x value``, ``-xvalue`` or ``-x=value``, also after letters without a value."""
    for position in range(1, len(arg)):
        name = _SHORT_OPTIONS.get(arg[position])
        # pflag reads "-b=" as the value "=", so "=" is a separator only before a value.
        has_equals = arg[position + 1 : position + 2] == "=" and len(arg) > position + 2
        if name is None:
            if has_equals:
                return None
            continue
        start = position + (2 if has_equals else 1)
        if start < len(arg):
            return _Option(name, arg[start:], index, arg[:start])
        return _next_argument_as_value(name, rest)
    return None


def _next_argument_as_value(name: str, rest: Iterator[tuple[int, str]]) -> _Option:
    """Take the next argument as the value, whatever it looks like."""
    following = next(rest, None)
    if following is None:
        raise _MalformedOptionError(name)
    return _Option(name, following[1], following[0])


def run_issue_edit(args: list[str], options: EditOptions) -> int:
    """Run ``gh issue edit`` unless the given body is empty.

    Args:
        args: The arguments that ``gh issue`` receives.
        options: The result of :func:`parse_edit_options` for ``args``.

    Returns:
        The exit code: the one of ``gh``, 2 for an empty or unreadable body, or 3 when kaji
        cannot store the body for ``gh``.
    """
    # gh rejects --body together with --body-file, so nothing is read for that error.
    if options.body is not None and options.body_file is None:
        if _is_blank(options.body):
            sys.stderr.write(_EMPTY_BODY_ERROR)
            return EXIT_INVALID_INPUT
    elif options.body is None and options.body_file is not None:
        return _run_with_body_file(args, options.body_file, has_attach=options.has_attach)
    return _run_gh("issue", args)


def _run_with_body_file(args: list[str], option: _Option, *, has_attach: bool) -> int:
    """Check the content of ``--body-file`` and pass the same content to ``gh``."""
    path = option.value
    try:
        content, is_regular = _read_body_file(path)
    except OSError as exc:
        sys.stderr.write(
            f"Error: cannot read --body-file {path!r}: {exc}\nThe Issue was not updated.\n"
        )
        return EXIT_INVALID_INPUT
    # Undecodable bytes become U+FFFD, which is not whitespace.
    if _is_blank(content.decode("utf-8", errors="replace")):
        sys.stderr.write(_EMPTY_BODY_ERROR)
        return EXIT_INVALID_INPUT

    delivery = _choose_delivery(path, is_regular=is_regular, has_attach=has_attach)
    if delivery == "same-path":
        return _run_gh("issue", args)
    if delivery == "stdin":
        return _run_gh("issue", _with_value(args, option, "-"), stdin_data=content)
    try:
        with tempfile.TemporaryDirectory(
            prefix="kaji-issue-edit-", ignore_cleanup_errors=True
        ) as tmp_dir:
            stored = _store_with_base_dir(tmp_dir, path, content)
            # _run_gh reports its own OSError, so the handler below only sees a failed store.
            return _run_gh("issue", _with_value(args, option, stored))
    except OSError as exc:
        sys.stderr.write(
            f"Error: cannot store the body in a temporary directory: {exc}\n"
            "The Issue was not updated.\n"
        )
        return EXIT_RUNTIME_ERROR


def _choose_delivery(path: str, *, is_regular: bool, has_attach: bool) -> _Delivery:
    """Choose how ``gh`` gets a body that kaji has already read from ``path``.

    A regular file stays as it is, because ``gh`` resolves attachment references from the
    directory of the path. Any other input may be readable only once, so ``gh`` gets the content
    that kaji read: from the standard input, or from a stored file when ``--attach`` needs the
    directory.
    """
    if _OPEN_INPUT_RE.fullmatch(path):
        return "stdin"
    if is_regular:
        return "same-path"
    return "stored-file" if has_attach else "stdin"


def _is_blank(text: str) -> bool:
    return not text.strip()


def _with_value(args: list[str], option: _Option, value: str) -> list[str]:
    """Return ``args`` with another value for ``option``."""
    return [*args[: option.index], f"{option.prefix}{value}", *args[option.index + 1 :]]


def _read_body_file(path: str) -> tuple[bytes, bool]:
    """Return the content, and whether ``path`` is a regular file."""
    # File descriptor 0 instead of sys.stdin, which is None when the input is closed.
    with open(0 if path == "-" else path, "rb", buffering=0, closefd=path != "-") as stream:
        is_regular = stat.S_ISREG(os.fstat(stream.fileno()).st_mode)
        return _read_to_end(stream), is_regular


def _read_to_end(stream: io.FileIO) -> bytes:
    """Read until EOF, also when the input is non-blocking.

    A plain ``read()`` of a non-blocking input stops at the first pause of the writer. The input
    is not switched to blocking, because other processes that hold it share that setting.
    """
    content = bytearray()
    while (chunk := stream.read(_READ_SIZE)) != b"":
        if chunk is None:
            select.select([stream], [], [])
        else:
            content += chunk
    return bytes(content)


def _store_with_base_dir(tmp_dir: str, original: str, content: bytes) -> str:
    """Store the body and return a path that keeps the base directory of ``original``.

    ``gh`` opens the path as it is, and the OS follows the symbolic link before it applies
    ``..``. For the base directory of attachment references, ``gh`` cancels ``..`` in the text
    of the path. The returned path uses the difference, so nothing is written next to
    ``original``::

        tmp/link -> tmp/root/d/d/...   (as many "d" as the path of link has components)
        returned:   tmp/link/../../../shared/notes/body.md
        opened:     tmp/root/shared/notes/body.md
        base:       /shared/notes

    Args:
        tmp_dir: An empty directory for the stored files.
        original: The path given by the user.
        content: The body.

    Raises:
        OSError: If the files cannot be written.
    """
    top = os.path.realpath(tmp_dir)
    root = f"{top}/root"
    link = f"{top}/link"
    depth = len([part for part in link.split("/") if part])
    link_target = root + "/d" * depth
    os.makedirs(link_target)
    os.symlink(link_target, link)

    absolute = os.path.join(_working_directory(), original)
    base_dir = os.path.normpath(os.path.dirname(absolute)).strip("/")
    stored = "/".join(part for part in (base_dir, "body.md") if part)
    os.makedirs(os.path.dirname(f"{root}/{stored}"), exist_ok=True)
    with open(f"{root}/{stored}", "wb") as stream:
        stream.write(content)
    return f"{link}{'/..' * depth}/{stored}"


def _working_directory() -> str:
    """Return the working directory as Go's ``os.Getwd`` spells it.

    ``gh`` compares absolute paths of attachments as text, so the spelling must match.
    """
    pwd = os.environ.get("PWD", "")
    if pwd.startswith("/"):
        with contextlib.suppress(OSError):
            if os.path.samefile(pwd, "."):
                return pwd
    return os.getcwd()
