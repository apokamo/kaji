# Incident investigation report: #<incident_issue_id>

<!--
Investigation artifact template (kaji Layer 2. Issue #305 / EPIC #303 decisions A, B, D).
- Write the report in the output language (.claude/skills/_shared/output-language.md); the headings below are the English names.
- The required section headings (Metadata / Readable summary / Conclusion / Evidence / Rejected hypotheses / Missing evidence) and
  the vocabulary of the 6 conclusion values are fixed by tests (tests/workflows/test_incident_workflow.py).
- The conclusion (investigation result) and the review verdict (PASS/RETRY/ABORT) are separate axes (#303 decision D).
  Even when the conclusion is INCONCLUSIVE, the review verdict can be PASS if the write-up is sufficient.
- `risk-accepted` is a human-only term. It is not part of this artifact's output vocabulary.
- Log quotes must be sanitized (tokens, credentials, and secret URLs masked).
-->

## Metadata

- Target incident issue: #<incident_issue_id>
- run_ids investigated: <run_id, ...>
- Recurrence count N: <number of unique run_ids in the occurrence markers>
- Proposer model: <model ID running the investigate step>
- Reviewer model: <added by kaji-incident-review>
- Review route: <subagent | main-session (added by kaji-incident-review)>
- Model degradation: <yes / no> (reason: <how it degraded. "yes" when the proposer and the reviewer are the same model>)
- Model value source: <self-reported | configured>

## Readable summary

(2 to 3 sentences. A plain summary for people; more readable than the template-generated filing body)

## Conclusion

- conclusion: `internal-bug` | `upstream` | `environment` | `transient` | `duplicate` | `INCONCLUSIVE`
- Confidence: <high / medium / low>
- Reference to the proof used to assert it (reproduction or actual failure log quote): <the item in § Evidence (citations) / § Investigation steps record ⑤>

> **Not being able to assert a conclusion is not a failure.** When evidence is missing, choose `INCONCLUSIVE` and
> fill in § Rejected hypotheses and § Missing evidence (if the write-up is sufficient, the review verdict can be PASS).

## Evidence (citations)

(Quotes from the actual failure logs. Give each quote its source `<run_id>:<file>`. They must be sanitized)

- Quote 1 (source `<run_id>:<path>`): ...
- Quote 2 (source `<run_id>:<path>`): ...

## Investigation steps record

(Steps ① to ⑥ of #301. For ⑤ reproduction experiment, record the reason even when it "could not be done")

- ① Is it transient?: <transient assessment from the recurrence count N, whether auto-resume recovered by itself, and the interval between occurrences>
- ② Check the identity signature: <whether the identity marker / fingerprint block matches the actual failure, including detecting over-consolidation>
- ③ Version timeline: <CLI / dependency version changes around the failing runs and their correlation with when the failure occurred>
- ④ Match against known upstream bugs: <results of the independent WebSearch / WebFetch search and the source URLs>
- ⑤ Reproduction experiment: <result of the minimal reproduction in a disposable environment (succeeded / failed / reason it could not be done)>
- ⑥ Separate internal / external causes: <how ① to ⑤ led to the conclusion, or the INCONCLUSIVE judgment>

## Rejected hypotheses

| Hypothesis | Refuting evidence (citation) |
|------------|------------------------------|
| <hypothesis 1> | <refuting evidence and source `<run_id>:<path>`> |

## Semantically similar incidents

(Re-assessment of Layer 1's fuzzy candidates plus similar incidents found independently. The basis of a `duplicate` consolidation proposal. People carry it out)

- Candidate 1 (#<id>): <why it is semantically similar although the signature does not match / why it is not similar>

## Proposed countermeasures

(Mitigation / permanent fix / bug-issue draft. All are proposals; people carry them out)

- Mitigation: ...
- Permanent fix: ...
- Bug-issue draft (the body to use if one is filed; must not contain the auto-close hazard): ...

## Missing evidence (required when INCONCLUSIVE)

(List what would make it possible to assert a conclusion. When the conclusion is not INCONCLUSIVE, "none" may be stated)

- Missing 1: ...
