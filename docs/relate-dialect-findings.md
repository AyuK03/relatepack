# Relate dialect findings

What `relate-db` 1.5.0 and the Relate CLI v1.5.0 actually accept, tested on 2026-12-07 (probes 9 and 10 on 2026-12-08, probes 11 to 13 and the vault write and link probes on 2026-12-09). Every row is backed by a test in [tests/test_relate_dialect.py](../tests/test_relate_dialect.py), which runs on every commit. Use only forms listed here as working (CONTRIBUTING.md, golden rule 3); for anything new, add a probe test first and record the result here.

Sources: the installed `relate` agent skill, `relate agent-context`, `relate <command> --help`, and the Relate docs pages `reference/cypher/search.md`, `guides/cypher/full-text-and-hybrid-search.md` and `guides/storage/obsidian-vault.md` on relatedb.ai.

## Summary

| # | Probe | Result | Form that works | Failure text (for forms that fail) |
| --- | --- | --- | --- | --- |
| 1 | Parameters from Python | Works | `db.execute("RETURN $x AS x", {"x": 5})`: a dict as the second positional argument | Keyword arguments: `TypeError: Connection.execute() got an unexpected keyword argument 'x'`. Missing parameter: `ProgrammingError: semantic error: ParameterMissing: Expected parameter(s): missing` (never binds null) |
| 2 | Uniqueness constraint, two labels | Works | `CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE` (idempotent); `CREATE (:Entity:Service {id: $id})` found by `:Service` and by `:Entity` | Same id on a second `:Entity` node: `IntegrityError: semantic error: ConstraintValidationFailed: `entity_id` uniqueness`. Re-creating without `IF NOT EXISTS`: `OperationalError: semantic error: ConstraintAlreadyExists` |
| 3 | Shortest path | Works | `MATCH p = SHORTEST 1 (a:Entity {id: $a})-[*1..4]-(b:Entity {id: $b}) RETURN length(p)`; also `-[]-{1,4}` and `-[*]-` | A pair with no path, or a path longer than the bound, returns zero rows, not an error |
| 4 | Quantified relationship with group variable | Works | `MATCH (s:Entity {id: $id})-[r:DEPENDS_ON\|READS]-{1,2}(n:Entity) RETURN n.id AS id, min(size(r)) AS hops ORDER BY hops, id`; the old-style `-[r:DEPENDS_ON\|READS*1..2]-` gives the same rows | none |
| 5a | Full-text search | Works | `MATCH (d:Doc) SEARCH d IN (FULLTEXT INDEX doc_text FOR $t LIMIT 3) SCORE AS score RETURN d.id AS id, score ORDER BY score DESC, id` | none |
| 5b | Vector top-k search | Works | `MATCH (d:Doc) SEARCH d IN (VECTOR INDEX doc_vec FOR $v LIMIT 2) SCORE AS score RETURN d.id AS id, score ORDER BY score DESC, id`; also `CALL db.index.vector.queryNodes('doc_vec', 2, $v) YIELD node, score` | none |
| 5c | Hybrid search | Works with alternative: needs the `hybrid-search` preview | `SEARCH d IN (COMBINE (VECTOR INDEX doc_vec FOR $v LIMIT 3 WEIGHT 0.5, FULLTEXT INDEX doc_text FOR $t LIMIT 3 WEIGHT 0.5) USING WRRF WITH CONSTANT 60 LIMIT 3) SCORE AS score`, on a connection opened with `relate.connect(path, preview="hybrid-search")` | Without the preview: `OperationalError: semantic error: SemanticError: preview feature 'hybrid-search' is not enabled: set RELATE_PREVIEW=hybrid-search`. `COMBINE` after `IN (...)`: `parse error: unexpected token "COMBINE"`. Sources in separate parentheses: `InvalidSyntax: missing source: The COMBINE clause requires two or more sources provided` |
| 6 | Schema discovery | Works | `CALL db.labels()`, `CALL db.relationshipTypes()`, `CALL db.propertyKeys()`, `CALL db.schema.nodeTypeProperties()`, `CALL db.schema.relTypeProperties()`, `CALL db.schema.visualization()`, `SHOW CONSTRAINTS`, `SHOW INDEXES` | none |
| 7 | Markdown vault to `.rl` | Works with alternative | Open: `relate query -d <vault> --snapshot-format markdown "..."`. Clone: `relate clone --to-snapshot-format parquet <vault> <store>.rl`. Inspect: `relate info --database <store>.rl --json` | Open without `--snapshot-format markdown`: `storage error: ambiguous legacy storage role at <path>; explicit offline migration required`. Plain `relate clone <vault> <store>.rl`: `semantic error: markdown body properties are set but the store's snapshot codec is parquet, not markdown; the configuration would be ignored`. Map-form type with no bare link: `markdown vault: <note>: 'DEPENDS_ON' holds map-form link entries but no file declares the relationship type with a bare wikilink; declare it or use a bare link` |
| 8 | Determinism | Works | Same query with `ORDER BY src, rel, dst` twice gives identical rows; the hybrid query also repeats identically | none |
| 9 | Predicates inside a quantified path pattern, with `SHORTEST` | Works: they restrict the search | `MATCH p = SHORTEST 1 (a:Entity {id: $a})((x)-[r:MODIFIED\|READS\|DEPENDS_ON\|AFFECTED\|CAUSED_BY]-(y WHERE NOT y:PR OR y.merged_at <= $t)){1,4}(b:Entity {id: $b}) RETURN p`; also `(y:Entity WHERE NOT y.id IN $blocked)`, a `WHERE` after the inner pattern that reads `startNode(r)`, `type(r)` and `endNode(r)`, and `SHORTEST k` | The same filter in a clause-level `WHERE` runs after the search and returns zero rows when the shortest path fails it |
| 10 | Loading a graph from Python | Works with alternative: one statement per `execute()` | ``UNWIND $rows AS row CREATE (n:`Entity`:`Odd Label`) SET n = row.props``; quoted relationship types; `LIMIT $k` | Two statements in one `execute()`: `ProgrammingError: syntax error: parse error: unexpected token "CREATE"` |
| 11 | `EXISTS` subquery in `WHERE` | Works | `MATCH (n:Entity) WHERE toLower(n.status) = 'superseded' OR EXISTS { MATCH (:Entity)-[:SUPERSEDES]->(n) } RETURN n.id AS id ORDER BY id`; a missing `status` does not hide a node that the subquery finds | none |
| 12 | Full-text index over several properties of `:Entity` | Works with alternative: plain words only | `CREATE FULLTEXT INDEX entity_text IF NOT EXISTS FOR (n:Entity) ON EACH [n.name, n.title, n.summary, n.key]` (idempotent), then `SEARCH n IN (FULLTEXT INDEX entity_text FOR $t LIMIT k) SCORE AS score ... ORDER BY score DESC, id`; `SHOW INDEXES` lists it as `FULLTEXT` on `['Entity']` | A quoted phrase: `a literal term the analyzer reads as several is a phrase, which is not supported`. `AND` first: `an operator needs a term before it`. Parentheses, brackets, an empty query: rejected. Pass only words || 13 | Fast forms around hubs | Works | One hop from a node list: `MATCH (u:Entity)-[r]-(n:Entity) WHERE u.id IN $frontier AND NOT n.id IN $found RETURN DISTINCT n.id AS id ORDER BY id LIMIT $limit`. `ALL SHORTEST ... ((x)-[r]-(y:Entity WHERE y.id IN $near)){1,4} ...`; both ends must be in `$near` | Not an error, but slow on D2: `-[r]-{1,4}` from a hub took 257 s, and `SHORTEST 1` or `SHORTEST 32` with an inline predicate took 23 to 84 s; the forms here take milliseconds. Plain `SHORTEST 1 ... -[*1..4]-` without predicates was also fast. A condition on the link inside the pattern (`WHERE NOT [startNode(r).id, type(r), endNode(r).id] IN $list`, or `NOT elementId(r) IN $list`) makes `ALL SHORTEST` slow again even with an empty list: 96 s and 37 s for a pair one hop apart, against 0.0 s with node conditions only (L-026) |
## Details and gotchas

