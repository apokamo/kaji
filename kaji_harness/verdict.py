"""Verdict parser for kaji_harness.

3-stage fallback strategy (restored from V5/V6):
- Step 1: Strict Parse — exact delimiter + YAML
- Step 2a: Relaxed Parse — flexible delimiters + YAML
- Step 2b: Relaxed Parse — key-value pattern extraction
- Step 3: AI Formatter Retry — LLM-based output reformatting
"""

from __future__ import annotations

import logging
import re
import subprocess
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from string import Template
from typing import Any, Protocol

import yaml

from .errors import (
    InvalidVerdictValue,
    VerdictNotFound,
    VerdictParseError,
    VerdictSerializationError,
)
from .fsio import atomic_write
from .models import Verdict
from .providers.markers import (
    is_valid_verdict_status,
    is_verdict_marker_candidate,
    parse_kaji_verdict_marker,
)

# Step 1: Strict delimiter pattern (original V7)
STRICT_PATTERN = re.compile(
    r"---VERDICT---\s*\n(.*?)\n\s*---END_VERDICT---",
    re.DOTALL,
)

# Step 2a: Relaxed delimiter pattern (V5/V6 restoration)
RELAXED_PATTERN = re.compile(
    r"---\s*VERDICT\s*---\s*\n(.*?)\n\s*---\s*END[\s_]VERDICT\s*---",
    re.DOTALL | re.IGNORECASE,
)

# Step 3: AI Formatter constants
AI_FORMATTER_MAX_INPUT_CHARS: int = 8000

NO_VERDICT_SENTINEL = "---NO_VERDICT_FOUND---"

FORMATTER_PROMPT = Template(
    "Extract the VERDICT from the output below and print it in the exact YAML format.\n"
    "\n"
    "## Input\n"
    "$raw_output\n"
    "\n"
    "## Output format (follow it strictly)\n"
    "---VERDICT---\n"
    "status: <exactly one of $valid_statuses_str>\n"
    "reason: |\n"
    "  Reason for the verdict\n"
    "evidence: |\n"
    "  Evidence for the verdict\n"
    "suggestion: |\n"
    "  Suggested next action\n"
    "---END_VERDICT---\n"
    "\n"
    "Always write reason / evidence / suggestion as `|` blocks and indent every line with 2 spaces.\n"
    "Copy the wording of the input (including quotes, backslashes, line breaks, colons, and #)"
    " as-is without escaping it.\n"
    "\n"
    "Important: the status line must be one of $valid_statuses_str. No other value is allowed.\n"
    "\n"
    "## Exception: the verdict block in the input is empty, insufficient, or filled with"
    " non-verdict content\n"
    "Input that passed the preceding harness gate always contains the `---VERDICT---` delimiter,\n"
    "but if the content inside the delimiter matches any of the following, **do not invent a"
    " verdict**;\n"
    "output the sentinel below **on its own**. Do not add any text other than the sentinel"
    " (a guessed status,\n"
    "explanations, code blocks, and so on).\n"
    "\n"
    "  (a) the content inside the delimiter is empty, or only whitespace / line breaks\n"
    "  (b) none of status / reason / evidence is stated inside the delimiter\n"
    "  (c) the content inside the delimiter is an interim progress report from the agent"
    " (waiting for pytest,\n"
    "      work still in progress, and so on) and cannot be read as a statement that the step"
    " is complete\n"
    "\n"
    "---NO_VERDICT_FOUND---\n"
    "\n"
    "Do not interpret an interim progress report as a verdict such as PASS / ABORT. Even if the"
    " delimiter\n"
    "formally exists, the fact that the content does not form a verdict is itself the proper"
    " response to the harness.\n"
)

logger = logging.getLogger(__name__)

# Step 2b: Relaxed field extraction patterns
_RELAXED_REASON_PATTERNS = [
    re.compile(r"Reason:\s*(.+)", re.IGNORECASE),
    re.compile(r"-\s*Reason:\s*(.+)", re.IGNORECASE),
    re.compile(r"\*\*Reason\*\*:\s*(.+)", re.IGNORECASE),
    re.compile(r"理由:\s*(.+)"),
]

_RELAXED_EVIDENCE_PATTERNS = [
    re.compile(r"Evidence:\s*(.+)", re.IGNORECASE),
    re.compile(r"-\s*Evidence:\s*(.+)", re.IGNORECASE),
    re.compile(r"\*\*Evidence\*\*:\s*(.+)", re.IGNORECASE),
    re.compile(r"根拠:\s*(.+)"),
]

_RELAXED_SUGGESTION_PATTERNS = [
    re.compile(r"Suggestion:\s*(.+)", re.IGNORECASE),
    re.compile(r"-\s*Suggestion:\s*(.+)", re.IGNORECASE),
    re.compile(r"\*\*Suggestion\*\*:\s*(.+)", re.IGNORECASE),
]


