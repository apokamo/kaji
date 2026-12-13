# Starter change classification guide

Read this reference after `kaji-update-starter` has gathered the primary sources for the starting point and the target.

## What to examine

- Compare every CHANGELOG item, commit, and changed path between the kaji Releases, and build a list with nothing missing.
- Check BREAKING CHANGE, skills, workflows, config, docs, dependency source, and lockfile one by one.
- The starting point is only the latest published starter Release tag. Do not fall back to a pin or an arbitrary commit.
- Also include starter-fix Issues (kaji Issues that ask for a starter-specific fix with no original change on the kaji side) in
  what you examine. Take all open Issues with the `starter-fix` label whose `starter_repo: owner/repo` line in the body exactly matches
  the `starter_repo` of the tracking Issue. Find them only by the label and the body line,
  with no string search on the title (to avoid misses and duplicates caused by title edits).

## 3 categories

| Category | Criterion | Required evidence |
|---|---|---|
| (1) Apply to the starter | The behavior or operational assets of a repository generated from the template change | Target paths, how it was ported, the check on the candidate |
| (2) Absorbed by the package update | Self-contained within the kaji package; template assets do not change | The package boundary and dependency / lock consistency |
| (3) Not needed in the starter | kaji maintainer only, internal CI, assets too much for the starter | Why it is not needed. N/A without a reason is forbidden |

Do not put the same change in more than one category; give every examined item exactly one category. The 3 maintainer-only
starter skills are always category (3). Do not end the classification with only a dependency pin / lockfile update.

### Classifying starter-fix Issues

- When a starter-fix Issue is classified as category (1), the required evidence is these 3 points: the Issue number, the target paths,
  and the items of the Issue's completion criteria that were checked on the candidate.
- A fix already included in the starting point starter Release is category (3) (already applied), with the basis that it is included
  (such as the content of the target paths on the starting point tag) as the reason. Category (3) without a reason is forbidden.
- Do not close starter-fix Issues. A person closes them after publication and the post-check (runbook).

## Candidate report

Attach to the category table the target tag, the base SHA of remote main, the candidate SHA of the local main HEAD, and the quality gate run and
its result. An N/A candidate meets all of: category (1) is empty, 0 unpushed commits, and base SHA == candidate SHA.
