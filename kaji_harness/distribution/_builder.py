"""配布資材の選定・検査・生成（Issue #670、保守者とビルドフック用）。

allowlist（``kaji_harness/distribution/allowlist.toml``）と正本（``.kaji/wf/official/``、
``.claude/skills/``、``.claude/agents/``、``docs/``、``.kaji/config.toml``）から、wheel / sdist に
入れる配布データを決める。ビルドフック（``setup.py``）からも import されるため、import してよいのは
標準ライブラリ、pydantic、``kaji_harness.errors`` だけ（pyyaml を使わない）。
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)

from kaji_harness.distribution import (
    FILES_DIRNAME,
    INDEX_FILENAME,
    PROFILES_FILENAME,
    storage_path_for,
)
from kaji_harness.errors import AllowlistError, DistributionError

ALLOWLIST_RELPATH = "kaji_harness/distribution/allowlist.toml"
SKILLS_ROOT = ".claude/skills"
AGENTS_ROOT = ".claude/agents"
WORKFLOWS_ROOT = ".kaji/wf/official"
DOCS_ROOT = "docs"
INSTALLED_DOCS_ROOT = ".kaji/docs"
REFERENCE_URL_BASE = "https://github.com/apokamo/kaji/blob"
PROFILES_HEADER = (
    "# kaji profile template (initialization only).\n"
    "# Generated from the [profiles] tables of kaji's own .kaji/config.toml at build time.\n"
    "# kaji never reads this file when it validates, runs, or resumes a workflow:\n"
    "# copy the tables you need into your .kaji/config.toml.\n"
)

ProblemKind = Literal[
    "missing_source",
    "unclassified",
    "ambiguous",
    "unclassified_doc",
    "broken_reference",
    "forbidden",
    "template_contamination",
]

_NAME_PATTERN = r"^[a-z0-9_][a-z0-9_-]*$"
_PATH_PATTERN = r"^[A-Za-z0-9_.\-/]+$"


def _check_repo_path(value: str) -> str:
    """repo 相対の POSIX パスであること（絶対パス・``..``・空の要素を拒む）。"""
    parts = value.split("/")
    if value.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"not a normalized repository-relative path: {value!r}")
    return value


Name = Annotated[str, StringConstraints(pattern=_NAME_PATTERN)]
RepoPath = Annotated[
    str, StringConstraints(pattern=_PATH_PATTERN), AfterValidator(_check_repo_path)
]

_MD_LINK_RE = re.compile(r"\]\((?P<target>[^)\s]+)\)")
_DOC_PATH_RE = re.compile(r"(?<![A-Za-z0-9_./-])docs/[A-Za-z0-9_./-]*?[A-Za-z0-9_-]\.md")
_ASSET_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])\.claude/(?P<kind>skills|agents)/(?P<name>[A-Za-z0-9_-]+)"
    r"(?P<suffix>\.md)?"
)
_SKILL_LINE_RE = re.compile(r"^\s*skill:\s*['\"]?(?P<name>[A-Za-z0-9_-]+)['\"]?\s*(?:#.*)?$")
_URL_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_CODE_RE = re.compile(
    r"^(?P<fence>```|~~~).*?^(?P=fence)[ \t]*$|`[^`\n]*`", re.DOTALL | re.MULTILINE
)


# --------------------------------------------------------------------------------------------
# allowlist（保守者が書く TOML。Pydantic で検証する外部入力）
# --------------------------------------------------------------------------------------------
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WorkflowsSection(_Strict):
    """``[workflows]``: 同梱する公式 workflow。"""

    include: tuple[RepoPath, ...]


class SkillsSection(_Strict):
    """``[skills]``: 同梱する skill と、除外理由の区分ごとの除外 skill。"""

    include: tuple[Name, ...]
    exclude: dict[Name, tuple[Name, ...]] = Field(default_factory=dict)


class AgentsSection(_Strict):
    """``[agents]``: 同梱する agent 定義と除外する agent 定義。"""

    include: tuple[RepoPath, ...]
    exclude: tuple[RepoPath, ...] = ()


class DocsSection(_Strict):
    """``[docs]``: 同梱資材が参照する kaji 文書の区分。"""

    bundle: tuple[RepoPath, ...] = ()
    reference: tuple[RepoPath, ...] = ()
    destination: tuple[RepoPath, ...] = ()
    placeholder: tuple[RepoPath, ...] = ()


class ProfilesSection(_Strict):
    """``[profiles]``: 初期化専用のプロファイル雛形の元と、含めるプロファイル。"""

    source: RepoPath
    include: tuple[Name, ...]


class ForbiddenSection(_Strict):
    """``[forbidden]``: 決して同梱しない skill 名とパスの前方一致。"""

    skills: tuple[Name, ...] = ()
    paths: tuple[str, ...] = ()


class DistributionAllowlist(_Strict):
    """配布 allowlist 全体。"""

    schema_version: Literal[1] = Field(alias="schema")
    workflows: WorkflowsSection
    skills: SkillsSection
    agents: AgentsSection
    docs: DocsSection
    profiles: ProfilesSection
    forbidden: ForbiddenSection


def parse_allowlist(text: str, path: Path) -> DistributionAllowlist:
    """allowlist の TOML 文字列を検証する。

    Raises:
        AllowlistError: TOML として読めない、または検証に通らない。
    """
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise AllowlistError(path, f"not valid TOML: {exc}", exc) from exc
    try:
        return DistributionAllowlist.model_validate(raw)
    except ValidationError as exc:
        raise AllowlistError(path, str(exc), exc) from exc


def load_allowlist(repo_root: Path) -> DistributionAllowlist:
    """``repo_root`` の allowlist を読む。

    Raises:
        AllowlistError: 読めない、または検証に通らない。
    """
    path = repo_root / ALLOWLIST_RELPATH
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AllowlistError(path, f"cannot read: {exc}", exc) from exc
    return parse_allowlist(text, path)


# --------------------------------------------------------------------------------------------
# 内部構造（検証済みデータを受ける）
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class BundleProblem:
    """``check_sources`` が見つけた問題 1 件。"""

    kind: ProblemKind
    subject: str
    detail: str

    def __str__(self) -> str:
        return f"{self.kind}: {self.subject}: {self.detail}"


@dataclass(frozen=True)
class PlannedFile:
    """配布する 1 ファイル。``path`` は導入先の repo 相対パス、``source`` は正本の repo 相対パス。"""

    path: str
    source: str
    content: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


@dataclass(frozen=True)
class BundlePlan:
    """配布データの全体。``problems`` が空でなければ書き出してはならない。"""

    kaji_version: str
    skills: tuple[str, ...]
    files: tuple[PlannedFile, ...]
    profiles_template: str
    problems: tuple[BundleProblem, ...]


# --------------------------------------------------------------------------------------------
# パスの対応
# --------------------------------------------------------------------------------------------
def install_path_for(source: str) -> str:
    """正本の repo 相対パスを導入先の repo 相対パスに写す（``docs/<x>`` → ``.kaji/docs/<x>``）。"""
    if source.startswith(f"{DOCS_ROOT}/"):
        return f"{INSTALLED_DOCS_ROOT}/{source[len(DOCS_ROOT) + 1 :]}"
    return source


def install_path_from_storage(storage_path: str) -> str:
    """``storage_path_for`` の逆。配布データの資材はすべて先頭がドットディレクトリ。"""
    prefix = f"{FILES_DIRNAME}/"
    if not storage_path.startswith(prefix):
        raise ValueError(f"not a storage path: {storage_path}")
    return f".{storage_path[len(prefix) :]}"


def reference_url(source: str, kaji_version: str) -> str:
    """``reference`` 区分の文書の版固定 URL。"""
    return f"{REFERENCE_URL_BASE}/v{kaji_version}/{source}"


# --------------------------------------------------------------------------------------------
# Markdown の参照の抽出と変換
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class DocsClassification:
    """``[docs]`` 区分の検索用の表。"""

    bundle: frozenset[str]
    reference: frozenset[str]
    destination: frozenset[str]
    placeholder: frozenset[str]

    @classmethod
    def from_section(cls, section: DocsSection) -> DocsClassification:
        return cls(
            bundle=frozenset(section.bundle),
            reference=frozenset(section.reference),
            destination=frozenset(section.destination),
            placeholder=frozenset(section.placeholder),
        )

    def kind_of(self, path: str) -> str | None:
        for kind in ("bundle", "reference", "destination", "placeholder"):
            if path in getattr(self, kind):
                return kind
        return None


def split_anchor(target: str) -> tuple[str, str]:
    """リンク先を ``(パス, アンカー)`` に分ける。アンカーは ``#`` を含む（無ければ空）。"""
    path, sep, anchor = target.partition("#")
    return path, f"{sep}{anchor}"