def _extract_block_strict(output: str) -> str | None:
    """Step 1: Extract verdict block body using strict delimiters."""
    match = STRICT_PATTERN.search(output)
    return match.group(1) if match else None


def _extract_block_relaxed(output: str) -> str | None:
    """Step 2a: Extract verdict block body using relaxed delimiters."""
    match = RELAXED_PATTERN.search(output)
    return match.group(1) if match else None


# YAML 1.2 の c-printable 範囲外の制御文字。PyYAML `Reader.NON_PRINTABLE` と一致させる
# 否定文字クラス（`yaml.reader.Reader.NON_PRINTABLE.pattern` 実測値と同一）。
_YAML_FORBIDDEN = re.compile("[^\t\n\r\x20-\x7e\x85\xa0-퟿-�\U00010000-\U0010ffff]")


@dataclass(frozen=True)
class ControlCharFinding:
    """sanitize 時に検出した YAML 禁止制御文字 1 個の診断情報（生文字は保持しない）。"""

    position: int
    codepoint: int

    @property
    def label(self) -> str:
        """安全表記。生の制御文字を出さず ``U+001B`` 形式で返す。"""
        return f"U+{self.codepoint:04X}"


def _sanitize_yaml_control_chars(text: str) -> tuple[str, list[ControlCharFinding]]:
    """YAML 1.2 printable 範囲外の制御文字を U+FFFD へ置換する。

    Returns:
        (sanitized_text, findings)。findings は検出順の ``ControlCharFinding`` 列。
        forbidden 文字が無ければ text はそのまま、findings は空リスト。
    """
    findings = [
        ControlCharFinding(position=m.start(), codepoint=ord(m.group()))
        for m in _YAML_FORBIDDEN.finditer(text)
    ]
    if not findings:
        return text, []
    return _YAML_FORBIDDEN.sub("�", text), findings


def _parse_yaml_fields(
    block: str, *, findings_sink: list[ControlCharFinding] | None = None
) -> Verdict:
    """Parse a verdict block body as YAML and extract 4 fields.

    YAML 1.2 printable 範囲外の制御文字は parse 前に ``U+FFFD`` へ正規化する
    （Issue #298）。検出した ``ControlCharFinding`` は ``findings_sink`` が渡された
    場合のみ追記する（``None`` の既存呼び出しは挙動不変）。

    Raises:
        VerdictParseError: YAML parse failure or missing required fields.
    """
    sanitized, findings = _sanitize_yaml_control_chars(block)
    if findings and findings_sink is not None:
        findings_sink.extend(findings)

    try:
        fields: Any = yaml.safe_load(sanitized)
    except yaml.YAMLError as e:
        raise VerdictParseError(f"YAML parse error in verdict block: {e}") from e

    if not isinstance(fields, dict):
        raise VerdictParseError(f"Verdict block is not a YAML mapping: {type(fields)}")

    if "status" not in fields:
        raise VerdictParseError("Missing required field: status")
    if "reason" not in fields or not fields["reason"]:
        raise VerdictParseError("Missing required field: reason")
    if "evidence" not in fields or not fields["evidence"]:
        raise VerdictParseError("Missing required field: evidence")

    return Verdict(
        status=str(fields["status"]).strip(),
        reason=str(fields["reason"]).strip(),
        evidence=str(fields["evidence"]).strip(),
        suggestion=str(fields.get("suggestion", "")).strip(),
    )


def _build_relaxed_status_patterns(valid_statuses: set[str]) -> list[re.Pattern[str]]:
    """Build Step 2b status patterns restricted to valid_statuses.

    Patterns are dynamically generated from valid_statuses to prevent
    false positives like 'Status: 200' or 'Result = success'.
    """
    alt = "|".join(re.escape(s) for s in sorted(valid_statuses))
    templates = [
        rf"status:\s*({alt})",
        rf"Status:\s*({alt})",
        rf"Result:\s*({alt})",
        rf"-\s*Result:\s*({alt})",
        rf"-\s*Status:\s*({alt})",
        rf"\*\*Status\*\*:\s*({alt})",
        rf"ステータス:\s*({alt})",
        rf"Status\s*=\s*({alt})",
        rf"Result\s*=\s*({alt})",
    ]
    return [re.compile(t, re.IGNORECASE) for t in templates]


def _extract_field_relaxed(text: str, patterns: list[re.Pattern[str]]) -> str | None:
    """Extract a field value using multiple regex patterns."""
    for p in patterns:
        match = p.search(text)
        if match:
            return match.group(1).strip()
    return None


