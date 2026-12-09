# Benchmark questions schema

Benchmark questions live in this directory (JSON or JSONL) and are frozen before
any weight tuning or trap mapping.

## Required fields

Every question object must define:

| Field | Type | Description |
| --- | --- | --- |
| `id` | `str` | Unique, non-empty question identifier (e.g. `d1-001`). |
| `dataset` | `str` | Dataset identifier (`D1`, `D2`, `D3`, or `D4`). |
| `split` | `str` | Evaluation split: `"dev"` or `"test"`. |
| `group` | `str` | Question category (e.g. `causal`, `remediation`, `policy`, `ownership`, `abstain`). |
| `question` | `str` | Non-empty natural-language question text. |
| `gold_node_ids` | `list[str]` | Expected `:Entity(id)` values (empty when `expects_abstain` is `true`). |
| `expects_abstain` | `bool` | `true` for "not enough information" questions, `false` otherwise. |
| `notes` | `str` | Free-text author notes (may be empty `""`). |