def resolve_link(source: str, target_path: str) -> str | None:
    """リンク元の repo 相対パスからの相対リンクを repo 相対パスに解決する。repo の外なら None。"""
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(source), target_path))
    if joined == ".." or joined.startswith("../") or joined.startswith("/"):
        return None
    return joined


def is_relative_link(target: str) -> bool:
    """URL・アンカーだけ・絶対パスではない相対リンクか。"""
    return not (target.startswith(("#", "/", "<")) or _URL_SCHEME_RE.match(target))


def relative_link(from_install_path: str, to_install_path: str) -> str:
    """導入先パス同士の相対リンク。"""
    return posixpath.relpath(to_install_path, posixpath.dirname(from_install_path) or ".")


@dataclass
class _Transformer:
    """1 つの Markdown ファイルの参照を検査し、導入先向けに変換する。"""

    source: str
    install_map: dict[str, str]
    directories: frozenset[str]
    docs: DocsClassification
    kaji_version: str
    problems: list[BundleProblem]

    def run(self, text: str) -> str:
        text = _sub_outside_code(_MD_LINK_RE, self._link, text)
        text = _DOC_PATH_RE.sub(self._doc_path, text)
        for match in _ASSET_PATH_RE.finditer(text):
            self._check_asset_path(match)
        return text

    def _problem(self, kind: ProblemKind, detail: str) -> None:
        self.problems.append(BundleProblem(kind, self.source, detail))

    def _link(self, match: re.Match[str]) -> str:
        target = match.group("target")
        if not is_relative_link(target):
            return match.group(0)
        target_path, anchor = split_anchor(target)
        if not target_path:
            return match.group(0)
        resolved = resolve_link(self.source, target_path)
        if resolved is None:
            self._problem("broken_reference", f"link {target} leaves the repository")
            return match.group(0)
        new = self._map_link_target(target_path, resolved)
        if new is None:
            return match.group(0)
        return f"]({new}{anchor})"

    def _map_link_target(self, target_path: str, resolved: str) -> str | None:
        """リンク先の正本パスを、リンク元の導入先パスから見た相対パス（または URL）に写す。

        写像後も同じ文字列で同じ導入先に届くなら、元の文字列を保つ（バイト一致）。
        """
        own_install = self.install_map[self.source]
        if resolved in self.install_map:
            dest: str | None = self.install_map[resolved]
        elif resolved in self.directories:
            dest = install_path_for(resolved)
        else:
            kind = self.docs.kind_of(resolved)
            if kind == "reference":
                return reference_url(resolved, self.kaji_version)
            dest = resolved if kind in ("destination", "placeholder") else None
        if dest is None:
            if resolved.startswith(f"{DOCS_ROOT}/") and resolved.endswith(".md"):
                self._problem(
                    "unclassified_doc", f"link {target_path} -> {resolved} is not in [docs]"
                )
            else:
                self._problem(
                    "broken_reference", f"link {target_path} -> {resolved} is not bundled"
                )
            return None
        if resolve_link(own_install, target_path) == dest:
            return target_path
        trailing = "/" if target_path.endswith("/") else ""
        return relative_link(own_install, dest) + trailing

    def _doc_path(self, match: re.Match[str]) -> str:
        path = match.group(0)
        kind = self.docs.kind_of(path)
        if kind == "bundle":
            return install_path_for(path)
        if kind == "reference":
            return reference_url(path, self.kaji_version)
        if kind is None:
            self._problem("unclassified_doc", f"path {path} is not in [docs]")
        return path

    def _check_asset_path(self, match: re.Match[str]) -> None:
        kind, name, suffix = match.group("kind"), match.group("name"), match.group("suffix") or ""
        if kind == "skills":
            path = f"{SKILLS_ROOT}/{name}"
            if path not in self.directories:
                self._problem("broken_reference", f"path {path} is not a bundled skill")
        elif suffix:
            path = f"{AGENTS_ROOT}/{name}{suffix}"
            if path not in self.install_map:
                self._problem("broken_reference", f"path {path} is not a bundled agent")


