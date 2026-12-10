# Data guide (D1 markdown vault)

How to prepare D1: what it must contain, how to write its notes, and how to build the store.
The schema and trap table it follows are in [SPEC.md](SPEC.md#data-and-schema); the definition of
done is P4.1 in [PLAN.md](PLAN.md).

## What D1 is

D1, the Engineering Incident and Architecture Vault, is the story dataset. It is **synthetic and
labelled so** wherever it is described. It has about 50 notes covering 8 services, written as a
Relate markdown vault in `data/vault/`, and built into `data/eng_vault.rl` with
`data/MANIFEST.json`.

It must contain:

- **Incident stories.** Each is a chain from a cause to an effect, for example
  PR → config → service → service → incident, with the times that make it valid.
- **At least 15 planted traps** (below), each with at least one question aimed at it.
- **Resolved past incidents** with `CAUSED_BY` and `RESOLVED_BY`, covering several kinds of chain.
- **Validity dates and set values on links** (below), for time-valid facts and prevention points.
- **No `CAUSED_BY` on an incident used in a root-cause question**, because the answer would then be
  one hop away.

## Preparation steps

1. **Design the world:** the 8 services and their dependencies, teams, configs and ADRs, and the
   incident stories.
2. **Write the trap list first**, in `data/traps/` only. It never leaves your machine and is never
   shown to Member 1, who writes the questions.
3. **Write the notes** as described in the rest of this guide.
4. **Build** with `scripts/build_store.py` and fix every problem it lists.
5. **Commit** `data/vault/`, `data/eng_vault.rl` and `data/MANIFEST.json`. Decide Q-010 first:
   whether `.relate/manifest.json` is committed.
6. **Hand over:** Member 1 writes 60 D1 questions in the format in
   [eval/questions/README.md](../eval/questions/README.md), without seeing the traps. Then you
   write the separate trap-probe questions (P7.3).

## Planted traps

| Trap type | Example | Minimum count |
| --- | --- | --- |
| PR merged after the incident | Touches the affected service, but `merged_at` is after `occurred_at` | 3 |
| Superseded ADR | An older ADR on the same config still reads as a rule | 3 |
| Rolled-back config | Value changed and restored before the incident | 2 |
| Look-alike names | `session-cache` and `session-cache-v2` | 2 |
| Red-herring PR | Title shares the incident's symptom words but has no path to it | 3 |
| Not enough information | No grounded path between the question's entities | 2 notes, 8+ questions |
| Expired dependency | A `DEPENDS_ON` whose `valid_to` is before the incident | At least 1 |
| Redundant route | Two routes from cause to effect, so no single prevention point | At least 1 |
| Same pattern, different cause | A past incident with the same chain shape but another cause | At least 1 |

## Vault layout

One top-level directory per node label, one Markdown file per node:

```text
data/vault/
├── Service/
├── Config/
├── PR/
├── Incident/
├── ADR/
└── Team/
```

The filename (without `.md`) is the node key used in wikilinks such as `[[Service/session-cache]]`.
Use the same text for the filename, the `id` and, if the note has one, the `name`: Relate refuses a
`name` that differs from the filename.

## Required labels and properties

Every note must include `labels: [Entity]` so `:Entity(id)` has a uniqueness constraint across all
node types:

| `type` (folder) | Required frontmatter properties |
| --- | --- |
| `Service` | `id`, `name`, `tier`, `repo`, `summary` |
| `Config` | `id`, `key`, `value`, `prev_value`, `updated_at` |
| `PR` | `id`, `number`, `title`, `author`, `merged_at` |
| `Incident` | `id`, `sev`, `summary`, `occurred_at`, `status` |
| `ADR` | `id`, `title`, `status`, `rule_text`, `decided_at` |
| `Team` | `id`, `name`, `oncall_channel` |

### Times

Write every time in exactly one form, UTC with seconds and `Z`, in quotes:
`"2026-11-28T10:15:00Z"`. Relate keeps it as text and compares times as text, so
`2026-11-28 10:15` or a `+00:00` offset would sort wrongly without any error (L-015).

## Relationships

Relationships live in YAML frontmatter, with the relationship type as the key:

| Note | Relationships | Properties on the link |
| --- | --- | --- |
| `PR` | `MODIFIED` → Config or Service | `diff`, `value` (the value it set), `valid_from`, `valid_to` |
| `Service` | `DEPENDS_ON` → Service | `protocol`, `valid_from`, `valid_to` |
| `Service` | `READS` → Config | `valid_from`, `valid_to` |
| `Incident` | `AFFECTED` → Service; `CAUSED_BY` → PR or Config; `RESOLVED_BY` → PR | none |
| `ADR` | `GOVERNS` → Service or Config; `SUPERSEDES` → ADR | `valid_from`, `valid_to` on `GOVERNS` |
| `Team` | `OWNS` → Service | `valid_from`, `valid_to` |

- A link holds from `valid_from` (included) to `valid_to` (excluded). Leave out `valid_to` while it
  still holds (D-028).
- A fix's `merged_at` (`RESOLVED_BY`) is not before the incident's `occurred_at`.
- A link with properties uses the map form: a list entry with the properties and a `target`. One
  entry can carry several properties; this was checked on Relate 1.5.0.

### Plain-link rule for map-form types

Relate recognises a map-form relationship type only if at least one note in the vault also uses that
type as a plain link, for example `DEPENDS_ON: ["[[Service/session-cache]]"]`. Without one, opening
the vault fails. Give each map-form type one plain link somewhere.

## Build the store

```bash
uv run python scripts/build_store.py --vault data/vault --out data/eng_vault.rl
```

This needs the Relate CLI v1.5.0. It builds from a copy, so your notes do not change, and writes
`data/MANIFEST.json` next to the store. If a note has no `Entity` label or text `id`, an `id` is
used twice, or a link points to a missing note, the build lists the problems and keeps the old store.

The build also creates the uniqueness constraint on `:Entity(id)` and the full-text index `entity_text` over `name`, `title`, `summary` and `key`, which the compiler uses to find an entity that a question describes instead of naming (D-033). A note's `name` and `summary` are therefore worth writing well.

To look at the vault itself, open it with `--snapshot-format markdown`:

```bash
relate query -d data/vault --snapshot-format markdown "MATCH (n) RETURN count(n)"
```

- Opening adds `.relate/`, `.relate.lock` and `.relate.writer`, and leaves the notes as they are. Git ignores the lock and WAL files (D-036).
- **Never run a query that writes** (`CREATE`, `SET`, `DELETE`) on the vault: Relate then rewrites the notes, and can rename and move them. Edit the Markdown files instead.

## Example notes

Together these notes build as a small vault; `tests/test_build_store.py` builds them, so they stay
correct. `auth-api` and `pr-413` supply the plain links that `DEPENDS_ON` and `MODIFIED` need.

### `Service/checkout-api.md`

```markdown
---
type: Service
labels:
  - Entity
id: checkout-api
name: checkout-api
tier: p0
repo: org/checkout-api
summary: Handles payment checkout requests.
DEPENDS_ON:
  - protocol: http
    valid_from: "2026-01-01T00:00:00Z"
    target: "[[Service/session-cache]]"
---
Checkout API depends on `session-cache` over HTTP.
```

### `PR/pr-412.md`

```markdown
---
type: PR
labels:
  - Entity
id: pr-412
number: 412
title: Tune session token TTL
author: alice
merged_at: "2026-11-28T10:15:00Z"
MODIFIED:
  - diff: "3600s -> 60s"
    value: "60s"
    valid_from: "2026-11-28T10:15:00Z"
    target: "[[Config/jwt_ttl]]"
---
Lowered `jwt_ttl` from 3600s to 60s.
```

### `Incident/inc-88.md`

```markdown
---
type: Incident
labels:
  - Entity
id: inc-88
sev: SEV-1
summary: checkout-api returned 504s
occurred_at: "2026-11-28T11:00:00Z"
status: resolved
AFFECTED:
  - "[[Service/checkout-api]]"
---
Checkout requests timed out for 40 minutes. No `CAUSED_BY` here: a root-cause question is asked
about this incident.
```

### `Service/session-cache.md`

```markdown
---
type: Service
labels:
  - Entity
id: session-cache
name: session-cache
tier: p0
repo: org/session-cache
summary: Caches session tokens.
READS:
  - "[[Config/jwt_ttl]]"
---
Session cache reads `jwt_ttl`.
```

### `Service/auth-api.md`

```markdown
---
type: Service
labels:
  - Entity
id: auth-api
name: auth-api
tier: p1
repo: org/auth-api
summary: Authenticates user sessions.
DEPENDS_ON:
  - "[[Service/session-cache]]"
---
Auth API depends on `session-cache`.
```

### `Config/jwt_ttl.md`

```markdown
---
type: Config
labels:
  - Entity
id: jwt_ttl
key: jwt_ttl
value: "60s"
prev_value: "3600s"
updated_at: "2026-11-28T10:15:00Z"
---
JWT token time-to-live configuration.
```

### `PR/pr-413.md`

```markdown
---
type: PR
labels:
  - Entity
id: pr-413
number: 413
title: Document checkout-api tier
author: bob
merged_at: "2026-11-28T11:00:00Z"
MODIFIED:
  - "[[Service/checkout-api]]"
---
Updated service metadata for `checkout-api`.
```
