"""``kaji pr`` 全経路 + gh CLI 転送層（集約。#283 R1 決定 D1 で cli_main.py から分割）。"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys

from ..errors import ConfigLoadError, ConfigNotFoundError
from ..gh import GhCall, GhTimeoutError, run_gh
from ..providers import get_provider
from ..providers.github import build_kaji_review_marker
from .config import _load_config_for_dispatch
from .exit_codes import EXIT_INVALID_INPUT, EXIT_OK, EXIT_RUNTIME_ERROR
from .output import _read_body_arg
from .pr_review_thread import (
    GitHubGraphQLRequestError,
    ReviewThreadError,
    ReviewThreadNotFound,
    resolve_review_thread_for_comment,
)

_FORGE_METHOD_FLAGS = {"--merge", "--squash", "--rebase"}


def _user_specified_repo(args: list[str]) -> bool:
    """argv 内に user 指定の ``--repo`` / ``-R`` 系トークンが含まれるかを返す。

    pflag (gh の flag parser) が受理する以下 5 形式を検出する:

    - 独立トークン long:  ``--repo owner/name``
    - 独立トークン short: ``-R owner/name``
    - インライン long:    ``--repo=owner/name``
    - インライン short=:  ``-R=owner/name``
    - 短縮連結:           ``-Rowner/name``
    """
    for a in args:
        if a in ("--repo", "-R"):
            return True
        if a.startswith("--repo="):
            return True
        if a.startswith("-R") and len(a) > 2:
            return True
    return False


def _forward_to_gh(group: str, raw_args: list[str], *, repo: str | None = None) -> int:
    """`gh <group> ...` に引数を転送する wrapper。

    引数の整え方は :func:`_prepare_gh_args`、実行は :func:`_run_gh` を参照。
    """
    return _run_gh(group, _prepare_gh_args(group, raw_args, repo=repo))


def _prepare_gh_args(group: str, raw_args: list[str], *, repo: str | None = None) -> list[str]:
    """`gh <group>` に実際に渡す引数を返す。

    `pr merge` の method flag は露出せず常に `--merge` (= no-ff) 固定で渡す。
    詳細: ``docs/guides/git-commit-flow.md``。

    `argparse.REMAINDER` は先頭の `--` を残したり残さなかったりするため、
    user 入力の意味を変えないよう先頭の単独 `--` のみを除去する。

    Phase 3-c rev #3（review #3 反映）:

    - ``repo`` が指定されると ``--repo <owner/name>`` を末尾に強制注入する
      （既に user が ``--repo`` を渡している場合は user 値を尊重し触らない）
    - 用途: ``provider.type='github'`` の `[provider.github] repo` を
      尊重し、worktree の git remote / fork による silent な書き先誤りを防ぐ
    """
    args = list(raw_args)
    if args and args[0] == "--":
        args = args[1:]

    if group == "pr" and args and args[0] == "merge":
        # method flag を除去し、常に --merge (= no-ff 相当) を強制する
        # ``docs/guides/git-commit-flow.md`` の merge 規約に従う
        head = [args[0]]
        rest = [a for a in args[1:] if a not in _FORGE_METHOD_FLAGS]
        args = head + rest + ["--merge"]

    if repo and not _user_specified_repo(args):
        # gh は --repo を sub の前後どちらでも受理する。末尾追加で副作用最小
        args = [*args, "--repo", repo]
    return args


def _run_gh(group: str, args: list[str], *, stdin_data: bytes | None = None) -> int:
    """`gh <group> <args>` を実行し、終了コードを返す。

    Args:
        group: ``gh`` の command group（``issue`` / ``pr``）。
        args: 整え終えた引数。変更せずに渡す。
        stdin_data: 標準入力に渡す内容。None なら kaji の標準入力をそのまま引き継ぐ。
    """
    if not shutil.which("gh"):
        print(
            "Error: 'gh' CLI not found in PATH. "
            "Install GitHub CLI to use 'kaji issue' / 'kaji pr'.",
            file=sys.stderr,
        )
        return EXIT_RUNTIME_ERROR

    try:
        if stdin_data is None:
            result = run_gh([group, *args], call=GhCall.FORWARD, check=False)
        else:
            result = run_gh([group, *args], call=GhCall.FORWARD, check=False, input=stdin_data)
    except OSError as exc:
        print(f"Error: failed to invoke 'gh': {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR
    except GhTimeoutError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR
    return result.returncode


_PR_BUILTIN_SUBCOMMANDS = {"review-comments", "reviews", "reply-to-comment", "resolve-thread"}


def _is_ascii_decimal(s: str) -> bool:
    """True iff ``s`` is a non-empty ASCII decimal string.

    ``str.isdigit()`` accepts Unicode digit characters (e.g. ``"１２３"``),
    which would silently produce a malformed REST API path. GitHub
    PR / comment IDs are always ASCII decimals, so reject anything else.
    """
    return bool(s) and s.isascii() and s.isdigit()


_GH_MISSING_GUIDANCE = (
    "Error: 'gh' CLI not found in PATH. "
    "Install GitHub CLI to use 'kaji pr review-comments' / 'reviews' / "
    "'reply-to-comment' / 'resolve-thread' / 'review-poll' (Phase 2).\n"
)

_JQ_MISSING_GUIDANCE = (
    "Error: 'jq' command not found in PATH. "
    "'kaji pr reviews' / 'review-comments' apply --jq with the external 'jq' command.\n"
    "Install jq (https://jqlang.org/download/), or use --json alone, which does not need jq.\n"
)

# 外部 jq の式エラー（構文・実行時）。修正前の gh 内蔵 jq のエラーと同じ 1 を返す
_EXIT_JQ_ERROR = 1


def _detect_repo(*, override: str | None = None) -> str | None:
    """Return repository in `owner/name` form.

    Phase 3-c rev #3 で ``override`` を追加（review #3 反映）:

    - ``override`` が non-empty → そのまま採用（``[provider.github] repo`` 由来）
    - 不在 → ``gh repo view`` で current repo を auto-detect する legacy 経路
    """
    if override:
        return override
    try:
        result = run_gh(
            ["repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
            call=GhCall.READ,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    except GhTimeoutError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return None
    if result.returncode != 0:
        return None
    repo = result.stdout.strip()
    return repo or None


def _forward_pr_review_comments(
    pr_id: str,
    *,
    json_fields: list[str] | None,
    jq_expr: str | None,
    repo_override: str | None = None,
) -> int:
    """Forward to ``gh api repos/<repo>/pulls/<N>/comments``."""
    return _forward_pr_api_list(
        pr_id,
        path_suffix="comments",
        json_fields=json_fields,
        jq_expr=jq_expr,
        repo_override=repo_override,
    )


def _forward_pr_reviews(
    pr_id: str,
    *,
    json_fields: list[str] | None,
    jq_expr: str | None,
    repo_override: str | None = None,
) -> int:
    """Forward to ``gh api repos/<repo>/pulls/<N>/reviews``."""
    return _forward_pr_api_list(
        pr_id,
        path_suffix="reviews",
        json_fields=json_fields,
        jq_expr=jq_expr,
        repo_override=repo_override,
    )


def _forward_pr_api_list(
    pr_id: str,
    *,
    path_suffix: str,
    json_fields: list[str] | None,
    jq_expr: str | None,
    repo_override: str | None = None,
) -> int:
    if not _is_ascii_decimal(pr_id):
        sys.stderr.write(f"Error: PR_ID must be ASCII decimal, got: {pr_id}\n")
        return EXIT_INVALID_INPUT
    if shutil.which("gh") is None:
        sys.stderr.write(_GH_MISSING_GUIDANCE)
        return EXIT_RUNTIME_ERROR
    repo = _detect_repo(override=repo_override)
    if repo is None:
        sys.stderr.write(
            "Error: failed to detect current repository.\n"
            "Run 'gh repo view --json nameWithOwner' in a checked-out repo first.\n"
        )
        return EXIT_RUNTIME_ERROR
    if jq_expr is not None and shutil.which("jq") is None:
        # 空文字の --jq も明示指定として扱い、gh を呼ぶ前に止める
        sys.stderr.write(_JQ_MISSING_GUIDANCE)
        return EXIT_RUNTIME_ERROR
    # 一覧 API は既定 30 件/ページ。--paginate --slurp で全ページを取り、1 つの配列に平坦化する。
    # gh は --slurp と --jq を併用できないため、--jq は平坦化後の配列全体に外部 jq で適用する
    # （ページごとに適用すると length / sort_by / last などの集約が壊れる）。
    path = f"repos/{repo}/pulls/{pr_id}/{path_suffix}"
    try:
        proc = run_gh(
            ["api", "--paginate", "--slurp", path],
            call=GhCall.READ,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        sys.stderr.write(f"Error: failed to invoke 'gh': {exc}\n")
        return EXIT_RUNTIME_ERROR
    except GhTimeoutError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_RUNTIME_ERROR
    if proc.returncode != 0:
        # 途中ページの失敗を含む。一部の結果を出さないよう stdout は捨てる
        return proc.returncode
    try:
        items = _flatten_api_pages(proc.stdout)
        if json_fields:
            items = _project_fields(items, json_fields)
    except ValueError as exc:
        sys.stderr.write(f"Error: unexpected response from 'gh api {path}': {exc}\n")
        return EXIT_RUNTIME_ERROR
    payload = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    if not jq_expr:
        # --jq なし、または空の --jq（jq の存在は確認済み。修正前と同じく式の評価を省略する）
        _write_stdout_utf8(payload + "\n")
        return EXIT_OK
    try:
        # 先頭の空白は、式が "-" で始まっても jq のオプションと解釈させないため（jq の意味は変わらない）。
        # -c（-r なし）で値ごとに 1 行を受け取り、gh 内蔵 jq と同じ形に整形し直す
        jq_proc = subprocess.run(
            ["jq", "-c", f" {jq_expr}"],
            input=payload,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        sys.stderr.write(f"Error: failed to invoke 'jq': {exc}\n")
        return EXIT_RUNTIME_ERROR
    if jq_proc.returncode != 0:
        # jq の stderr は端末へ流れる。jq の終了コード（3 / 5）は kaji の終了コードと衝突するため 1 に写す
        return _EXIT_JQ_ERROR
    _write_stdout_utf8(_format_jq_lines(jq_proc.stdout))
    return EXIT_OK


def _write_stdout_utf8(text: str) -> None:
    """``text`` を Python の stdout エンコーディングに依らず UTF-8 のバイト列で書く。

    修正前は ``gh`` の標準出力（UTF-8）をそのまま流していたため、パイプ・ファイルへの出力は
    ``PYTHONIOENCODING`` やロケールに関係なく UTF-8 だった。その互換性を保つ。
    バイナリ層を持たない差し替え済みの stdout（``io.StringIO`` など）にはテキストのまま書く。

    Args:
        text: 書き出す文字列。
    """
    sys.stdout.flush()
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        sys.stdout.write(text)
        sys.stdout.flush()
        return
    buffer.write(text.encode("utf-8"))
    buffer.flush()


def _flatten_api_pages(stdout: str) -> list[object]:
    """``gh api --paginate --slurp`` の出力（ページの配列）を 1 つの配列に平坦化する。

    Args:
        stdout: ``gh`` の標準出力。``[[page1...], [page2...]]`` の形を期待する。

    Returns:
        全ページの要素を順に連結した配列。

    Raises:
        ValueError: JSON でない、外側が配列でない、またはページが配列でない場合。
    """
    try:
        pages = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON ({exc.msg})") from exc
    if not isinstance(pages, list):
        raise ValueError(f"expected a list of pages, got {type(pages).__name__}")
    items: list[object] = []
    for page in pages:
        if not isinstance(page, list):
            raise ValueError(f"expected each page to be a list, got {type(page).__name__}")
        items.extend(page)
    return items


def _project_fields(items: list[object], fields: list[str]) -> list[object]:
    """各要素をトップレベルの ``fields`` に絞る（修正前の jq ``[.[] | {f: .f}]`` と同じ形）。

    Args:
        items: 平坦化した一覧 API の要素。
        fields: 残すトップレベルのキー名。要素に無いキーは ``None`` にする。

    Returns:
        各要素を ``fields`` のキーだけにした辞書の配列。

    Raises:
        ValueError: 要素がオブジェクトでない場合。
    """
    projected: list[object] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"expected each item to be an object, got {type(item).__name__}")
        projected.append({field: item.get(field) for field in fields})
    return projected


def _format_jq_lines(stdout: str) -> str:
    """``jq -c`` の出力を ``gh api --jq`` と同じ形式に整形する。

    ``jq -c`` は値ごとに 1 行を出し、文字列内の改行は ``\\n`` にエスケープされるため、
    行で区切っても値の境界は崩れない。

    - JSON 文字列 → デコードした文字列をそのまま（文字列内の改行も保持）
    - ``null`` → 空行
    - それ以外 → ``jq -c`` の 1 行 JSON をそのまま
    - 各結果の後に改行を 1 つ付ける。結果が 0 件なら空文字列

    Args:
        stdout: ``jq -c`` の標準出力。

    Returns:
        整形した標準出力の全文。
    """
    lines = stdout.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    formatted: list[str] = []
    for line in lines:
        if line.startswith('"'):
            formatted.append(json.loads(line))
        elif line == "null":
            formatted.append("")
        else:
            formatted.append(line)
    return "".join(f"{value}\n" for value in formatted)


_JSON_FIELD_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _parse_json_field(raw: str) -> str | None:
    """``--json`` の項目名 1 つを解釈し、トップレベルのキー名を返す。

    修正前に jq の ``{f: .f}`` として受け付けた名前だけを受け付ける。

    Args:
        raw: カンマで区切り、前後の空白を除いた項目名。

    Returns:
        jq の識別子ならその名前、二重引用符の JSON 文字列リテラルならデコードした名前。
        どちらでもなければ ``None``。
    """
    if _JSON_FIELD_IDENTIFIER.fullmatch(raw):
        return raw
    if raw.startswith('"'):
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if isinstance(decoded, str):
            return decoded
    return None


def _forward_pr_reply_to_comment(
    pr_id: str,
    *,
    comment_id: str,
    body: str,
    repo_override: str | None = None,
) -> int:
    """POST a reply to a PR review comment."""
    if not _is_ascii_decimal(pr_id):
        sys.stderr.write(f"Error: PR_ID must be ASCII decimal, got: {pr_id}\n")
        return EXIT_INVALID_INPUT
    if not _is_ascii_decimal(comment_id):
        sys.stderr.write(f"Error: --to COMMENT_ID must be ASCII decimal, got: {comment_id}\n")
        return EXIT_INVALID_INPUT
    if shutil.which("gh") is None:
        sys.stderr.write(_GH_MISSING_GUIDANCE)
        return EXIT_RUNTIME_ERROR
    repo = _detect_repo(override=repo_override)
    if repo is None:
        sys.stderr.write(
            "Error: failed to detect current repository.\n"
            "Run 'gh repo view --json nameWithOwner' in a checked-out repo first.\n"
        )
        return EXIT_RUNTIME_ERROR
    args = [
        "api",
        "--method",
        "POST",
        f"repos/{repo}/pulls/{pr_id}/comments/{comment_id}/replies",
        "-f",
        f"body={body}",
    ]
    try:
        return run_gh(args, call=GhCall.FORWARD, check=False).returncode
    except OSError as exc:
        sys.stderr.write(f"Error: failed to invoke 'gh': {exc}\n")
        return EXIT_RUNTIME_ERROR
    except GhTimeoutError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_RUNTIME_ERROR


def _forward_pr_resolve_thread(
    pr_id: str,
    *,
    comment_id: str,
    repo_override: str | None = None,
) -> int:
    """Resolve the review thread that contains inline review comment ``comment_id``.

    成功時（解決した / 解決済みだった）は stdout に JSON 1 行を書いて rc=0。
    コメントが PR のどのスレッドにも無い場合は rc=2、gh 不在・API 失敗・応答不正・
    権限不足・mutation 不成立は rc=3（Issue #528 設計書 § 出力）。
    """
    if not _is_ascii_decimal(pr_id):
        sys.stderr.write(f"Error: PR_ID must be ASCII decimal, got: {pr_id}\n")
        return EXIT_INVALID_INPUT
    if not _is_ascii_decimal(comment_id):
        sys.stderr.write(f"Error: --comment COMMENT_ID must be ASCII decimal, got: {comment_id}\n")
        return EXIT_INVALID_INPUT
    if shutil.which("gh") is None:
        sys.stderr.write(_GH_MISSING_GUIDANCE)
        return EXIT_RUNTIME_ERROR
    repo = _detect_repo(override=repo_override)
    if repo is None:
        sys.stderr.write(
            "Error: failed to detect current repository.\n"
            "Run 'gh repo view --json nameWithOwner' in a checked-out repo first.\n"
        )
        return EXIT_RUNTIME_ERROR
    try:
        outcome = resolve_review_thread_for_comment(repo, pr_id, comment_id)
    except ReviewThreadNotFound as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_INPUT
    except GitHubGraphQLRequestError as exc:
        if exc.gh_stderr:
            sys.stderr.write(
                exc.gh_stderr if exc.gh_stderr.endswith("\n") else f"{exc.gh_stderr}\n"
            )
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_RUNTIME_ERROR
    except ReviewThreadError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_RUNTIME_ERROR
    sys.stdout.write(json.dumps(outcome.to_json_dict()) + "\n")
    return EXIT_OK


def _run_pr_review_poll(rest: list[str]) -> int:
    """Run the review-poll workflow helper through the installed kaji package."""
    p = argparse.ArgumentParser(prog="kaji pr review-poll", add_help=True)
    p.parse_args(rest)

    from ..scripts import review_poll_entry

    return review_poll_entry.main([])


def _dispatch_pr_builtin(sub: str, rest: list[str], *, repo_override: str | None = None) -> int:
    """Parse ``rest`` with a sub-specific argparse and dispatch to the handler.

    ``gh api`` 直叩き builtin（``review-comments`` / ``reviews`` /
    ``reply-to-comment`` / ``resolve-thread``）専用。これらは ``repo_override``（config の
    ``[provider.github] repo`` 由来）を尊重し、別 repo 運用を許す。
    review-poll は workflow 専用 step で repo を取らないため、``_handle_pr``
    側の独立分岐で処理し本関数には流さない（``_PR_BUILTIN_SUBCOMMANDS``
    からも除外済み）。

    ``--help`` / ``-h`` prints sub-specific usage. argparse's default exit
    code on invalid args is 2, matching ``EXIT_INVALID_INPUT``.
    """
    p = argparse.ArgumentParser(prog=f"kaji pr {sub}", add_help=True)
    p.add_argument("pr_id", type=str, help="PR number")
    if sub in {"review-comments", "reviews"}:
        p.add_argument(
            "--json",
            dest="json_fields",
            default=None,
            help="Comma-separated top-level field list; each item of the merged "
            "all-pages array is reduced to these fields (no jq required)",
        )
        p.add_argument(
            "--jq",
            "-q",
            dest="jq_expr",
            default=None,
            help="jq expression applied to the merged all-pages array (after --json "
            "projection) with the external 'jq' command, which must be installed",
        )
    elif sub == "reply-to-comment":
        p.add_argument("--to", dest="comment_id", required=True, type=str, help="Review comment ID")
        p.add_argument("--body", required=True, type=str, help="Reply body")
    elif sub == "resolve-thread":
        p.description = (
            "Resolve the GitHub review thread that contains the given inline review "
            "comment. Idempotent: an already-resolved thread succeeds without writing. "
            'Prints one JSON line: {"comment_id", "thread_id", "result": '
            '"resolved"|"already_resolved"}. Exit codes: 0 success, 2 invalid input or '
            "comment not found in the PR's review threads, 3 runtime error "
            "(gh missing, API failure, unexpected response, viewerCanResolve false)."
        )
        p.add_argument(
            "--comment",
            dest="comment_id",
            required=True,
            type=str,
            help="Inline review comment ID (REST id, as in 'kaji pr review-comments'); "
            "the thread root or any reply",
        )
    ns = p.parse_args(rest)
    raw_json = getattr(ns, "json_fields", None)
    fields: list[str] | None
    if raw_json is None:
        fields = None
    else:
        parts = [f.strip() for f in raw_json.split(",")]
        if not parts or any(not p_ for p_ in parts):
            sys.stderr.write(
                f"Error: --json must be a non-empty comma-separated list of "
                f"fields, got: {raw_json!r}\n"
            )
            return EXIT_INVALID_INPUT
        fields = []
        for part in parts:
            field = _parse_json_field(part)
            if field is None:
                sys.stderr.write(
                    f"Error: invalid --json field name: {part!r} "
                    "(use an identifier like 'id' or a double-quoted string like '\"user.login\"')\n"
                )
                return EXIT_INVALID_INPUT
            fields.append(field)
    if sub == "review-comments":
        return _forward_pr_review_comments(
            ns.pr_id, json_fields=fields, jq_expr=ns.jq_expr, repo_override=repo_override
        )
    if sub == "reviews":
        return _forward_pr_reviews(
            ns.pr_id, json_fields=fields, jq_expr=ns.jq_expr, repo_override=repo_override
        )
    if sub == "resolve-thread":
        return _forward_pr_resolve_thread(
            ns.pr_id, comment_id=ns.comment_id, repo_override=repo_override
        )
    return _forward_pr_reply_to_comment(
        ns.pr_id, comment_id=ns.comment_id, body=ns.body, repo_override=repo_override
    )


def _has_approve_flag(rest: list[str]) -> bool:
    """``rest`` 中に ``--approve`` / ``--approve=...`` / ``-a`` が含まれるかを pre-scan する。

    ``gh pr review`` の `-a` は ``--approve`` の正式 short alias（``gh pr review --help``）
    のため、long form と同じく self-PR fallback dispatcher へ振り分ける。
    ``--`` 以降は positional 扱いし無視する（``gh`` の慣習に合わせる）。
    """
    for tok in rest:
        if tok == "--":
            return False
        if tok == "--approve" or tok.startswith("--approve=") or tok == "-a":
            return True
    return False


def _has_request_changes_flag(rest: list[str]) -> bool:
    """``rest`` 中に ``--request-changes`` / ``--request-changes=...`` / ``-r`` が含まれるかを pre-scan する。

    ``gh pr review`` の ``-r`` は ``--request-changes`` の正式 short alias
    （``gh pr review --help``）。``--`` 以降は positional 扱いし無視する。
    ``_has_approve_flag`` と完全対称の構造。
    """
    for tok in rest:
        if tok == "--":
            return False
        if tok == "--request-changes" or tok.startswith("--request-changes=") or tok == "-r":
            return True
    return False


def _gh_capture_value(args: list[str]) -> str | None:
    """``gh <args>`` を ``capture_output=True`` で叩き、rc=0 なら stdout.strip() を返す。

    rc≠0 の場合は stderr を中継して ``None`` を返す（fail-loud。
    silent fallthrough を回避するため、呼出側で ``EXIT_RUNTIME_ERROR`` に
    昇格する責務を持つ）。
    """
    try:
        result: subprocess.CompletedProcess[str] = run_gh(
            args, call=GhCall.READ, capture_output=True, text=True, check=False
        )
    except OSError as exc:
        sys.stderr.write(f"Error: failed to invoke 'gh': {exc}\n")
        return None
    except GhTimeoutError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return None
    if result.returncode != 0:
        if result.stderr:
            sys.stderr.write(result.stderr)
        return None
    return result.stdout.strip()


def _gh_post_issue_comment_silent(*, repo: str, pr_id: str, body: str) -> int:
    """``gh api --method POST repos/<repo>/issues/<pr>/comments -f body=<body>``.

    ``gh api`` は POST response の JSON を stdout に書く既定挙動だが、
    本関数は ``capture_output=True`` で stdout を捨て、rc のみを返す
    （stdout contract は「空 + rc のみ」と定義する）。
    """
    args = [
        "api",
        "--method",
        "POST",
        f"repos/{repo}/issues/{pr_id}/comments",
        "-f",
        f"body={body}",
    ]
    try:
        result = run_gh(args, call=GhCall.WRITE, capture_output=True, text=True, check=False)
    except OSError as exc:
        sys.stderr.write(f"Error: failed to invoke 'gh': {exc}\n")
        return EXIT_RUNTIME_ERROR
    except GhTimeoutError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_RUNTIME_ERROR
    if result.returncode != 0:
        if result.stderr:
            sys.stderr.write(result.stderr)
        return EXIT_RUNTIME_ERROR
    return EXIT_OK


def _github_pr_review(rest: list[str], *, repo_override: str | None) -> int:
    """``kaji pr review <pr_id> --approve|--request-changes`` 専用 dispatcher（GitHub mode）。

    self-PR (PR author == authenticated user) では ``gh pr review --approve``
    / ``--request-changes`` が GitHub API ``Can not approve your own pull
    request`` / ``Can not request changes on your own pull request`` で 422
    拒否されるため、 ``<!-- kaji-review: state=APPROVED|CHANGES_REQUESTED -->``
    marker 付き comment を Issue comments API に投稿することで review シグナル
    を表現する。

    非 self-PR では従来通り ``gh pr review --approve|--request-changes`` を委譲する。
    """
    p = argparse.ArgumentParser(prog="kaji pr review", add_help=True)
    p.add_argument("pr_id", type=str, nargs="?", default=None)
    state_group = p.add_mutually_exclusive_group(required=True)
    state_group.add_argument("-a", "--approve", action="store_true")
    state_group.add_argument(
        "-r",
        "--request-changes",
        dest="request_changes",
        action="store_true",
    )
    p.add_argument("-b", "--body", default=None, type=str)
    p.add_argument("-F", "--body-file", dest="body_file", default=None, type=str)
    # `gh pr review` の inherited flag `-R/--repo` を吸収する。user 明示の
    # `--repo owner/name` は config 由来 `repo_override` より優先する。これを
    # unknown 扱いにすると self-PR fallback がスキップされ、`Can not approve
    # your own pull request` が再発するため（codex review 指摘）。
    p.add_argument("-R", "--repo", dest="repo", default=None, type=str)
    ns, unknown = p.parse_known_args(rest)

    # self-PR fallback は ASCII decimal の PR 番号 + 既知 flag のみで成立する。
    # URL/branch target、PR 省略（current branch 解決）、未認識 flag
    # の場合は従来契約を保つため `gh pr review` への passthrough にフォールバック
    # する（self-PR fallback はかけない）。
    if ns.pr_id is None or not _is_ascii_decimal(ns.pr_id) or unknown:
        return _forward_to_gh("pr", ["review", *rest], repo=repo_override)

    # user 明示 `--repo` を config override より優先する。
    effective_repo_override = ns.repo if ns.repo else repo_override
    try:
        body = _read_body_arg(ns.body, ns.body_file)
    except ValueError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_INPUT
    except OSError as exc:
        # `--body-file` の不在 / 読取不能 (`FileNotFoundError` /
        # `PermissionError` 等) を未処理例外として露出させず、制御された
        # 診断 + `EXIT_INVALID_INPUT` に変換する。`--request-changes` を
        # `_github_pr_review` に routing したことで、従来 `gh pr review`
        # passthrough が返していた制御エラーが traceback に置き換わる回帰を
        # 防ぐ（Issue #199 review feedback）。
        sys.stderr.write(f"Error: cannot read --body-file {ns.body_file!r}: {exc}\n")
        return EXIT_INVALID_INPUT
    if body is None:
        body = ""

    # body 必須契約: --request-changes は self / 非 self 一貫で body 必須
    # （GitHub REST API event=REQUEST_CHANGES の body parameter requirement）。
    # subprocess 呼び出し前に fail-fast することで `gh api user` / `gh pr view`
    # を無駄に叩かない。--approve は GitHub API 側で body optional のため
    # 本 validation を適用せず、Issue #186 の既存契約「--approve + 空 body は
    # marker のみで rc=0」を維持する。
    if ns.request_changes and not body.strip():
        sys.stderr.write(
            "Error: --request-changes requires --body or --body-file with non-empty content.\n"
        )
        return EXIT_INVALID_INPUT

    if shutil.which("gh") is None:
        sys.stderr.write(_GH_MISSING_GUIDANCE)
        return EXIT_RUNTIME_ERROR
    repo = _detect_repo(override=effective_repo_override)
    if repo is None:
        sys.stderr.write(
            "Error: failed to detect current repository.\n"
            "Run 'gh repo view --json nameWithOwner' in a checked-out repo first.\n"
        )
        return EXIT_RUNTIME_ERROR

    pr_author = _gh_capture_value(
        ["pr", "view", ns.pr_id, "--repo", repo, "--json", "author", "--jq", ".author.login"]
    )
    if pr_author is None:
        return EXIT_RUNTIME_ERROR
    me = _gh_capture_value(["api", "user", "--jq", ".login"])
    if me is None:
        return EXIT_RUNTIME_ERROR
    is_self = pr_author == me

    state = "APPROVED" if ns.approve else "CHANGES_REQUESTED"
    marker = build_kaji_review_marker(state)
    marked_body = f"{marker}\n{body}"

    if is_self:
        return _gh_post_issue_comment_silent(repo=repo, pr_id=ns.pr_id, body=marked_body)

    flag = "--approve" if ns.approve else "--request-changes"
    gh_args = ["review", ns.pr_id, flag]
    if body:
        gh_args.extend(["--body", body])
    return _forward_to_gh("pr", gh_args, repo=repo)


def _handle_pr(raw_args: list[str]) -> int:
    """Two-stage dispatch for ``kaji pr``.

    builtin sub (``review-comments`` / ``reviews`` / ``reply-to-comment`` /
    ``resolve-thread``) →
    dedicated handler; otherwise fall back to ``gh pr`` passthrough.

    Note: ``kaji pr --help`` / ``-h`` は本関数に到達せず、argparse 上位の
    ``unrecognized arguments`` エラーで先に止まる（``_register_pr`` が
    ``add_help=False`` + ``REMAINDER`` で登録されている既存挙動）。
    """
    try:
        config = _load_config_for_dispatch()
    except (ConfigLoadError, ConfigNotFoundError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_INPUT

    try:
        get_provider(config)
    except ValueError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_INPUT

    repo_override: str | None = None
    if config.provider is not None and config.provider.type == "github":
        if not config.provider.github.repo:
            sys.stderr.write(
                "Error: provider.type='github' requires provider.github.repo (e.g. 'owner/name').\n"
            )
            return EXIT_INVALID_INPUT
        repo_override = config.provider.github.repo

    args = list(raw_args)
    if args and args[0] == "--":
        args = args[1:]
    if (
        args
        and args[0] == "review"
        and (_has_approve_flag(args[1:]) or _has_request_changes_flag(args[1:]))
    ):
        return _github_pr_review(args[1:], repo_override=repo_override)
    # review-poll は workflow 専用 step（#234 で exec step 化）。repo は
    # review_poll_entry が自分で解決する（レビューの取得は KAJI_GIT_REMOTE の
    # remote、PR の検索は config の repo）ため、CLI `-R` / config `repo_override` のいずれも受理しない。
    # 他 builtin と違い repo_override を渡さないのはこのため（gh-api 直叩き
    # builtin ではないので _PR_BUILTIN_SUBCOMMANDS からも除外している）。
    # bare-provider ガードと repo 必須検証は上で通過済みなので挙動は不変。
    if args and args[0] == "review-poll":
        return _run_pr_review_poll(args[1:])
    if args and args[0] in _PR_BUILTIN_SUBCOMMANDS:
        return _dispatch_pr_builtin(args[0], args[1:], repo_override=repo_override)
    return _forward_to_gh("pr", raw_args, repo=repo_override)
