# Starter update review rubric

Read this rubric after the reviewer has built an independent list of changes from the primary sources. Review without modifying anything.

## Completeness

- The independent list and the updater's list correspond item by item, and each change has one of the 3 categories and a specific basis.
- Nothing is missing from BREAKING CHANGE, skills, workflows, config, or docs.
- The dependency source and lockfile are consistent with the target kaji version.
- Every independently rebuilt starter-fix Issue (open, `starter-fix` label, the `starter_repo:` line in the body
  matches exactly) is in the category table. Category (1) has the Issue number, the target paths, and the completion criteria checked on the candidate;
  category (3) (already applied) has the basis that it is included in the starting point.

## Excess and cleanliness

- Assets absorbed by the package update or kaji maintainer-only assets are not copied in excess.
- A category (1) change with no basis in the diff between kaji Releases is allowed only when it corresponds to a starter-fix Issue above.
  A change with no corresponding Issue, or a change beyond the target paths of the Issue, is excess copying.
- `kaji-update-starter` / `kaji-review-starter-update` / `kaji-release-starter` are not mixed into the template payload.
- There is no release operation information or secret that consumers do not need after the template is generated.

## Evidence and identity

- The quality gate is resolved from the target repository itself, and its result corresponds to the candidate SHA.
- The target tag, base SHA, and candidate SHA match what is actually observed.
- An N/A candidate meets: category (1) empty, 0 unpushed commits, base == candidate.

If there is even one Must Fix, do not PASS. Do not fix files during the review; name the specific step to rerun.
