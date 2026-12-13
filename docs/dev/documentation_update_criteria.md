# Documentation Update Criteria

[日本語版](documentation_update_criteria.ja.md)

Criteria for deciding in each phase whether docs need to be updated.

## What to check in each phase

| Phase | What to check |
|----------|----------|
| design | List the candidate affected documents in the design document |
| review-design | Check that the impact assessment is neither excessive nor missing anything |
| implement | Re-check whether docs need updating against the implementation diff |
| review-code | Check that no docs updates are missing for the diff |
| final-check | Finalize that the docs to include in the PR are all present |

## Cases that often require an update

- A workflow or operating procedure changes
- The source of truth for a quality gate or a command (`make check` / `make verify-docs`, etc.) changes
- The responsibilities or transitions of a skill change
- How docs-only / dev workflows are used changes
- The design document promotion rules or the responsibilities of permanent docs change
- CLI arguments or output (`kaji run` / `kaji validate`, etc.) change
- The architecture, module structure, or dependencies change
- Conventions (coding conventions, commit conventions, etc.) change

## Guide to documents to update

| Document | Main update triggers |
|-------------|----------------|
| `AGENTS.md` | Changes to always-apply rules, instructions for agents, or tool settings |
| `docs/ARCHITECTURE.md` | Changes to module structure, dependencies, or data flow |
| `docs/adr/` | Important technology choices and policy decisions |
| `docs/cli-guides/` | Adding, changing, or removing CLI commands |
| `docs/dev/` | Changes to the development workflow, procedures, or conventions |
| `docs/guides/` | Changes to operations guides or procedures |
| `docs/reference/python/` | Changes to the Python coding conventions |

## Cases that are easy to judge as not requiring an update

- A minor fix only inside the implementation, with external specifications and operations unchanged
- Only test code is added, with no change to referenced procedures
- The existing docs already describe the current state accurately

## Cases where docs-only should stop

- Consistency cannot be achieved with docs alone, and code, configuration, or test changes are needed
- Writing it in docs would contradict the current implementation
- The workflow definitions and the actual behavior have drifted apart, and updating skills / YAML is unavoidable

## Relation to the "Affected documents" table in the design document

The "Affected documents" table in the design document is a prediction made at design time. `/kaji-i-dev-final-check` finalizes it based on the actual changes after implementation.

## Syncing quickrefs with the source of truth

A quickref is limited to the minimum discipline needed every time and to pointers of the form "situation → source of truth section"; it is not the source of truth for detailed rules, exceptions, or thresholds.

- For changes that alter the headings, paths, norms, or commands of source-of-truth docs, audit the pointers and minimum discipline of the quickrefs that refer to them in the same change
- When changing a normative statement in a quickref, update the corresponding source-of-truth docs first and make the quickref follow
- Do not duplicate the same rule text in a quickref and in the source of truth. Put only short invariants and when to read in the quickref
- In addition to the link check, confirm in review that each pointer points to the intended source-of-truth section

The current quickref for implementation is [implement-quickref.md](./implement-quickref.md). The sync responsibility lies with whoever changes docs or skills involved in `/kaji-issue-implement`, `/kaji-issue-review-code`, or `/kaji-i-dev-final-check`.