def _parse_relaxed_fields(text: str, valid_statuses: set[str]) -> Verdict:
    """Step 2b: Extract verdict from key-value patterns.

    Raises:
        VerdictParseError: No status match, or reason/evidence missing.
    """
    status_patterns = _build_relaxed_status_patterns(valid_statuses)

    status: str | None = None
    for p in status_patterns:
        match = p.search(text)
        if match:
            status = match.group(1).upper()
            break

    if status is None:
        raise VerdictParseError("No valid status found in relaxed patterns")

    reason = _extract_field_relaxed(text, _RELAXED_REASON_PATTERNS)
    evidence = _extract_field_relaxed(text, _RELAXED_EVIDENCE_PATTERNS)

    if not reason or not evidence:
        raise VerdictParseError(
            f"Status '{status}' found but reason/evidence missing. Falling through to AI formatter."
        )

    suggestion = _extract_field_relaxed(text, _RELAXED_SUGGESTION_PATTERNS) or ""

    return Verdict(
        status=status,
        reason=reason,
        evidence=evidence,
        suggestion=suggestion,
    )


def _validate(verdict: Verdict, valid_statuses: set[str]) -> None:
    """Validate verdict status against valid_statuses."""
    if verdict.status not in valid_statuses:
        raise InvalidVerdictValue(
            f"'{verdict.status}' not in {valid_statuses}. "
            "This indicates a prompt violation — do not retry."
        )
    _require_suggestion(verdict)


def _require_suggestion(verdict: Verdict) -> None:
    """ABORT / BACK* は非空 suggestion を要求する。"""
    if (verdict.status == "ABORT" or verdict.status.startswith("BACK")) and not verdict.suggestion:
        raise VerdictParseError(f"{verdict.status} verdict requires non-empty suggestion")


def normalize_verdict_fields(
    *, status: str, reason: str, evidence: str, suggestion: str
) -> Verdict:
    """agent が渡した 4 フィールドを、読み込み側と同じ規則で正規化する。

    YAML 1.2 printable 範囲外の制御文字を ``U+FFFD`` へ置換し（Issue #298 と同じ規則）、
    前後の空白を除く。artifact に書く値と、既存 parser が読み戻す値を一致させるため（Issue #568）。

    Args:
        status: 判定 status。
        reason: 判定理由。
        evidence: 具体的根拠。
        suggestion: 次のアクション提案。不要なら空文字列。

    Returns:
        正規化済みの ``Verdict``（検証はしない）。
    """

    def _clean(value: str) -> str:
        sanitized, _ = _sanitize_yaml_control_chars(value)
        return sanitized.strip()

    return Verdict(
        status=_clean(status),
        reason=_clean(reason),
        evidence=_clean(evidence),
        suggestion=_clean(suggestion),
    )


def validate_verdict_fields(verdict: Verdict, valid_statuses: Collection[str]) -> None:
    """正規化済み verdict に、既存 parser と同じ必須項目・status・suggestion 規則を適用する。

    Args:
        verdict: ``normalize_verdict_fields`` で正規化した verdict。
        valid_statuses: 当該 step の ``on:`` キー。大文字小文字を区別して完全一致で照合する。

    Raises:
        InvalidVerdictValue: status が ``valid_statuses`` 外。
        VerdictParseError: reason / evidence が空、または ABORT・BACK* で suggestion が空。
    """
    if verdict.status not in valid_statuses:
        raise InvalidVerdictValue(f"'{verdict.status}' is not one of the step's statuses")
    if not verdict.reason:
        raise VerdictParseError("Missing required field: reason")
    if not verdict.evidence:
        raise VerdictParseError("Missing required field: evidence")
    _require_suggestion(verdict)


