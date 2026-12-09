# Data guide (D1 markdown vault)

How to author and build a RelatePack markdown-vault store for D1.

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

The filename (without `.md`) is the node key used in wikilinks such as `[[Service/session-cache]]`. If a note has a `name`, make it the same as the filename.

## Required labels and properties

Every note must include `labels: [Entity]` so `:Entity(id)` has a uniqueness constraint across all node types:

| `type` (folder) | Required frontmatter properties |
| --- | --- |
| `Service` | `id`, `name`, `tier`, `repo`, `summary` |
| `Config` | `id`, `key`, `value`, `prev_value`, `updated_at` |
| `PR` | `id`, `number`, `title`, `author`, `merged_at` |
| `Incident` | `id`, `sev`, `summary`, `occurred_at`, `status` |
| `ADR` | `id`, `title`, `status`, `rule_text`, `decided_at` |
| `Team` | `id`, `name`, `oncall_channel` |

### ISO 8601 timestamps

Write all timestamps (`updated_at`, `merged_at`, `occurred_at`, `decided_at`) as UTC ISO 8601 strings in one consistent format, e.g. `2026-11-28T10:15:00Z`.

## Relationships and map-form properties

Relationships live in YAML frontmatter using the relationship type as the key:

- `PR`: `MODIFIED` (with `{diff}` map entries)
- `Service`: `DEPENDS_ON` (with `{protocol}` map entries), `READS`
- `Incident`: `AFFECTED`, `CAUSED_BY`, `RESOLVED_BY`
- `ADR`: `GOVERNS`, `SUPERSEDES`
- `Team`: `OWNS`

### Bare wikilink rule for map-form types

Relate recognizes a map-form relationship type (such as `DEPENDS_ON` with `{protocol}` or `MODIFIED` with `{diff}`) **only if** at least one note in the vault also uses that same relationship type as a plain bare wikilink (for example, `DEPENDS_ON: ["[[Service/session-cache]]"]`). Without one bare wikilink declaration, opening the vault fails.

## Build the store

```bash
uv run python scripts/build_store.py --vault data/vault --out data/eng_vault.rl
```

This needs the Relate CLI v1.5.0. It builds from a copy, so your notes do not change, and writes `data/MANIFEST.json` next to the store. If a note has no `Entity` label or text `id`, an `id` is used twice, or a link points to a missing note, the build lists the problems and keeps the old store.

The build also creates the uniqueness constraint on `:Entity(id)` and the full-text index `entity_text` over `name`, `title`, `summary` and `key`, which the compiler uses to find an entity that a question describes instead of naming (D-033). A note's `name` and `summary` are therefore worth writing well.

To look at the vault itself, open it with `--snapshot-format markdown`:

```bash
relate query -d data/vault --snapshot-format markdown "MATCH (n) RETURN count(n)"
```

- Opening adds `.relate/`, `.relate.lock` and `.relate.writer`, and leaves the notes as they are. Git ignores the lock and WAL files (D-036).
- **Never run a query that writes** (`CREATE`, `SET`, `DELETE`) on the vault: Relate then rewrites the notes, and can rename and move them. Edit the Markdown files instead.

## Example notes

Together these notes build as a small vault. `auth-api` and `pr-413` supply the plain links that `DEPENDS_ON` and `MODIFIED` need.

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
    target: "[[Config/jwt_ttl]]"
---
Lowered `jwt_ttl` from 3600s to 60s.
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
