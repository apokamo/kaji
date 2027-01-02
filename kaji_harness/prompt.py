"""Prompt builder for kaji_harness.

Builds prompts with context variables for CLI execution.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .deadline import AttemptDeadline
from .models import Step, Workflow
from .providers import IssueContext, PRContext
from .state import SessionState


def _format_utc(moment: datetime) -> str:
    """UTC の時刻を秒未満切り捨ての ISO 8601 ``Z`` 表記にする。

    切り捨てにより、表示される deadline は実際の hard deadline 以前（保守側）になる。
    """
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


_REASON_PLACEHOLDER = "Reason for the verdict"
_EVIDENCE_PLACEHOLDER = "Concrete evidence (multiple lines allowed; no vague statements)"
_SUGGESTION_PLACEHOLDER = "Suggested next action"

DEFAULT_OUTPUT_LANGUAGE = "en"


def _verdict_example_yaml(status_choices: str) -> str:
    """出力要件に示す verdict の YAML 例を返す。

    delimiter block と pure YAML の例はこの 1 つの文字列から作り、書き方の乖離を防ぐ。
    reason / evidence / suggestion は literal block scalar（``|``）で示す。値に ``: ``・
    ``#``・引用符・``\\``・改行を含んでもエスケープなしで内容が保持されるため（Issue #536）。
    注記は YAML の値に混ぜず、呼び出し側で block の外に書く。

    Args:
        status_choices: ``PASS | ABORT`` 形式の status 候補。

    Returns:
        末尾改行なしの YAML 例。
    """
    return (
        f"status: {status_choices}\n"
        "reason: |\n"
        f"  {_REASON_PLACEHOLDER}\n"
        "evidence: |\n"
        f"  {_EVIDENCE_PLACEHOLDER}\n"
        "suggestion: |\n"
        f"  {_SUGGESTION_PLACEHOLDER}"
    )


_PUBLISH_HEREDOC_DELIMITER = "KAJI_VERDICT_EOF"


def _verdict_publish_command() -> str:
    """出力要件の手順 3 に示す ``kaji verdict publish`` のコマンド例を返す（Issue #568）。

    各値は ``--field=value`` 形式で渡し、区切り語を引用符で囲んだ heredoc に本文を書く。
    heredoc 内では ``$``・バッククォート・``\\``・引用符が展開されないため、agent は YAML の
    字下げもエスケープも書かない。status は shell のリダイレクトと誤解されない placeholder
    ``STATUS`` で示し、候補は呼び出し側が本文で示す。

    Returns:
        末尾改行なしの bash コマンド例。
    """
    eof = _PUBLISH_HEREDOC_DELIMITER

    def _field(name: str, placeholder: str) -> str:
        return f"""  --{name}="$(cat <<'{eof}'\n{placeholder}\n{eof}\n)\""""

    return " \\\n".join(
        [
            "kaji verdict publish --status=STATUS",
            _field("reason", _REASON_PLACEHOLDER),
            _field("evidence", _EVIDENCE_PLACEHOLDER),
            _field("suggestion", _SUGGESTION_PLACEHOLDER),
        ]
    )


def skill_invocation_line(step: Step) -> str:
    """step の skill を起動する指示行を返す。

    Codex は ``$<skill>`` の mention を明示的な skill invocation として扱う。
    バッククォートで名前を書いても invocation にならず、Codex はファイル探索に
    頼ることになる。そのため codex だけ ``$`` 形式にし、それ以外の backend は
    従来の文面を維持する。

    Args:
        step: 実行するステップ。``skill`` を持つこと。

    Returns:
        プロンプト先頭行（および wrapper の初期メッセージ先頭）に置く 1 行。
    """
    assert step.skill is not None
    if step.agent == "codex":
        return f"${step.skill} — run this skill."
    return f"Run the skill `{step.skill}`."


def _requires_code_review(workflow: Workflow) -> bool:
    """PR が、``kaji-issue-review-code`` の合格を要する経路か（Issue #800）。

    ``kaji-i-pr`` は複数の workflow が共有する。Issue の履歴には別の経路の合格も残るので、
    どの経路かは workflow の定義だけで決める。
    """
    return any(step.skill == "kaji-issue-review-code" for step in workflow.steps)