def parse_verdict(
    output: str,
    valid_statuses: set[str],
    *,
    ai_formatter: Callable[[str], str] | None = None,
    max_retries: int = 2,
    findings_sink: list[ControlCharFinding] | None = None,
) -> Verdict:
    """Extract and validate a verdict from CLI output.

    3-stage fallback strategy:
    - Step 1: Strict delimiter + YAML parse
    - Step 2a: Relaxed delimiter + YAML parse
    - Step 2b: Key-value pattern extraction
    - Step 3: AI formatter retry (if provided)

    Args:
        output: CLI process full output text.
        valid_statuses: Set of valid verdict status values.
        ai_formatter: Optional AI formatting function for Step 3.
        max_retries: Max retry count for Step 3 (must be >= 1).
        findings_sink: 渡された場合、YAML 禁止制御文字の sanitize findings を
            検出順に追記する（Issue #298）。``None``（既定）なら挙動不変。

    Returns:
        Verdict with validated status, reason, evidence, suggestion.

    Raises:
        VerdictNotFound: No verdict found in any step.
        VerdictParseError: Parse/field errors after all steps exhausted.
        InvalidVerdictValue: Invalid status value (immediate, no fallback).
        ValueError: max_retries < 1.
    """
    if max_retries < 1:
        raise ValueError(f"max_retries must be >= 1, got {max_retries}")

    # findings は「採用が確定した候補」の分だけを ``findings_sink`` へ commit する。
    # 各 Step は local sink で findings を受け、parse+validate が成功した経路でのみ
    # 共有 sink へ移す。これにより Step 1→2a のように同一 block を複数回 sanitize しても、
    # 失敗した候補の findings が二重計上されない（Issue #298）。
    # Step 1: Strict Parse
    block = _extract_block_strict(output)
    if block is not None:
        step1_findings: list[ControlCharFinding] = []
        try:
            verdict = _parse_yaml_fields(block, findings_sink=step1_findings)
            _validate(verdict, valid_statuses)
            logger.debug("Step 1 (strict) succeeded")
            if findings_sink is not None:
                findings_sink.extend(step1_findings)
            return verdict
        except InvalidVerdictValue:
            raise
        except (VerdictParseError, VerdictNotFound) as e:
            logger.debug("Step 1 (strict) failed: %s", e)

    # Step 2a: Relaxed delimiter + YAML
    relaxed_block = _extract_block_relaxed(output)
    if relaxed_block is not None:
        step2a_findings: list[ControlCharFinding] = []
        try:
            verdict = _parse_yaml_fields(relaxed_block, findings_sink=step2a_findings)
            _validate(verdict, valid_statuses)
            logger.info("Step 2a (relaxed delimiter) succeeded — strict parse was insufficient")
            if findings_sink is not None:
                findings_sink.extend(step2a_findings)
            return verdict
        except InvalidVerdictValue:
            raise
        except (VerdictParseError, VerdictNotFound) as e:
            logger.debug("Step 2a (relaxed delimiter) failed: %s", e)

    # Step 2b: Key-value pattern extraction
    #
    # YAML fallback（Step 2b）は正規表現で行末まで抽出するため、生の禁止制御文字が
    # そのまま Verdict フィールドへ残る。YAML 経路と同様に **sanitize 済み入力** を
    # 解析し、raw 制御文字が最終 Verdict に残存しないようにする（Issue #298）。
    step2b_text, step2b_findings = _sanitize_yaml_control_chars(output)
    try:
        verdict = _parse_relaxed_fields(step2b_text, valid_statuses)
        _validate(verdict, valid_statuses)
        logger.info(
            "Step 2b (key-value pattern) succeeded — delimiter-based parse was insufficient"
        )
        if findings_sink is not None:
            findings_sink.extend(step2b_findings)
        return verdict
    except InvalidVerdictValue:
        raise
    except VerdictParseError as e:
        logger.debug("Step 2b (key-value pattern) failed: %s", e)

    # Step 3 gate: delimiter-presence-only. Step 3 (AI formatter) is invoked
    # only when a verdict delimiter (strict or relaxed) was extracted. If no
    # delimiter was found, fail loudly with VerdictNotFound regardless of
    # whether ai_formatter is provided — the formatter has a fabrication
    # pathway when given marker-less natural-language input (Issue #193).
    if block is None and relaxed_block is None:
        raise VerdictNotFound(
            "No verdict delimiter found in output. Step 3 (AI formatter) skipped "
            f"to prevent fabrication. Last 500 chars: {output[-500:]}"
        )

    # Step 3: AI Formatter Retry
    if ai_formatter is None:
        raise VerdictParseError(
            "All parse attempts failed (Step 1-2). Provide ai_formatter for Step 3 retry."
        )

    logger.info("Step 3 (AI formatter) invoked — Steps 1-2 exhausted")
    truncated_text = _truncate_for_formatter(output)

    last_error: VerdictParseError | None = None
    for attempt in range(max_retries):
        try:
            formatted = ai_formatter(truncated_text)
            # Re-run Step 1 + 2 on formatted output
            verdict = _parse_formatted_output(
                formatted, valid_statuses, findings_sink=findings_sink
            )
            logger.info("Step 3 succeeded on attempt %d/%d", attempt + 1, max_retries)
            return verdict
        except (InvalidVerdictValue, VerdictNotFound):
            # VerdictNotFound here originates from NO_VERDICT_SENTINEL — the
            # formatter explicitly reported "no verdict exists". Retrying
            # cannot turn that into a verdict, so propagate immediately.
            raise
        except VerdictParseError as e:
            logger.debug("Step 3 attempt %d/%d failed: %s", attempt + 1, max_retries, e)
            last_error = e
            continue

    raise VerdictParseError(
        f"All {max_retries} AI formatter attempts failed. Last error: {last_error}"
    )


def _truncate_for_formatter(text: str) -> str:
    """Truncate text for AI formatter using head+tail strategy (tail-heavy).

    Verdict blocks typically appear near the end of output, so we allocate
    1/3 to head and 2/3 to tail to maximize the chance of preserving them.
    """
    if len(text) <= AI_FORMATTER_MAX_INPUT_CHARS:
        return text

    truncate_delimiter = "\n...[truncated]...\n"
    usable_chars = AI_FORMATTER_MAX_INPUT_CHARS - len(truncate_delimiter)
    head_limit = usable_chars // 3
    tail_limit = usable_chars - head_limit
    return text[:head_limit] + truncate_delimiter + text[-tail_limit:]


