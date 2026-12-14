# Distribution of official assets

[日本語版](distribution.ja.md)

How kaji selects the official workflows, skills, agent definitions, documents, and the profile template that its
wheel and sdist ship, and how the selection is checked (Issue #670).

## What ships, and where it comes from

The sources of truth stay where they are; nothing is copied into the repository.

| Asset | Source of truth | Installed path in the destination repository |
|---|---|---|
| Official workflows | `.kaji/wf/official/*.yaml` | same path |
| Skills | `.claude/skills/<name>/**` | same path |
| Agent definitions | `.claude/agents/<name>.md` | same path |
| kaji documents that skills instruct reading | `docs/<path>.md` | `.kaji/docs/<path>.md` |
| Profile template (initialization only) | `[profiles.<name>.tiers]` of `.kaji/config.toml` | not a file of its own: `kaji init` copies it into the new `.kaji/config.toml` on the first install (#584) |

`kaji_harness/distribution/allowlist.toml` is the one list that decides what ships. The build generates
`kaji_harness/distribution/data/` (git-ignored) into the build output only: `files/` (the assets; a leading dot
directory is stored without its dot), `profiles.toml`, and `index.json` (`schema`, `kaji_version`, `skills` for the
`.agents/skills/<name>` links, and every file's destination path and sha256).

At run time, `kaji_harness.distribution.load_bundle()` reads the installed data and checks every hash. An editable
install has no data (`BundleUnavailableError`); there is no fallback to the repository's sources. `kaji validate`,
`kaji run`, and resumes never import `kaji_harness.distribution`, so the profile template is never used implicitly
([ADR 014](../adr/014-workflow-step-tier-profiles.md) revision).

`kaji init` and `kaji update` ([Adopting kaji](../guides/adopting-kaji.md)) are the only readers of the bundled
data: only `kaji_harness/repo_init/` imports `kaji_harness.distribution`, and only `kaji_harness/commands/init.py`,
`kaji_harness/commands/update.py`, and `kaji_harness/doctor/` import `repo_init/` (fixed by
`tests/test_layer_imports.py`). `kaji doctor` uses only the pure
parts (required labels, the manifest model, remote URL parsing), imports neither `kaji_harness.distribution` nor
`repo_init.shared`, and never reads the bundled data; it compares a repository with its own `.kaji/manifest.json`. On the first install it writes every bundled file to its
installed path, creates the `.agents/skills/<name>` links listed in `skills`, and records the files (path and sha256,
as in `index.json`) and the links in `.kaji/manifest.json`
([configuration reference](../reference/configuration.md#files-written-by-kaji-init)). In a repository that already
has `.kaji/manifest.json`, `kaji init` does not read the bundled data, so an editable install can still set a
personal profile there. `kaji update` (#673) compares `.kaji/manifest.json`, the working tree, and the bundled data,
updates or removes only unedited managed paths, adds new ones where nothing exists, and rewrites the manifest last
([Updating kaji's assets](../guides/adopting-kaji.md#updating-kajis-assets)). It needs the bundled data, so an
editable install stops with exit 3.

## Selecting assets (editing the allowlist)

| Section | Rule |
|---|---|
| `[workflows] include` | Every `.kaji/wf/official/*.yaml`. Each `skill:` it uses must be shipped |
| `[skills] include` / `[skills.exclude]` | Every directory under `.claude/skills/` is in `include` or in exactly one exclude group (`starter`, `herdr`, `release`, `maintainer`, `custom`) |
| `[agents] include` / `exclude` | Every `.claude/agents/*.md` |
| `[docs]` | Every `docs/….md` path that a shipped Markdown file links to or mentions, in exactly one group (below) |
| `[profiles]` | The source file and the profile names in the template |
| `[forbidden]` | Skill names and path prefixes that must never ship (starter maintenance, Herdr, release; local settings, custom workflows, series) |

`[docs]` groups:

- `bundle`: a document that a shipped skill or document instructs reading (Read it, load it, or use it as the
  source of truth). It ships under `.kaji/docs/`, and its own references are classified the same way (the set is
  closed transitively).
- `reference`: an explanatory reference, kaji's own development guide, or a Japanese edition. Rewritten to the
  version-pinned URL `https://github.com/apokamo/kaji/blob/v<version>/<path>`.
- `destination`: a document of the destination repository itself (for example `docs/README.md`, `AGENTS.md`).
  Left as it is.
- `placeholder`: a format example (`docs/adr/NNNN-title.md`). Left as it is; no existence check.

When the build copies a shipped Markdown file, it rewrites links and `docs/` paths deterministically: a relative link
is resolved from the source path, mapped to the destination path, and made relative again (anchors are kept; a link
whose text still reaches the same file is left byte for byte), a `bundle` path becomes `.kaji/docs/…`, and a
`reference` path becomes the pinned URL. Other files are copied byte for byte. The sources are never rewritten.

Typical changes:

- A new skill: add it to `[skills] include` or to one exclude group. If it is used by an official workflow, include it.
- A skill that starts mentioning a kaji document: add the path to `[docs]`.
- An onboarding skill: add it to `[skills] include`. `kaji-onboard` (Issue #672) is included; it links
  `docs/guides/adopting-kaji.md`, which is in the `reference` group. The root `INSTALL.md` is read before kaji is
  installed and is not shipped.

## Checks

| When | Command | What stops |
|---|---|---|
| Every commit | `make check` (`tests/test_distribution_*.py` call `check_sources(<repo root>)`) | an unclassified skill / workflow / agent / document, a listed source that does not exist, a broken reference, a forbidden skill or path, a polluted profile template |
| Before a release | `make verify-packaging` | the sdist, the wheel from the tree, and the wheel from the sdist do not ship the same assets as `plan_bundle(<repo root>)` |
| PyPI publish | `.github/workflows/publish-pypi.yml` runs `scripts/verify_bundle.py` on `dist/` | same as above for the published files |

To list the problems directly:

```bash
source .venv/bin/activate
python -c "from pathlib import Path; from kaji_harness.distribution._builder import check_sources; print(*check_sources(Path('.')), sep='\n')"
```

To check a build by hand: `python scripts/verify_bundle.py --build` (add `--no-build-isolation --offline` to avoid
the network).

## Release and starter sync

- Release: run `make verify-packaging` before the release commit
  ([runbook](../operations/release/runbook.md#checking-the-bundled-assets-before-a-release)).
- Starter sync: compare the starter's official assets with `load_bundle()` of the target release
  ([starter-sync runbook](../operations/release/starter-sync-runbook.md#checking-the-starters-official-assets-against-the-release)).
  The starter and any plugin select from the same sources; do not keep a second list.