def _sub_outside_code(
    pattern: re.Pattern[str], repl: Callable[[re.Match[str]], str], text: str
) -> str:
    """コードブロックとインラインコードの外だけで置換する（コード中の ``](...)`` はリンクではない）。"""
    out: list[str] = []
    pos = 0
    for code in _CODE_RE.finditer(text):
        out.append(pattern.sub(repl, text[pos : code.start()]))
        out.append(code.group(0))
        pos = code.end()
    out.append(pattern.sub(repl, text[pos:]))
    return "".join(out)


def transform_markdown(
    source: str,
    text: str,
    *,
    install_map: dict[str, str],
    directories: frozenset[str],
    docs: DocsClassification,
    kaji_version: str,
) -> tuple[str, list[BundleProblem]]:
    """同梱する Markdown の参照を検査し、導入先向けに変換した本文と問題の一覧を返す。

    相対リンクは正本パスで解決し、導入先パスからの相対パスに作り直す（アンカーは保持）。
    本文の ``docs/….md`` は ``bundle`` なら ``.kaji/docs/…``、``reference`` なら版固定 URL にする。
    """
    problems: list[BundleProblem] = []
    transformer = _Transformer(source, install_map, directories, docs, kaji_version, problems)
    return transformer.run(text), problems


# --------------------------------------------------------------------------------------------
# プロファイル雛形
# --------------------------------------------------------------------------------------------
def _toml_string(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    return json.dumps(str(value), ensure_ascii=False)


def build_profiles_template(
    source_text: str, include: Iterable[str]
) -> tuple[str, list[BundleProblem]]:
    """``.kaji/config.toml`` の本文から ``[profiles.<name>.tiers]`` の表だけを取り出す。"""
    problems: list[BundleProblem] = []
    try:
        raw = tomllib.loads(source_text)
    except tomllib.TOMLDecodeError as exc:
        problems.append(BundleProblem("template_contamination", "profiles", f"bad TOML: {exc}"))
        return PROFILES_HEADER, problems
    profiles = raw.get("profiles", {})
    lines = [PROFILES_HEADER]
    for name in include:
        profile = profiles.get(name) if isinstance(profiles, dict) else None
        tiers = profile.get("tiers") if isinstance(profile, dict) else None
        if not isinstance(tiers, dict) or not tiers:
            problems.append(
                BundleProblem("template_contamination", name, "profile not found in source")
            )
            continue
        lines.append(f"\n[profiles.{name}.tiers]\n")
        for tier, mapping in tiers.items():
            if not isinstance(mapping, dict):
                problems.append(
                    BundleProblem("template_contamination", f"{name}.{tier}", "tier is not a table")
                )
                continue
            fields = ", ".join(f"{key} = {_toml_string(val)}" for key, val in mapping.items())
            lines.append(f"{json.dumps(tier)} = {{ {fields} }}\n")
    template = "".join(lines)
    problems.extend(check_profiles_template(template, include))
    return template, problems


def check_profiles_template(template: str, include: Iterable[str]) -> list[BundleProblem]:
    """雛形が ``[profiles.<指定名>.tiers]`` 以外を持たないことを確かめる。"""
    expected = list(include)
    try:
        raw = tomllib.loads(template)
    except tomllib.TOMLDecodeError as exc:
        return [BundleProblem("template_contamination", "profiles", f"bad TOML: {exc}")]
    problems = [
        BundleProblem("template_contamination", key, "table other than [profiles]")
        for key in raw
        if key != "profiles"
    ]
    profiles = raw.get("profiles", {})
    for name, body in profiles.items():
        if name not in expected:
            problems.append(BundleProblem("template_contamination", name, "unexpected profile"))
        elif not isinstance(body, dict) or set(body) != {"tiers"}:
            problems.append(BundleProblem("template_contamination", name, "only tiers allowed"))
    return problems


# --------------------------------------------------------------------------------------------
# 選定
# --------------------------------------------------------------------------------------------
def extract_workflow_skills(text: str) -> list[str]:
    """workflow YAML の ``skill:`` 参照を行単位で取り出す（ビルド環境では pyyaml を使わない）。"""
    return [m.group("name") for line in text.splitlines() if (m := _SKILL_LINE_RE.match(line))]


def read_kaji_version(repo_root: Path) -> str:
    """``pyproject.toml`` の ``[project] version``。"""
    raw = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    version = raw.get("project", {}).get("version")
    if not isinstance(version, str):
        raise AllowlistError(repo_root / "pyproject.toml", "[project] version is missing")
    return version


def _files_under(repo_root: Path, rel_dir: str) -> list[str]:
    base = repo_root / rel_dir
    return sorted(
        p.relative_to(repo_root).as_posix()
        for p in base.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc")
    )


def _classify_names(
    present: Iterable[str],
    include: Iterable[str],
    exclude: Iterable[str],
    what: str,
) -> list[BundleProblem]:
    include_set, exclude_list = set(include), list(exclude)
    problems: list[BundleProblem] = []
    seen: set[str] = set()
    for name in exclude_list:
        if name in seen or name in include_set:
            problems.append(BundleProblem("ambiguous", name, f"{what} listed more than once"))
        seen.add(name)
    for name in sorted(set(present)):
        if name not in include_set and name not in seen:
            problems.append(BundleProblem("unclassified", name, f"{what} is not in the allowlist"))
    for name in sorted(include_set | seen):
        if name not in set(present):
            problems.append(BundleProblem("missing_source", name, f"{what} does not exist"))
    return problems


def _duplicates(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    dups: list[str] = []
    for item in items:
        if item in seen:
            dups.append(item)
        seen.add(item)
    return dups


def plan_bundle(repo_root: Path) -> BundlePlan:
    """allowlist と正本から、配る全ファイル・ハッシュ・プロファイル雛形と問題の一覧を決める。

    Raises:
        AllowlistError: allowlist や ``pyproject.toml`` が読めない、検証に通らない。
    """
    allow = load_allowlist(repo_root)
    version = read_kaji_version(repo_root)
    problems: list[BundleProblem] = []

    # skills / agents / workflows の分類
    skills_dir = repo_root / SKILLS_ROOT
    present_skills = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
    exclude_names = [n for names in allow.skills.exclude.values() for n in names]
    problems += [
        BundleProblem("ambiguous", n, "skill listed more than once in include")
        for n in _duplicates(allow.skills.include)
    ]
    problems += _classify_names(present_skills, allow.skills.include, exclude_names, "skill")
    present_agents = sorted(
        p.relative_to(repo_root).as_posix() for p in (repo_root / AGENTS_ROOT).glob("*.md")
    )
    problems += _classify_names(
        present_agents, allow.agents.include, allow.agents.exclude, "agent definition"
    )
    present_workflows = sorted(
        p.relative_to(repo_root).as_posix() for p in (repo_root / WORKFLOWS_ROOT).glob("*.yaml")
    )
    problems += _classify_names(present_workflows, allow.workflows.include, [], "official workflow")

    # [docs] 区分の重複
    doc_groups = allow.docs.model_dump()
    all_docs = [path for group in doc_groups.values() for path in group]
    problems += [
        BundleProblem("ambiguous", path, "document is in more than one [docs] group")
        for path in sorted(set(_duplicates(all_docs)))
    ]

    # [forbidden]
    for name in allow.skills.include:
        if name in allow.forbidden.skills:
            problems.append(BundleProblem("forbidden", name, "forbidden skill is included"))

    included_skills = [n for n in allow.skills.include if n in present_skills]
    sources: list[str] = []
    sources += [p for p in allow.workflows.include if (repo_root / p).is_file()]
    for name in included_skills:
        sources += _files_under(repo_root, f"{SKILLS_ROOT}/{name}")
    sources += [p for p in allow.agents.include if (repo_root / p).is_file()]
    for doc in allow.docs.bundle:
        if (repo_root / doc).is_file():
            sources.append(doc)
        else:
            problems.append(BundleProblem("broken_reference", doc, "bundle document not found"))
    # reference は版固定 URL に変換するので、その URL の先（正本）が実在することを確かめる。
    # destination / placeholder は導入先で用意される文書なので実在を要求しない。
    problems += [
        BundleProblem("broken_reference", doc, "reference document not found")
        for doc in allow.docs.reference
        if not (repo_root / doc).is_file()
    ]
    for path in sources:
        if any(path.startswith(prefix) for prefix in allow.forbidden.paths):
            problems.append(BundleProblem("forbidden", path, "forbidden path is included"))

    install_map = {src: install_path_for(src) for src in sources}
    directories = _all_parent_dirs(sources)
    docs = DocsClassification.from_section(allow.docs)

    # workflow の skill: 参照
    for wf in allow.workflows.include:
        wf_path = repo_root / wf
        if not wf_path.is_file():
            continue
        for skill in extract_workflow_skills(wf_path.read_text(encoding="utf-8")):
            if skill not in included_skills:
                problems.append(
                    BundleProblem("broken_reference", wf, f"skill {skill} is not bundled")
                )

    files: list[PlannedFile] = []
    for src in sources:
        content = (repo_root / src).read_bytes()
        if src.endswith(".md"):
            text, found = transform_markdown(
                src,
                content.decode("utf-8"),
                install_map=install_map,
                directories=directories,
                docs=docs,
                kaji_version=version,
            )
            problems += found
            content = text.encode("utf-8")
        files.append(PlannedFile(install_map[src], src, content))

    source_text = (repo_root / allow.profiles.source).read_text(encoding="utf-8")
    template, template_problems = build_profiles_template(source_text, allow.profiles.include)
    problems += template_problems

    return BundlePlan(
        kaji_version=version,
        skills=tuple(included_skills),
        files=tuple(sorted(files, key=lambda f: f.path)),
        profiles_template=template,
        problems=tuple(problems),
    )


def _all_parent_dirs(sources: Iterable[str]) -> frozenset[str]:
    dirs: set[str] = set()
    for src in sources:
        parent = posixpath.dirname(src)
        while parent:
            dirs.add(parent)
            parent = posixpath.dirname(parent)
    return frozenset(dirs)


def check_sources(repo_root: Path) -> list[BundleProblem]:
    """正本と allowlist を検査し、問題の一覧を返す（空なら配布できる）。

    Raises:
        AllowlistError: allowlist が読めない、検証に通らない。
    """
    return list(plan_bundle(repo_root).problems)


# --------------------------------------------------------------------------------------------
# 書き出し
# --------------------------------------------------------------------------------------------
def index_document(plan: BundlePlan) -> dict[str, object]:
    """``index.json`` の内容。"""
    return {
        "schema": 1,
        "kaji_version": plan.kaji_version,
        "skills": list(plan.skills),
        "files": [{"path": f.path, "sha256": f.sha256} for f in plan.files],
    }


def write_bundle(plan: BundlePlan, out_dir: Path) -> None:
    """配布データを ``out_dir``（``kaji_harness/distribution/data`` に当たる場所）に書く。

    Raises:
        DistributionError: ``plan`` に問題が残っている。
    """
    if plan.problems:
        listed = "\n".join(f"  - {p}" for p in plan.problems)
        raise DistributionError(f"distribution sources have problems:\n{listed}")
    for f in plan.files:
        target = out_dir / storage_path_for(f.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(f.content)
    (out_dir / PROFILES_FILENAME).write_text(plan.profiles_template, encoding="utf-8")
    (out_dir / INDEX_FILENAME).write_text(
        json.dumps(index_document(plan), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


__all__ = [
    "ALLOWLIST_RELPATH",
    "BundlePlan",
    "BundleProblem",
    "DistributionAllowlist",
    "PlannedFile",
    "check_sources",
    "install_path_for",
    "install_path_from_storage",
    "load_allowlist",
    "parse_allowlist",
    "plan_bundle",
    "storage_path_for",
    "transform_markdown",
    "write_bundle",
]