def _parse_formatted_output(
    formatted: str,
    valid_statuses: set[str],
    *,
    findings_sink: list[ControlCharFinding] | None = None,
) -> Verdict:
    """Parse AI formatter output through Step 1 → 2a → 2b.

    Recognizes ``NO_VERDICT_SENTINEL`` as the formatter's explicit signal that
    the agent output contains no real verdict (e.g. delimiter present but body
    is empty / progress report only). Sentinel detection maps to
    ``VerdictNotFound`` so the harness fails loudly rather than retrying.

    The sentinel must be the entire formatter response (modulo surrounding
    whitespace). Substring matching would misclassify otherwise-valid verdicts
    whose ``reason`` / ``evidence`` happen to quote the literal sentinel string
    (e.g. docs or logs referencing it).
    """
    if formatted.strip() == NO_VERDICT_SENTINEL:
        raise VerdictNotFound("AI formatter reported no verdict block in agent output")

    # parse_verdict と同様、findings は採用が確定した候補の分だけを ``findings_sink``
    # へ commit する（失敗候補の二重計上を防ぐ。Issue #298）。
    # Try strict
    block = _extract_block_strict(formatted)
    if block is not None:
        strict_findings: list[ControlCharFinding] = []
        try:
            verdict = _parse_yaml_fields(block, findings_sink=strict_findings)
            _validate(verdict, valid_statuses)
            if findings_sink is not None:
                findings_sink.extend(strict_findings)
            return verdict
        except InvalidVerdictValue:
            raise
        except (VerdictParseError, VerdictNotFound):
            pass

    # Try relaxed delimiter
    block = _extract_block_relaxed(formatted)
    if block is not None:
        relaxed_findings: list[ControlCharFinding] = []
        try:
            verdict = _parse_yaml_fields(block, findings_sink=relaxed_findings)
            _validate(verdict, valid_statuses)
            if findings_sink is not None:
                findings_sink.extend(relaxed_findings)
            return verdict
        except InvalidVerdictValue:
            raise
        except (VerdictParseError, VerdictNotFound):
            pass

    # Try key-value patterns（sanitize 済み入力で raw 制御文字の残存を防ぐ。Issue #298）
    kv_text, kv_findings = _sanitize_yaml_control_chars(formatted)
    verdict = _parse_relaxed_fields(kv_text, valid_statuses)
    _validate(verdict, valid_statuses)
    if findings_sink is not None:
        findings_sink.extend(kv_findings)
    return verdict


def _build_formatter_cli_args(agent: str, model: str | None, prompt: str) -> list[str]:
    """Build CLI args for the formatter subprocess.

    Uses plain text output mode (no --json / no stream-json) since
    we only need the formatted text, not structured events.
    """
    match agent:
        case "claude":
            # Claude: -p is "print mode" (non-interactive), prompt is a positional arg.
            args = ["claude", "-p", "--output-format", "text"]
            if model:
                args += ["--model", model]
            args.append(prompt)
        case "codex":
            # No --json: plain text output for formatter (not JSONL).
            # With --json, Codex outputs JSONL events that would need
            # CodexAdapter decoding, which the formatter path doesn't have.
            args = ["codex", "exec"]
            if model:
                args += ["-m", model]
            args.append(prompt)
        case "antigravity":
            args = ["agy", "-p", prompt]
            if model:
                args += ["--model", model]
        case _:
            raise ValueError(f"Unknown agent for formatter: {agent}")
    return args


def create_verdict_formatter(
    agent: str,
    valid_statuses: set[str],
    *,
    model: str | None = None,
    workdir: Path | None = None,
) -> Callable[[str], str]:
    """Create an AI verdict formatter function.

    Generates a callable that invokes a CLI agent to reformat
    raw output into a parseable verdict block.

    Args:
        agent: CLI agent name ("claude" | "codex" | "antigravity").
        valid_statuses: Valid verdict status values for the prompt.
        model: Optional model override.
        workdir: Optional working directory for subprocess.

    Returns:
        Callable that takes raw output text and returns formatted text.
    """
    statuses_str = "|".join(sorted(valid_statuses))

    def formatter(raw_output: str) -> str:
        prompt = FORMATTER_PROMPT.safe_substitute(
            raw_output=raw_output,
            valid_statuses_str=statuses_str,
        )
        args = _build_formatter_cli_args(agent, model, prompt)
        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=60,
                cwd=workdir,
            )
        except subprocess.TimeoutExpired as e:
            raise VerdictParseError(f"AI formatter timed out after 60s (agent={agent})") from e
        if result.returncode != 0:
            raise VerdictParseError(
                f"AI formatter CLI exited with code {result.returncode}: {result.stderr[:300]}"
            )
        if not result.stdout.strip():
            raise VerdictParseError("AI formatter returned empty output")
        return result.stdout

    return formatter