### Parameters (probe 1)

- Pass parameters as a dict: `db.execute(query, params)`. Keys are parameter names without `$`.
- Rows come back as dict-like `Record`s, so `fetchall()` compares equal to a list of dicts.

### Constraints (probe 2)

- `SHOW CONSTRAINTS` reports the constraint as `type: NODE_PROPERTY_UNIQUENESS`, `labelsOrTypes: ['Entity']`, `properties: ['id']`.
- `labels(n)` returns labels sorted: `['Entity', 'Service']`.

### Paths (probes 3 and 4)

- `SHORTEST 1` works with all three forms: the old-style bound `-[*1..4]-`, the quantified `-[]-{1,4}`, and the documented unbounded `-[*]-`.
- `nodes(p)` returns the path's nodes in order, so `[n IN nodes(p) | n.id]` gives the bridge as a list of ids.
- In the neighbourhood query, `r` is a list of relationships, so `size(r)` is the hop count. The start node is not returned at distance 2 (the relationship-unique match does not walk back over the same edge).

### Search (probe 5)

- Index DDL that works:
  - `CREATE FULLTEXT INDEX doc_text FOR (n:Doc) ON EACH [n.title, n.body]`
  - ``CREATE VECTOR INDEX doc_vec FOR (n:Doc) ON (n.embedding) OPTIONS {indexConfig: {`vector.dimensions`: 4, `vector.similarity_function`: 'cosine'}}``
