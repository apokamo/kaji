# Stability and breaking changes

kaji is pre-1.0 and under active development. This page tells you which parts
of kaji can change, and what you are told when they do.

The policy behind this page is
[ADR 008](../adr/008-no-backward-compat-layer.md) (Japanese, internal). This
page restates it for users; it does not change it.

## No compatibility layers

kaji does not ship compatibility layers. It does not keep readers for old
formats, fallbacks to old behavior, or version branches. When a contract
changes, the old form stops working in the release that ships the change.

Instead, the policy requires each breaking change to be announced with enough
information for you to check whether you are affected and to migrate (see
[How breaking changes are announced](#how-breaking-changes-are-announced)).

Fail-safe stops are not compatibility layers and stay in place. For example,
when kaji cannot tell whether an operation is safe, it stops with `ABORT`
instead of overwriting.

## What can change before 1.0

Any of the following surfaces can change in a breaking way:

| Surface | Examples |
|---------|----------|
| CLI | `kaji` subcommands, options, arguments, exit codes, and `--json` output |
| Workflow YAML | the schema of `.kaji/wf/**/*.yaml`: steps, transitions, cycles, and allowed keys |
| Verdict format | `verdict.yaml`, verdict statuses, `kaji verdict publish`, and the verdict marker that skills put on the first line of issue comments |
| Skill contracts | what a skill under `.claude/skills/` must read, post, or call so that other skills and the harness can find its result |
| Configuration | sections, keys, defaults, and overlays of `.kaji/config.toml` |

Files under the artifacts directory (`.kaji-artifacts/` by default), such as
`run.log` and `result.json`, are records for diagnosis. Their layout can also
change. To check run state from scripts, use `kaji status --json <issue>...`
or `kaji status --json --series <series-id>` (see
[Run Status](../cli-guides/run-status.md)) instead of reading those files. Its
JSON output carries a `schema_version`; the Run Status page describes when
that number is raised.

Skills are expected to be customized in your repository. For that reason, a
migration is described in terms of the contract that changed, not only as
"copy the new file".

## How breaking changes are announced

ADR 008 requires each breaking change to be listed under
`### BREAKING CHANGE` in [CHANGELOG.md](../../CHANGELOG.md) and in the GitHub
Release notes of the release that ships it, with three parts:

1. **Broken contract**: what stops working, and what it relied on.
2. **How to check whether you are affected**: a way to check your repository,
   ideally a single command such as a `grep`.
3. **Migration**: what to do. If you have not customized the affected files,
   copying the upstream version is enough. If you have, the entry explains the
   contract change and points to the upstream commit or PR, so that you can
   port the diff to your own version.

The maintainer's release procedure checks that every `### BREAKING CHANGE`
entry has all three parts before the release is published.

That is the requirement, not a record that every past change was filed this
way. Some contract changes have been listed in other sections. For example,
v0.27.0 listed under `### Added` the shared rebuttal rules (#591): from that
release, `kaji-i-doc-fix` requires a table of remaining findings that the review
report format of v0.26.0 did not have, and `kaji-i-doc-verify` requires the new
disposition table. When you upgrade, read the whole entry of each release, not
only its `### BREAKING CHANGE` section.

So far, every release with a `### BREAKING CHANGE` section has been a minor
release (`0.Y.0`). This describes current practice, not a guarantee.

## Upgrading

1. Check the latest release on [PyPI](https://pypi.org/project/kaji/) and your
   installed version with `"$(uv tool dir --bin)/kaji" --version`. A plain
   `kaji --version` shows the first `kaji` on your `PATH`, which can be another
   installation.
2. Read the entries of every release between your version and the new one in
   [CHANGELOG.md](../../CHANGELOG.md), including sections other than
   `### BREAKING CHANGE`. Run the check of each `### BREAKING CHANGE` entry,
   and see whether contract changes listed in other sections touch files you
   have customized.
3. Do the migration steps that must happen before the upgrade. Follow the
   order each migration gives. For example, v0.23.0 asked you to move the
   `.kaji/issues/` Issues you still need to GitHub Issues before upgrading,
   because that release no longer reads them.
4. Upgrade:
   - a normal installation: `uv tool upgrade kaji`
   - a pinned installation (for example `uv tool install kaji==<version>`):
     `uv tool upgrade kaji` prints `Nothing to upgrade` and keeps the pinned
     version. Run `uv tool install kaji@latest`, or
     `uv tool install kaji==<version>` for a specific version, instead.
5. Check the version again with `"$(uv tool dir --bin)/kaji" --version`.
6. Do the remaining migration steps that apply to you.

[Update kaji](../../README.md#update-kaji) in the README has the details.

To stay on a known version, install a pinned version such as
`uv tool install kaji==<version>`.

## When this policy changes

ADR 008 is revised when its premises change, for example if kaji starts to
provide a public API. This page is updated with it.