# ============================================================
# Issue #220: artifact verdict.yaml + comment fallback resolution
# ============================================================


class CommentLike(Protocol):
    """`resolve_verdict` の comment fallback が必要とする最小 interface。

    provider 層の ``Comment`` (``providers.models.Comment``) と構造的に互換。
    verdict.py を provider 実装へ依存させないため Protocol で受ける。
    属性は read-only property として宣言し、frozen dataclass である
    ``Comment`` と構造的に一致させる。
    """

    @property
    def body(self) -> str: ...

    @property
    def created_at(self) -> str: ...


def load_verdict_yaml(
    path: Path,
    valid_statuses: set[str],
    *,
    findings_sink: list[ControlCharFinding] | None = None,
) -> Verdict:
    """artifact の ``verdict.yaml`` (delimiter 無しの pure YAML) を読み込む。

    既存 stdout verdict と同じ検証規則（``_parse_yaml_fields`` + ``_validate``）を
    通す。``verdict.yaml`` が「存在するが壊れている」場合は fail-loud（呼び出し側
    の ``resolve_verdict`` は comment / stdout へ fallthrough しない）。

    Args:
        path: ``verdict.yaml`` の絶対パス。存在前提（存在確認は呼び出し側）。
        valid_statuses: 当該 step の ``on:`` キー集合。
        findings_sink: 渡された場合、YAML 禁止制御文字の sanitize findings を
            検出順に追記する（Issue #298）。``None``（既定）なら挙動不変。

    Returns:
        検証済み ``Verdict``。

    Raises:
        VerdictParseError: YAML parse 失敗 / 必須欠落 / ABORT・BACK で suggestion 空。
        InvalidVerdictValue: status が ``valid_statuses`` 外。
    """
    text = path.read_text(encoding="utf-8")
    verdict = _parse_yaml_fields(text, findings_sink=findings_sink)
    _validate(verdict, valid_statuses)
    return verdict


def load_verdict_yaml_for_marker_vocabulary(path: Path) -> Verdict:
    """``verdict.yaml`` を verdict marker と同じ status 文法で読み込む。

    ``load_verdict_yaml`` は step の ``on:`` キー集合を要求するが、provenance 解決 CLI
    （``kaji issue resolve-verdict``）は workflow 定義を知らないため、status は
    marker 文法（``PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+``）で検証する。

    Args:
        path: ``verdict.yaml`` の絶対パス。

    Returns:
        検証済み ``Verdict``。

    Raises:
        VerdictParseError: YAML parse 失敗 / 必須欠落 / ABORT・BACK で suggestion 空。
        InvalidVerdictValue: status が marker 文法外。
        OSError: ファイルを読めない。
        UnicodeDecodeError: UTF-8 として読めない。
    """
    text = path.read_text(encoding="utf-8")
    verdict = _parse_yaml_fields(text)
    if not is_valid_verdict_status(verdict.status):
        raise InvalidVerdictValue(
            f"'{verdict.status}' is not a valid verdict status "
            "(expected PASS / RETRY / ABORT / BACK or BACK_<UPPER>)"
        )
    _require_suggestion(verdict)
    return verdict


# YAML 1.1（PyYAML）が LF・CR 以外に改行として扱う文字。single-quoted / plain では
# 読み戻し時に折り畳まれて内容が変わるため、含む値は double-quoted でエスケープする（Issue #568）。
_NON_LF_LINE_BREAKS = frozenset("\x85  ")


class _VerdictDumper(yaml.SafeDumper):
    """``allow_unicode=True`` でも LF 以外の YAML 改行文字を保持する Dumper（Issue #568）。"""


def _represent_verdict_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    """LF 以外の改行文字を含む str は double-quoted（``\\N`` / ``\\L`` / ``\\P``）で表す。"""
    if any(char in _NON_LF_LINE_BREAKS for char in data):
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style='"')
    return dumper.represent_str(data)


_VerdictDumper.add_representer(str, _represent_verdict_str)


def _render_verdict_yaml(verdict: Verdict, *, allow_unicode: bool) -> str:
    """4 キー固定順の pure YAML を生成する（読み戻しの確認はしない）。"""
    data = {
        "status": verdict.status,
        "reason": verdict.reason,
        "evidence": verdict.evidence,
        "suggestion": verdict.suggestion,
    }
    return yaml.dump(
        data,
        Dumper=_VerdictDumper,
        allow_unicode=allow_unicode,
        default_flow_style=False,
        sort_keys=False,
    )


def _round_trips(text: str, verdict: Verdict) -> bool:
    """``text`` を既存 parser で読み戻した 4 値が ``verdict`` と一致するかを返す。"""
    try:
        return _parse_yaml_fields(text) == verdict
    except VerdictParseError:
        return False


