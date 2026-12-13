# Starter snapshot {{ starter_tag }}

## Corresponding kaji Release

{{ kaji_release_url }} (`{{ target_kaji_release }}`)

## Applied changes

{{ applied_changes }}

## Changes marked N/A and why

{{ not_applicable_changes }}

## BREAKING change handling

{{ breaking_change_migrations }}

## Verification evidence

- review PASS: {{ review_comment_url }}
- candidate SHA: `{{ candidate_sha }}`
- quality gate: {{ quality_gate_result }}

## How to use the snapshot

This tag / GitHub Release is a maintenance and audit marker that shows the corresponding kaji version. Users take the current template
of the default branch through the repository's `Use this template`. It is not a bootstrap path dedicated to past tags,
and not an update channel for consumer repositories already generated.
