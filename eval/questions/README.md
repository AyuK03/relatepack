# Benchmark questions schema

Benchmark questions live in this directory (JSON or JSONL) and are frozen before
any weight tuning or trap mapping. `tests/test_questions_schema.py` checks every file here, and `tests/test_question_gold_ids.py`
checks that every gold id, chain step and prevention link exists in the store of the question's
dataset (D1: `data/eng_vault.rl`; D2: built from `data/external/d2/`).

## Fields

Every question has all of these fields and no others. A field that does not apply
to a question is empty: `[]` or `""`.

| Field | Type | Description |
| --- | --- | --- |
| `id` | `str` | Unique, non-empty question identifier (e.g. `d1-001`). |
| `dataset` | `str` | Dataset identifier (`D1`, `D2`, `D3`, or `D4`). |
| `split` | `str` | Evaluation split: `"dev"` or `"test"`. |
| `group` | `str` | Question category (e.g. `causal`, `remediation`, `policy`, `ownership`, `abstain`). |
| `question` | `str` | Non-empty natural-language question text. |
| `gold_node_ids` | `list[str]` | Expected `:Entity(id)` values (empty when `expects_abstain` is `true`). |
| `expects_abstain` | `bool` | `true` for "not enough information" questions, `false` otherwise. |
| `gold_chain` | `list[str]` | Node ids of the chain that explains the outcome, in order from cause to effect; at least two ids. |
| `needs_chain` | `bool` or `null` | For a question whose `gold_chain` has two or more hops: `true` if its final ask, read on its own, does not pin down a unique answer in the docs, so the chain is needed; `false` if it does. `null` for every other question. Set before any system runs on the question, and never changed by rewording (SPEC, "Reporting the needs_chain subset"). |
| `gold_prevention` | `list[[str, str, str]]` or `"none"` | Prevention links as `[source id, relationship type, target id]`, never `CAUSED_BY` (D-026). `"none"` when the graph has no single prevention point. |
| `gold_rule` | `str` | Id of the ADR that a policy answer must name. |
| `as_of` | `str` | Time the question is asked at, as UTC ISO 8601 in the form `2026-11-28T10:15:00Z`. Times are compared as text, so every value uses this one form (L-015). |
| `notes` | `str` | Free-text author notes (may be empty `""`). |

A question with `expects_abstain: true` leaves every gold field empty.

## Example

```json
{
  "id": "d1-001",
  "dataset": "D1",
  "split": "dev",
  "group": "causal",
  "question": "Why did checkout-api return 504s on 28 November?",
  "gold_node_ids": ["pr-412"],
  "expects_abstain": false,
  "gold_chain": ["pr-412", "jwt_ttl", "session-cache", "checkout-api", "inc-88"],
  "needs_chain": false,
  "gold_prevention": [["pr-412", "MODIFIED", "jwt_ttl"]],
  "gold_rule": "",
  "as_of": "2026-11-28T12:00:00Z",
  "notes": ""
}
```