def dump_verdict_yaml(verdict: Verdict) -> str:
    """``Verdict`` を ``status/reason/evidence/suggestion`` の pure YAML 文字列にする。

    まず可読形式（非 ASCII をエスケープしない）で直列化し、既存 parser
    （``_parse_yaml_fields``）で読み戻して 4 値が一致することを確認する。一致しなければ
    ``allow_unicode=False``（非 ASCII をすべてエスケープ）で直列化し直して再確認する。
    どちらも一致しなければ、値を変形したまま返さず送出する（Issue #568）。

    Args:
        verdict: 直列化する ``Verdict``。値は前後の空白を除き、YAML 禁止制御文字を置換済みで
            あること（``normalize_verdict_fields`` / 既存 parser の出力）。

    Returns:
        ``load_verdict_yaml`` で同じ値に読み戻せる pure YAML。

    Raises:
        VerdictSerializationError: どの形式でも同じ値に読み戻せない（内部不変条件違反）。
    """
    for allow_unicode in (True, False):
        text = _render_verdict_yaml(verdict, allow_unicode=allow_unicode)
        if _round_trips(text, verdict):
            return text
    raise VerdictSerializationError(
        f"verdict (status={verdict.status!r}) does not round-trip through the verdict parser"
    )


def write_verdict_yaml(path: Path, verdict: Verdict) -> None:
    """``Verdict`` を ``status/reason/evidence/suggestion`` の pure YAML で書き出す。

    runner の正規化保存専用で、上書きを許す。``dump_verdict_yaml`` で直列化し、
    ``fsio.atomic_write`` で置き換える。run_id / step_id / attempt_id は保存しない
    （attempt path 自体が現在の run / step / attempt を表す）。

    Args:
        path: 書き込み先（親ディレクトリは必要なら作成する）。
        verdict: 直列化する ``Verdict``。

    Raises:
        VerdictSerializationError: 同じ値に読み戻せる直列化ができない。
    """
    atomic_write(path, dump_verdict_yaml(verdict))


def parse_verdict_block(
    text: str,
    valid_statuses: set[str],
    *,
    findings_sink: list[ControlCharFinding] | None = None,
) -> Verdict | None:
    """comment 本文から末尾の ``---VERDICT---`` block を抽出して検証する。

    作業報告 comment の契約は「本文末尾に verdict block を追記」であるため、
    引用・過去ログ中の古い block を誤採用しないよう **本文中で成立する最後（末尾）
    の block** を採用する。STRICT delimiter を優先し、無ければ RELAXED を見る。

    Args:
        text: comment 本文。
        valid_statuses: 当該 step の ``on:`` キー集合。
        findings_sink: 渡された場合、YAML 禁止制御文字の sanitize findings を
            検出順に追記する（Issue #298）。``None``（既定）なら挙動不変。

    Returns:
        末尾 block の ``Verdict``。block が 1 つも無ければ ``None``。

    Raises:
        VerdictParseError: block は在るが YAML / 必須フィールドが不正。
        InvalidVerdictValue: status が ``valid_statuses`` 外（prompt 違反）。
    """
    matches = list(STRICT_PATTERN.finditer(text))
    if not matches:
        matches = list(RELAXED_PATTERN.finditer(text))
    if not matches:
        return None
    block = matches[-1].group(1)
    verdict = _parse_yaml_fields(block, findings_sink=findings_sink)
    _validate(verdict, valid_statuses)
    return verdict


def _parse_comment_timestamp(created_at: str) -> datetime | None:
    """comment の ISO8601 ``created_at`` を timezone-aware datetime に変換する。

    GitHub の ``createdAt`` は ``%Y-%m-%dT%H:%M:%SZ`` 形式。parse 不能なら ``None`` を
    返し、呼び出し側は fail-safe（現在 attempt 判定から除外）に倒す。
    """
    try:
        dt = datetime.fromisoformat(created_at)
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _is_current_comment(comment: CommentLike, attempt_started_at: datetime) -> bool:
    """comment が現在 attempt の dispatch 以降に投稿されたかを判定する。

    ``created_at >= attempt_started_at`` を満たす comment のみ現在 attempt 由来と
    みなす。parse 不能な ``created_at`` は fail-safe で除外する（古い comment を
    誤採用するより解決失敗を選ぶ）。

    比較の lower bound は **秒に切り捨てて** から用いる。``attempt_started_at`` は
    ``datetime.now(UTC)`` 由来でマイクロ秒精度を持つ一方、GitHub
    ``createdAt`` の timestamp は秒精度（``%Y-%m-%dT%H:%M:%SZ``）で保存される。
    dispatch と同一秒に投稿された fresh comment（例: dispatch ``12:00:00.5``、
    comment ``12:00:00Z``）が、マイクロ秒差だけで stale 扱いされ取りこぼされるのを
    防ぐ。
    """
    ts = _parse_comment_timestamp(comment.created_at)
    if ts is None:
        return False
    return ts >= attempt_started_at.replace(microsecond=0)