- `LIMIT` is required inside every `SEARCH (...)`.
- Vector scores are rebounded cosine in `[0, 1]`: an identical vector scores `1.0`.
- Hybrid grammar (search reference): `SEARCH <var> IN (COMBINE (<source> WEIGHT <w>, <source> WEIGHT <w>, ...) USING WRRF [WITH CONSTANT <c>] LIMIT <k>)`. `WEIGHT` defaults to 1 and the constant to 60; the fused score is the sum of `weight / (constant + rank + 1)`, ties ordered by entity id.
- Enable the preview per connection with `relate.connect(path, preview="hybrid-search")`, or with `RELATE_PREVIEW=hybrid-search` / `--preview hybrid-search` for the CLI. `SHOW SETTINGS` lists `relate.preview.hybrid-search = true` when it is on.
- Documented fallback that needs no preview: two `SEARCH` branches joined with `UNION ALL` inside `CALL () { ... }`, fused in Cypher with `sum(1.0 / (60 + rank))` (see the hybrid search guide). Not yet probed here.

### Markdown vault (probe 7)

- Layout: one top-level folder per label, one note per node, the filename is the node key. Frontmatter scalars become properties, and extra labels go under `labels:`. A frontmatter key holding `[[Folder/note]]` links becomes relationships of that type.
- Map form for relationship properties: a list entry `{protocol: http, target: "[[Service/session-cache]]"}`. The property survives `relate clone` into `.rl`.
- A map-form relationship type must appear at least once somewhere in the vault as a bare `"[[Folder/note]]"` link, or the open fails.
- The first open must be writable and needs `--snapshot-format markdown`. It creates `.relate/` (manifest and WAL), `.relate.lock` and `.relate.writer`, and leaves the notes as they are. Later opens find the codec in `.relate/manifest.json` and need no flag.
- A write to the vault rewrites the notes and adds `index.md` and `log.md`. In `tests/fixtures/mini_vault/`, one `SET` also renamed notes after their body text and moved them to an `Entity/` folder. Never write to a vault that people edit.
- The vault still opens without its lock and WAL files. `.relate/manifest.json` records each note's modification time, so it differs between clones.
- A link to a note that does not exist is not an error: it creates a node with the folder's label and only a `name`.
- If a note has a `name` and the folder's key is `name`, the open can fail when it differs from the filename (`key property 'name' value 'X' does not match its filename 't'`). Keep them the same.
- The bytes of a cloned `.rl` differ on every build, so compare stores by content.
- `relate clone` from a vault to `.rl` must name the destination codec: `--to-snapshot-format parquet` (or `json`).
- `relate info --database <store>.rl --json` returns: `layout` (`bundle`), `superblock_version`, `codec`, `format_version`, `checkpoint_lsn`, `commit_ts`, `total_bytes`, `wal_segments`, `node_count`, `rel_count`, `indexes`, `constraints`.
- Gotcha: `relate query -d <path>.rl` on a path that does not exist silently creates an empty store. Open committed stores with `--read-only` (which refuses to create one).

### Determinism (probe 8)

- Results of a sorted query are identical across runs. Vector search is an exact scan, so it is deterministic too.

### Predicates inside path patterns (probe 9)

- **Result:** the inline predicate decides which nodes the search may enter, so `SHORTEST` returns the longer valid path when the shortest one is invalid. The compiler uses this (D-018).
- **Missing properties:** `y.merged_at <= $t` is null for a PR without `merged_at`, so the PR is excluded. Add `y.merged_at IS NULL OR` to keep it, or pass id lists.
- **Text times:** the comparison is on text. It matches time order only if every value has the same ISO 8601 form and zone.
- **Start node:** the predicate on `y` covers every node except the start, which needs its own check.
- **`SHORTEST k`:** returns the k shortest paths that repeat no relationship, or all of them if there are fewer. Path lengths match an exhaustive search on 40 random graphs. Which of several equally long paths are kept is not documented, so the compiler breaks ties itself, and only when it has seen them all.
- **Mixed directions:** one quantified pattern can follow some types forwards and others backwards: `((x)-[r]-(y) WHERE (type(r) IN $follow AND startNode(r).id = x.id) OR (type(r) IN $against AND endNode(r).id = x.id)){1,3}`. The verifier uses this.
- **Comparison with the Python search:** `tests/test_compiler.py` compares all bridges, including ties and missing pairs, on 60 random graphs for each time rule, with k = 32 and k = 2.
- **Cost (measured on D2, probe 13):** a quantified pattern visits every path, not every node. Around a page with 463 links, `-[r]-{1,4}` took 257 s and `SHORTEST k` with inline predicates 23 to 84 s. `ALL SHORTEST` inside a list of nearby nodes, and one-hop queries from a node list, take milliseconds.

### Full-text search (probe 12)

- The query string uses an operator syntax: `AND`, `OR` and `NOT` are operators, `*` matches everything, and quotes, parentheses and brackets are errors. The compiler sends only the question's lower-case words, joined by spaces.
- Scores repeat exactly across runs, so `ORDER BY score DESC, id` gives a fixed order.
- A read-only store cannot create the index, so the store build (P1.2) has to.