def _shared_rule_line(skill_root: str, name: str, instruction: str) -> str:
    """``_shared/`` の共通文書に従うよう示す箇条書きの 1 行を返す（Issue #842）。

    ``_shared/`` は workflow の前提ではない。自作の skill だけの repo で、存在しない文書に
    従うよう示さないため、文書がなければ空文字列を返す。

    Args:
        skill_root: skill directory の絶対パス。
        name: ``_shared/`` の下のファイル名。
        instruction: 文書のパスを ``{path}`` で受ける指示文。

    Returns:
        改行で終わる 1 行。文書がなければ空文字列。
    """
    path = f"{skill_root}/_shared/{name}"
    if not Path(path).is_file():
        return ""
    return f"- {instruction.format(path=path)}\n"


def build_prompt(
    step: Step,
    issue: str,
    state: SessionState,
    workflow: Workflow,
    issue_context: IssueContext,
    *,
    skill_root: str,
    pr_context: PRContext | None = None,
    verdict_path: str | None = None,
    attempt_deadline: AttemptDeadline | None = None,
    output_language: str = DEFAULT_OUTPUT_LANGUAGE,
) -> str:
    """ステップ実行用のプロンプトを構築する。

    Phase 4 で ``issue_context`` を required 化。Phase 3-e で
    ``WorkflowRunner._resolve_issue_context()`` が ``IssueContext`` を必ず
    返す設計に変わったため、``build_prompt`` 呼び出し時点で
    ``IssueContext`` は確定している（``runner.py:_resolve_run_issue_context``）。

    Args:
        step: 実行するステップ
        issue: Issue ID（呼出側のログ・互換のため signature には残すが、
            注入される値は ``issue_context.issue_id`` を採用する）
        state: 現在のセッション状態
        workflow: ワークフロー定義
        issue_context: provider が解決した `IssueContext`。
        skill_root: step を起動した checkout の skill directory の絶対パス（Issue #728）。
            agent が従う ``SKILL.md`` と ``_shared/``（すべての工程に共通する大方針
            ``principles.md``、見出しの規則 ``output-language.md``）の場所は、すべてここから作る。
            共通文書の 2 つは、ファイルがあるときだけ案内する（Issue #842）。
        pr_context: provider が解決した `PRContext`。``None`` の場合
            ``pr_id`` / ``pr_ref`` は variables に含まれない（branch 未 push /
            MR 未作成 / GitHub・Local provider の no-op 実装等）。
        verdict_path: Issue #220。当該 attempt の ``verdict.yaml`` 絶対パス。
            runner は常に渡す。``None`` の場合は ``[verdict_path]`` placeholder で
            出力要件をレンダリングする（直接呼び出し / legacy 互換）。
        attempt_deadline: Issue #421。当該 attempt の hard deadline。runner は agent
            step で常に渡し、hard deadline の計算元と同一の値を prompt に表示する。
            ``None`` の場合は timeout / deadline のコンテキスト変数と ``## 実行期限`` 節を
            出力しない（直接呼び出し / legacy 互換）。
        output_language: Issue #582。``[output] language`` の実効値。コンテキスト変数
            ``output_language`` と ``## Output language`` 節に入れる。runner は config 値を常に渡す。

    Returns:
        CLI に渡すプロンプト文字列
    """
    del issue  # 互換 signature。注入は issue_context 経由で行う
    variables: dict[str, object] = {
        "issue_id": issue_context.issue_id,
        "issue_ref": issue_context.issue_ref,
        "step_id": step.id,
        "issue_input": issue_context.issue_input,
        "branch_prefix": issue_context.branch_prefix,
        "branch_name": issue_context.branch_name,
        "worktree_dir": issue_context.worktree_dir,
        "design_path": issue_context.design_path,
        "provider_type": issue_context.provider_type,
        "default_branch": issue_context.default_branch,
        "git_remote": issue_context.git_remote,
        "output_language": output_language,
        "pr_requires_code_review": str(_requires_code_review(workflow)).lower(),
    }

    if pr_context is not None:
        variables["pr_id"] = pr_context.pr_id
        variables["pr_ref"] = pr_context.pr_ref

    if verdict_path is not None:
        variables["verdict_path"] = verdict_path

    if attempt_deadline is not None:
        variables["step_timeout_seconds"] = attempt_deadline.timeout_seconds
        variables["attempt_started_at_utc"] = _format_utc(attempt_deadline.started_at)
        variables["attempt_deadline_utc"] = _format_utc(attempt_deadline.deadline_at)

    # サイクル変数（サイクル内ステップのみ）
    cycle = workflow.find_cycle_for_step(step.id)
    if cycle:
        variables["cycle_count"] = state.cycle_iterations(cycle.name) + 1
        variables["max_iterations"] = cycle.max_iterations

    # 遷移元の verdict（resume 指定ステップ）
    if step.resume and state.last_transition_verdict:
        v = state.last_transition_verdict
        variables["previous_verdict"] = (
            f"reason: {v.reason}\nevidence: {v.evidence}\nsuggestion: {v.suggestion}"
        )

    valid_statuses = list(step.on.keys())
    header = "\n".join(f"- {k}: {v}" for k, v in variables.items())
    status_choices = " | ".join(valid_statuses)
    verdict_target = verdict_path if verdict_path is not None else "[verdict_path]"
    verdict_example = _verdict_example_yaml(status_choices)
    publish_command = _verdict_publish_command()
    heredoc_delimiter = _PUBLISH_HEREDOC_DELIMITER
    principles_line = _shared_rule_line(
        skill_root,
        "principles.md",
        "Read `{path}` first and follow it in every decision of this step",
    )
    heading_rules_line = _shared_rule_line(
        skill_root, "output-language.md", "Follow `{path}` for how to write and read headings"
    )
    deadline_section = ""
    if attempt_deadline is not None:
        deadline_section = f"""## Execution deadline
The hard deadline of this attempt is {variables["attempt_deadline_utc"]} (UTC) (timeout {attempt_deadline.timeout_seconds} seconds). It will not be extended. If `{verdict_target}` has not been published by then, the harness ends the session and records a `StepTimeoutError`.

- Run `date -u +%Y-%m-%dT%H:%M:%SZ` before any long-running work and at each major phase boundary to check the remaining time
- Do not start work that cannot finish, including its external side effects and the verdict publish, before the deadline
- If the work cannot finish before the deadline, follow the skill's rules for the procedure and the status, and output no status other than these candidates: {status_choices}

"""

    return f"""{skill_invocation_line(step)}

## Session start protocol
1. Read Issue {issue_context.issue_ref} and understand the current progress
2. Run git log --oneline -10 to check recent changes
3. Check the context variables below
4. Based on the above, do the work by following the skill's instructions

## Context variables
{header}

## Skill source
- Follow the skill files (`SKILL.md` and `_shared/`) under `{skill_root}`, the checkout that started this step. Read them by this absolute path, even after you move to `worktree_dir`
- A copy of these files in another checkout, such as `worktree_dir`, is a deliverable: read it to review, check, or edit it, but do not follow it as the procedure of this step. It may call commands that the running `kaji` does not have yet
- This rule covers only the skill files. Read the repository's own procedures (`AGENTS.md` and the documents it links) and run the quality gate where the skill tells you to
{principles_line}
## Output language
- Write the human-readable artifacts of this step in `{output_language}`: Issue comments, Issue and PR titles and bodies, design documents, and the verdict reason / evidence / suggestion
- Do not translate code, identifiers, commands, verdict status values, HTML markers, or machine-matched tokens
{heading_rules_line}
{deadline_section}## Output requirements
When the work is complete, always do the following.
`{verdict_target}` is the harness's completion trigger. Do not publish it until every external side effect of this step, such as posting the Issue comment, is complete.

1. Append the following `---VERDICT---` block to the end of the work-report Issue comment and finish posting it.
2. For compatibility, also print the same block to stdout:

---VERDICT---
{verdict_example}
---END_VERDICT---

Writing rules (notes outside the YAML):
- Write exactly one status: one of {status_choices}
- Always put a line break after `|` for reason / evidence / suggestion, and indent every line with the same 2 spaces. No escaping is needed even when the text contains `: `, `#`, quotes, `\\`, or line breaks
- When the status is ABORT or a BACK variant, suggestion is required (must not be empty). Otherwise, if it is not needed, you may leave nothing after `suggestion: |`

3. Finally, publish the same content with the following command. Do not write to `{verdict_target}` directly (the command validates and serializes the content and publishes only valid content atomically):

```bash
{publish_command}
```

- Replace `STATUS` with exactly one of {status_choices}
- Keep each value in the `--field=value` form and write the text as-is inside the `<<'{heredoc_delimiter}'` heredoc. No indentation or escaping is needed. Do not put a line that contains only `{heredoc_delimiter}` in the text
- If suggestion is not needed, use `--suggestion=""` (required for ABORT and BACK variants)
- exit 0: published (stdout shows `verdict published: ...`)
- exit 1: invalid input (status not among the candidates, empty reason / evidence, or empty suggestion for ABORT and BACK variants). Read stderr, fix the values, and rerun the same command
- exit 2 / 3: rerunning will not help (already published, broken environment, or I/O error). Do not hand-write `{verdict_target}`; report the stderr content and stop
"""