def _comment_step_scope_allows(comment: CommentLike, step_id: str) -> bool:
    """comment が現在 step の verdict 候補になりうるかを 1 行目 marker で判定する。

    body 1 行目の ``<!-- kaji-verdict: step=... -->`` marker が別 step を指す comment は
    他 step の作業報告であり除外する。marker 無しは後方互換で候補に残す。marker 風だが
    文法外（step 不明）の comment は他 step の verdict 採用を避けるため除外する。
    """
    lines = comment.body.splitlines()
    first_line = lines[0] if lines else ""
    if not is_verdict_marker_candidate(first_line):
        return True
    marker = parse_kaji_verdict_marker(first_line)
    if marker is None:
        return False
    return marker.step == step_id


def resolve_verdict(
    *,
    attempt_dir: Path,
    full_output: str,
    valid_statuses: set[str],
    attempt_started_at: datetime,
    step_id: str,
    comment_loader: Callable[[], Sequence[CommentLike]] | None,
    ai_formatter: Callable[[str], str] | None = None,
    max_retries: int = 2,
) -> tuple[Verdict, str, list[ControlCharFinding]]:
    """verdict を artifact → comment → stdout の順で解決する。

    1. ``attempt_dir/verdict.yaml`` が存在 → ``load_verdict_yaml``（壊れていれば
       fail-loud。comment / stdout へは落ちない）。``source="artifact"``。
    2. else ``comment_loader()`` を呼び、``created_at >= attempt_started_at`` の
       comment **のみ** を newest-first で走査し、最初に成立した末尾 block を採用。
       1 行目の ``kaji-verdict`` marker が別 step（``step_id`` 以外）を指す comment は
       候補から除外する（Issue #449）。``source="comment"``。provider 取得失敗時は
       WARN して stdout へ。
    3. else stdout の ``parse_verdict``（既存 3 段 fallback まるごと）。
       ``source="stdout"``。

    artifact が存在する間は comment / stdout を **見ない**ため、stale comment が
    fresh artifact を上書きすることはない。comment fallback は
    ``attempt_started_at`` を lower bound にすることで、retry / resume で当該
    attempt が verdict.yaml も stdout verdict も出さなかった場合に前 attempt の
    作業報告 comment を誤採用しない（Issue #220 完了条件）。

    採用した経路で検出した YAML 禁止制御文字（Issue #298）は ``findings`` として
    まとめて返す。呼び出し元（runner）はこれを ``RunLogger`` へ永続化する。

    Args:
        attempt_dir: 当該 attempt のディレクトリ（``verdict.yaml`` の親）。
        full_output: CLI / script の stdout 全文（stdout fallback 用）。
        valid_statuses: 当該 step の ``on:`` キー集合。
        attempt_started_at: dispatch 直前に記録した timezone-aware 時刻。
            comment fallback の lower bound。
        step_id: 解決中の workflow step id。別 step を指す marker の comment 除外に使う。
        comment_loader: artifact 不在時のみ呼ぶ遅延 callable。comment 列を返す。
            ``None`` の場合 comment fallback を行わず stdout へ進む。
        ai_formatter: stdout 経路の Step 3（AI formatter）。exec_script では
            ``None``（formatter fallback を呼ばない）。
        max_retries: stdout 経路の AI formatter retry 回数。

    Returns:
        ``(Verdict, source, findings)``。source は ``"artifact"`` / ``"comment"`` /
        ``"stdout"``。``findings`` は検出順の ``ControlCharFinding`` 列（無ければ空）。

    Raises:
        VerdictNotFound: 全 source で verdict が成立しない。
        VerdictParseError / InvalidVerdictValue: artifact が壊れている / status 不正。
    """
    findings: list[ControlCharFinding] = []

    artifact_path = attempt_dir / "verdict.yaml"
    if artifact_path.exists():
        verdict = load_verdict_yaml(artifact_path, valid_statuses, findings_sink=findings)
        return verdict, "artifact", findings

    if comment_loader is not None:
        try:
            comments: Sequence[CommentLike] = comment_loader()
        except Exception as exc:  # noqa: BLE001 — provider 取得失敗は stdout へ fallthrough
            logger.warning("comment fallback loader failed: %s; falling through to stdout", exc)
            comments = []
        current = [
            c
            for c in comments
            if _is_current_comment(c, attempt_started_at) and _comment_step_scope_allows(c, step_id)
        ]
        for comment in reversed(current):  # newest-first
            comment_verdict = parse_verdict_block(
                comment.body, valid_statuses, findings_sink=findings
            )
            if comment_verdict is not None:
                return comment_verdict, "comment", findings

    verdict = parse_verdict(
        full_output,
        valid_statuses,
        ai_formatter=ai_formatter,
        max_retries=max_retries,
        findings_sink=findings,
    )
    return verdict, "stdout", findings
