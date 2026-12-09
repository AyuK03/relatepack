"""Probe tests: which Cypher forms and Relate features relate-db 1.5.0 supports.

This file is the executable record behind docs/relate-dialect-findings.md. Each test pins one
form that RelatePack relies on. If a pinned form stops working after an upgrade, the test fails
and the findings file must be updated (see CONTRIBUTING.md, golden rule 3).
"""

import json
import random
import re
import shutil
import subprocess
import textwrap

import pytest
import relate

ENTITY_ID_CONSTRAINT = (
    "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE"
)


@pytest.fixture
def db():
    conn = relate.connect(":memory:")
    yield conn
    conn.close()


@pytest.fixture
def chain_db(db):
    """Chain a-b-c-d-e of :Entity nodes joined by DEPENDS_ON, plus an isolated node z."""
    db.execute("UNWIND $ids AS i CREATE (:Entity {id: i})", {"ids": ["a", "b", "c", "d", "e", "z"]})
    db.execute(
        """
        UNWIND $pairs AS pair
        MATCH (x:Entity {id: pair[0]}), (y:Entity {id: pair[1]})
        CREATE (x)-[:DEPENDS_ON]->(y)
        """,
        {"pairs": [["a", "b"], ["b", "c"], ["c", "d"], ["d", "e"]]},
    )
    return db


# 1. Parameters from Python


def test_params_passed_as_dict(db):
    rows = db.execute("RETURN $x AS x, $name AS name", {"x": 5, "name": "a"}).fetchall()
    assert rows == [{"x": 5, "name": "a"}]


def test_params_not_accepted_as_kwargs(db):
    with pytest.raises(TypeError):
        db.execute("RETURN $x AS x", x=5)


def test_missing_param_fails_instead_of_binding_null(db):
    with pytest.raises(relate.ProgrammingError, match="ParameterMissing"):
        db.execute("RETURN $missing AS x").fetchall()


# 2. Uniqueness constraint and multiple labels


def test_unique_constraint_if_not_exists_is_idempotent(db):
    db.execute(ENTITY_ID_CONSTRAINT)
    db.execute(ENTITY_ID_CONSTRAINT)
    rows = db.execute(
        "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties "
        "RETURN name, type, labelsOrTypes, properties ORDER BY name"
    ).fetchall()
    assert rows == [
        {
            "name": "entity_id",
            "type": "NODE_PROPERTY_UNIQUENESS",
            "labelsOrTypes": ["Entity"],
            "properties": ["id"],
        }
    ]


def test_unique_constraint_without_if_not_exists_rejects_duplicate_name(db):
    db.execute("CREATE CONSTRAINT entity_id FOR (n:Entity) REQUIRE n.id IS UNIQUE")
    with pytest.raises(relate.OperationalError, match="ConstraintAlreadyExists"):
        db.execute("CREATE CONSTRAINT entity_id FOR (n:Entity) REQUIRE n.id IS UNIQUE")


def test_unique_constraint_rejects_duplicate_id_across_labels(db):
    db.execute(ENTITY_ID_CONSTRAINT)
    db.execute("CREATE (:Entity:Service {id: $id})", {"id": "x"})
    with pytest.raises(relate.IntegrityError, match="ConstraintValidationFailed"):
        db.execute("CREATE (:Entity:Config {id: $id})", {"id": "x"})


def test_node_with_two_labels_found_by_either(db):
    db.execute("CREATE (:Entity:Service {id: $id})", {"id": "svc"})
    by_service = db.execute(
        "MATCH (n:Service {id: $id}) RETURN labels(n) AS labels", {"id": "svc"}
    ).fetchall()
    by_entity = db.execute("MATCH (n:Entity {id: $id}) RETURN count(n) AS c", {"id": "svc"})
    assert by_service == [{"labels": ["Entity", "Service"]}]
    assert by_entity.fetchall() == [{"c": 1}]


# 3. Shortest path


@pytest.mark.parametrize(
    "pattern",
    [
        pytest.param("-[*1..4]-", id="old-style-var-length"),
        pytest.param("-[]-{1,4}", id="quantified"),
        pytest.param("-[*]-", id="unbounded-documented"),
    ],
)
def test_shortest_path_forms(chain_db, pattern):
    q = f"MATCH p = SHORTEST 1 (a:Entity {{id: $a}}){pattern}(b:Entity {{id: $b}}) RETURN length(p) AS len"
    assert chain_db.execute(q, {"a": "a", "b": "e"}).fetchall() == [{"len": 4}]


def test_shortest_path_returns_node_ids_in_order(chain_db):
    q = (
        "MATCH p = SHORTEST 1 (a:Entity {id: $a})-[*1..4]-(b:Entity {id: $b}) "
        "RETURN [n IN nodes(p) | n.id] AS ids"
    )
    rows = chain_db.execute(q, {"a": "a", "b": "e"}).fetchall()
    assert rows == [{"ids": ["a", "b", "c", "d", "e"]}]


def test_shortest_path_respects_hop_bound(chain_db):
    q = "MATCH p = SHORTEST 1 (a:Entity {id: $a})-[*1..3]-(b:Entity {id: $b}) RETURN length(p) AS len"
    assert chain_db.execute(q, {"a": "a", "b": "e"}).fetchall() == []


@pytest.mark.parametrize("pattern", ["-[*1..4]-", "-[]-{1,4}"])
def test_shortest_path_with_no_path_returns_zero_rows(chain_db, pattern):
    q = f"MATCH p = SHORTEST 1 (a:Entity {{id: $a}}){pattern}(b:Entity {{id: $b}}) RETURN length(p) AS len"
    assert chain_db.execute(q, {"a": "a", "b": "z"}).fetchall() == []


# 4. Quantified relationship with a group variable


NEIGHBOURHOOD_EXPECTED = [
    {"id": "b", "hops": 1},
    {"id": "d", "hops": 1},
    {"id": "a", "hops": 2},
    {"id": "e", "hops": 2},
]


def test_quantified_group_variable_with_size(chain_db):
    q = """
    MATCH (s:Entity {id: $id})-[r:DEPENDS_ON|READS]-{1,2}(n:Entity)
    RETURN n.id AS id, min(size(r)) AS hops
    ORDER BY hops, id
    """
    assert chain_db.execute(q, {"id": "c"}).fetchall() == NEIGHBOURHOOD_EXPECTED


def test_var_length_list_variable_with_size(chain_db):
    q = """
    MATCH (s:Entity {id: $id})-[r:DEPENDS_ON|READS*1..2]-(n:Entity)
    RETURN n.id AS id, min(size(r)) AS hops
    ORDER BY hops, id
    """
    assert chain_db.execute(q, {"id": "c"}).fetchall() == NEIGHBOURHOOD_EXPECTED


# 5. Search: full-text, vector, hybrid

SEARCH_SETUP = [
    "CREATE FULLTEXT INDEX doc_text FOR (n:Doc) ON EACH [n.title, n.body]",
    (
        "CREATE VECTOR INDEX doc_vec FOR (n:Doc) ON (n.embedding) "
        "OPTIONS {indexConfig: {`vector.dimensions`: 4, `vector.similarity_function`: 'cosine'}}"
    ),
]
SEARCH_DOCS = [
    {"id": "d1", "title": "jwt token ttl", "body": "auth token expiry", "e": [1.0, 0.0, 0.0, 0.0]},
    {"id": "d2", "title": "checkout latency", "body": "504 spike", "e": [0.0, 1.0, 0.0, 0.0]},
    {"id": "d3", "title": "session cache", "body": "reads jwt ttl", "e": [0.9, 0.1, 0.0, 0.0]},
    {"id": "d4", "title": "team roster", "body": "on call channel", "e": [0.0, 0.0, 0.0, 1.0]},
]
SEARCH_PARAMS = {"v": [1.0, 0.0, 0.0, 0.0], "t": "jwt"}
HYBRID_QUERY = """
MATCH (d:Doc)
SEARCH d IN (COMBINE (
    VECTOR INDEX doc_vec FOR $v LIMIT 3 WEIGHT 0.5,
    FULLTEXT INDEX doc_text FOR $t LIMIT 3 WEIGHT 0.5
) USING WRRF WITH CONSTANT 60 LIMIT 3) SCORE AS score
RETURN d.id AS id, score
ORDER BY score DESC, id
"""


def _load_search_docs(conn):
    for stmt in SEARCH_SETUP:
        conn.execute(stmt)
    conn.execute(
        "UNWIND $docs AS r CREATE (:Doc {id: r.id, title: r.title, body: r.body, embedding: r.e})",
        {"docs": SEARCH_DOCS},
    )


@pytest.fixture
def search_db():
    conn = relate.connect(":memory:", preview="hybrid-search")
    _load_search_docs(conn)
    yield conn
    conn.close()


def test_fulltext_search(search_db):
    q = """
    MATCH (d:Doc)
    SEARCH d IN (FULLTEXT INDEX doc_text FOR $t LIMIT 3) SCORE AS score
    RETURN d.id AS id, score
    ORDER BY score DESC, id
    """
    ids = [r["id"] for r in search_db.execute(q, SEARCH_PARAMS).fetchall()]
    assert ids == ["d3", "d1"]


def test_vector_search_top_k(search_db):
    q = """
    MATCH (d:Doc)
    SEARCH d IN (VECTOR INDEX doc_vec FOR $v LIMIT 2) SCORE AS score
    RETURN d.id AS id, score
    ORDER BY score DESC, id
    """
    rows = search_db.execute(q, SEARCH_PARAMS).fetchall()
    assert [r["id"] for r in rows] == ["d1", "d3"]
    assert rows[0]["score"] == pytest.approx(1.0)


def test_vector_query_nodes_procedure(search_db):
    q = (
        "CALL db.index.vector.queryNodes('doc_vec', 2, $v) YIELD node, score "
        "RETURN node.id AS id ORDER BY score DESC, id"
    )
    assert [r["id"] for r in search_db.execute(q, SEARCH_PARAMS).fetchall()] == ["d1", "d3"]


def test_hybrid_search_combine_wrrf(search_db):
    rows = search_db.execute(HYBRID_QUERY, SEARCH_PARAMS).fetchall()
    assert [r["id"] for r in rows] == ["d1", "d3", "d2"]
    assert rows == search_db.execute(HYBRID_QUERY, SEARCH_PARAMS).fetchall()


def test_hybrid_search_requires_preview_flag(db):
    _load_search_docs(db)
    with pytest.raises(relate.OperationalError, match="preview feature 'hybrid-search'"):
        db.execute(HYBRID_QUERY, SEARCH_PARAMS).fetchall()


# 6. Schema discovery


@pytest.mark.parametrize(
    ("procedure", "expected"),
    [
        ("CALL db.labels() YIELD label RETURN label ORDER BY label", [{"label": "Entity"}]),
        (
            (
                "CALL db.relationshipTypes() YIELD relationshipType "
                "RETURN relationshipType ORDER BY relationshipType"
            ),
            [{"relationshipType": "DEPENDS_ON"}],
        ),
        (
            "CALL db.propertyKeys() YIELD propertyKey RETURN propertyKey ORDER BY propertyKey",
            [{"propertyKey": "id"}],
        ),
    ],
)
def test_schema_list_procedures(chain_db, procedure, expected):
    assert chain_db.execute(procedure).fetchall() == expected


def test_schema_node_type_properties(chain_db):
    rows = chain_db.execute("CALL db.schema.nodeTypeProperties()").fetchall()
    assert rows == [
        {
            "nodeType": ":Entity",
            "nodeLabels": ["Entity"],
            "propertyName": "id",
            "propertyTypes": ["STRING NOT NULL"],
            "mandatory": True,
        }
    ]


def test_schema_rel_type_properties_and_visualization(chain_db):
    rels = chain_db.execute("CALL db.schema.relTypeProperties()").fetchall()
    assert [r["relType"] for r in rels] == ["[:DEPENDS_ON]"]
    viz = chain_db.execute("CALL db.schema.visualization()").fetchall()
    assert len(viz) == 1 and set(viz[0]) == {"nodes", "relationships"}


# 7. Markdown-vault store, clone to .rl, relate info

RELATE_CLI = shutil.which("relate")
VAULT_NOTES = {
    "Service/checkout-api.md": """
        ---
        type: Service
        labels:
          - Entity
        id: checkout-api
        name: checkout-api
        DEPENDS_ON:
          - protocol: http
            target: "[[Service/session-cache]]"
        ---
        """,
    # A map-form relationship type must also appear once as a bare wikilink somewhere.
    "Service/auth-api.md": """
        ---
        type: Service
        labels:
          - Entity
        id: auth-api
        name: auth-api
        DEPENDS_ON:
          - "[[Service/session-cache]]"
        ---
        """,
    "Service/session-cache.md": """
        ---
        type: Service
        labels:
          - Entity
        id: session-cache
        name: session-cache
        READS:
          - "[[Config/jwt_ttl]]"
        ---
        """,
    "Config/jwt_ttl.md": """
        ---
        type: Config
        labels:
          - Entity
        id: jwt_ttl
        key: jwt_ttl
        value: 60
        ---
        """,
}
VAULT_CHECK = (
    "MATCH (n:Entity) RETURN count(n) AS nodes; "
    "MATCH ()-[r]->() RETURN count(r) AS rels; "
    "MATCH (a)-[r:DEPENDS_ON]->(b) WHERE r.protocol IS NOT NULL "
    "RETURN a.id AS src, b.id AS dst, r.protocol AS protocol"
)
VAULT_EXPECTED = [
    {"nodes": 4},
    {"rels": 3},
    {"src": "checkout-api", "dst": "session-cache", "protocol": "http"},
]


def _relate(*args):
    return subprocess.run(
        [RELATE_CLI, *args], capture_output=True, text=True, timeout=60, check=False
    )


def _jsonl(stdout):
    return [json.loads(line) for line in stdout.splitlines() if line.strip()]


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    for rel_path, body in VAULT_NOTES.items():
        note = root / rel_path
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(textwrap.dedent(body).lstrip())
    return root


@pytest.mark.skipif(RELATE_CLI is None, reason="relate CLI not on PATH; vault probe needs it")
def test_markdown_vault_opens_and_clones_to_rl(vault, tmp_path):
    opened = _relate(
        "query", "-d", str(vault), "--snapshot-format", "markdown", "--mode", "jsonl", VAULT_CHECK
    )
    assert opened.returncode == 0, opened.stderr
    assert _jsonl(opened.stdout) == VAULT_EXPECTED

    rl = tmp_path / "vault.rl"
    cloned = _relate("clone", "--to-snapshot-format", "parquet", str(vault), str(rl))
    assert cloned.returncode == 0, cloned.stderr

    reread = _relate("query", "-d", str(rl), "--read-only", "--mode", "jsonl", VAULT_CHECK)
    assert reread.returncode == 0, reread.stderr
    assert _jsonl(reread.stdout) == VAULT_EXPECTED

    info = _relate("info", "--database", str(rl), "--json")
    assert info.returncode == 0, info.stderr
    meta = json.loads(info.stdout)
    assert meta["layout"] == "bundle"
    assert meta["codec"] == "parquet"
    assert meta["node_count"] == 4
    assert meta["rel_count"] == 3
    assert {
        "layout",
        "superblock_version",
        "codec",
        "format_version",
        "checkpoint_lsn",
        "commit_ts",
        "total_bytes",
        "wal_segments",
        "node_count",
        "rel_count",
        "indexes",
        "constraints",
    } <= set(meta)


@pytest.mark.skipif(RELATE_CLI is None, reason="relate CLI not on PATH; vault probe needs it")
def test_markdown_vault_map_form_needs_bare_link_declaration(vault):
    (vault / "Service/auth-api.md").unlink()
    opened = _relate("query", "-d", str(vault), "--snapshot-format", "markdown", VAULT_CHECK)
    assert opened.returncode != 0
    assert (
        "no file declares the relationship type with a bare wikilink"
        in opened.stdout + opened.stderr
    )


@pytest.mark.skipif(RELATE_CLI is None, reason="relate CLI not on PATH; vault probe needs it")
def test_plain_clone_from_markdown_vault_to_rl_fails(vault, tmp_path):
    assert (
        _relate("query", "-d", str(vault), "--snapshot-format", "markdown", "RETURN 1").returncode
        == 0
    )
    cloned = _relate("clone", str(vault), str(tmp_path / "plain.rl"))
    assert cloned.returncode != 0
    assert "markdown body properties are set" in cloned.stdout + cloned.stderr


def _notes(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*.md")}


@pytest.mark.skipif(RELATE_CLI is None, reason="relate CLI not on PATH; vault probe needs it")
def test_opening_a_vault_keeps_its_notes_and_works_without_lock_and_wal_files(vault):
    before = _notes(vault)
    opened = _relate("query", "-d", str(vault), "--snapshot-format", "markdown", "RETURN 1")
    assert opened.returncode == 0, opened.stderr
    assert _notes(vault) == before
    assert {p.name for p in vault.iterdir() if p.name.startswith(".")} == {
        ".relate",
        ".relate.lock",
        ".relate.writer",
    }

    shutil.rmtree(vault / ".relate" / "wal")
    (vault / ".relate.lock").unlink()
    (vault / ".relate.writer").unlink()
    again = _relate("query", "-d", str(vault), "--mode", "jsonl", VAULT_CHECK)
    assert again.returncode == 0, again.stderr
    assert _jsonl(again.stdout) == VAULT_EXPECTED


@pytest.mark.skipif(RELATE_CLI is None, reason="relate CLI not on PATH; vault probe needs it")
def test_writing_to_a_vault_rewrites_its_notes(vault):
    before = _notes(vault)
    write = "MATCH (n:Service {id: 'auth-api'}) SET n.tier = 'p1'"
    written = _relate("query", "-d", str(vault), "--snapshot-format", "markdown", write)
    assert written.returncode == 0, written.stderr
    after = _notes(vault)
    assert after != before
    assert {"index.md", "log.md"} <= {str(p) for p in after}


@pytest.mark.skipif(RELATE_CLI is None, reason="relate CLI not on PATH; vault probe needs it")
def test_link_to_a_missing_note_creates_a_node_with_only_a_name(vault):
    note = vault / "Service/auth-api.md"
    note.write_text(note.read_text().replace("session-cache]]", "no-such]]"))
    query = "MATCH (n) WHERE n.id IS NULL RETURN labels(n) AS labels, properties(n) AS props"
    opened = _relate(
        "query", "-d", str(vault), "--snapshot-format", "markdown", "--mode", "jsonl", query
    )
    assert opened.returncode == 0, opened.stderr
    assert _jsonl(opened.stdout) == [{"labels": ["Service"], "props": {"name": "no-such"}}]


# 8. Determinism


def test_ordered_query_is_identical_across_runs(chain_db):
    q = """
    MATCH (u:Entity)-[r]->(v:Entity)
    WHERE u.id IN $ids AND v.id IN $ids
    RETURN u.id AS src, type(r) AS rel, v.id AS dst, properties(r) AS props
    ORDER BY src, rel, dst
    """
    params = {"ids": ["a", "b", "c", "d", "e"]}
    first = chain_db.execute(q, params).fetchall()
    second = chain_db.execute(q, params).fetchall()
    assert first == second
    assert [(r["src"], r["dst"]) for r in first] == [("a", "b"), ("b", "c"), ("c", "d"), ("d", "e")]


# 9. Predicates inside a quantified path pattern, with SHORTEST (P5.0)

CAUSAL_TYPES = "MODIFIED|READS|DEPENDS_ON|AFFECTED|CAUSED_BY"
INLINE = "y WHERE NOT y:PR OR y.merged_at <= $t"


def inline_query(node, select="SHORTEST 1", inner=""):
    return (
        f"MATCH p = {select} (a:Entity {{id: $a}})((x)-[r:{CAUSAL_TYPES}]-({node}){inner}){{1,4}}"
        "(b:Entity {id: $b}) RETURN [n IN nodes(p) | n.id] AS ids ORDER BY length(p), ids"
    )


@pytest.fixture
def detour_db(db):
    """a and b are 1 hop apart by OWNS, 2 through a late PR, and 3 through c and d."""
    db.execute(
        """
        CREATE (a:Entity:Incident {id: 'a'}), (b:Entity:Service {id: 'b'}),
          (late:Entity:PR {id: 'late', merged_at: '2026-12-09'}),
          (c:Entity:Service {id: 'c'}), (d:Entity:Config {id: 'd'}),
          (a)-[:OWNS]->(b), (late)-[:MODIFIED]->(a), (late)-[:MODIFIED]->(b),
          (a)-[:AFFECTED]->(c), (c)-[:READS]->(d), (b)-[:READS]->(d)
        """
    )
    return db


ENDS = {"a": "a", "b": "b", "t": "2026-12-05"}
SHORT, DETOUR = {"ids": ["a", "late", "b"]}, {"ids": ["a", "c", "d", "b"]}


def test_inline_node_predicate_restricts_the_shortest_search(detour_db):
    params = {k: v for k, v in ENDS.items() if k != "t"}
    assert detour_db.execute(inline_query("y"), params).fetchall() == [SHORT]
    assert detour_db.execute(inline_query(INLINE), ENDS).fetchall() == [DETOUR]


def test_clause_level_where_filters_after_the_shortest_search(detour_db):
    query = inline_query("y").replace(
        " RETURN", " WHERE all(n IN nodes(p) WHERE NOT n:PR OR n.merged_at <= $t) RETURN"
    )
    assert detour_db.execute(query, ENDS).fetchall() == []  # the valid detour is lost


def test_inline_predicate_drops_nodes_with_a_missing_time(detour_db):
    detour_db.execute("MATCH (n:Entity {id: 'late'}) REMOVE n.merged_at")
    assert detour_db.execute(inline_query(INLINE), ENDS).fetchall() == [DETOUR]
    kept = "y WHERE NOT y:PR OR y.merged_at IS NULL OR y.merged_at <= $t"
    assert detour_db.execute(inline_query(kept), ENDS).fetchall() == [SHORT]


def test_inline_predicates_with_id_and_edge_lists(detour_db):
    params = {"a": "a", "b": "b", "blocked": ["late"]}
    query = inline_query("y:Entity WHERE NOT y.id IN $blocked")
    assert detour_db.execute(query, params).fetchall() == [DETOUR]
    inner = " WHERE NOT [startNode(r).id, type(r), endNode(r).id] IN $edges"
    params = {"a": "a", "b": "b", "edges": [["late", "MODIFIED", "b"]]}
    assert detour_db.execute(inline_query("y", inner=inner), params).fetchall() == [DETOUR]


def test_shortest_k_returns_every_path_when_there_are_fewer_than_k(detour_db):
    rows = detour_db.execute(inline_query("y", "SHORTEST 5"), {"a": "a", "b": "b"}).fetchall()
    assert rows == [SHORT, DETOUR]


def test_shortest_k_matches_an_exhaustive_search():
    rng = random.Random(3)
    for _ in range(40):
        pairs = [[rng.randrange(7), rng.randrange(7)] for _ in range(rng.randint(5, 12))]
        lengths = []

        def walk(node, used, pairs=pairs, lengths=lengths):
            if node == 6 and used:
                lengths.append(len(used))
            if len(used) == 4:
                return
            for i, (src, dst) in enumerate(pairs):
                if i not in used and node in (src, dst):
                    walk(dst if node == src else src, (*used, i))

        walk(0, ())
        db = relate.connect(":memory:")
        try:
            db.execute("UNWIND range(0, 6) AS i CREATE (:Entity {id: i})")
            db.execute(
                "UNWIND $pairs AS p MATCH (a:Entity {id: p[0]}), (b:Entity {id: p[1]}) "
                "CREATE (a)-[:READS]->(b)",
                {"pairs": pairs},
            )
            for k in (1, 3, 32):
                rows = db.execute(
                    f"MATCH p = SHORTEST {k} (a:Entity {{id: 0}})((x)-[r:READS]-(y)){{1,4}}"
                    "(b:Entity {id: 6}) RETURN length(p) AS hops ORDER BY hops"
                ).fetchall()
                assert [r["hops"] for r in rows] == sorted(lengths)[:k]
        finally:
            db.close()


def test_quantified_pattern_with_a_direction_per_type(detour_db):
    query = (
        "MATCH p = (a:Entity {id: $a})((x)-[r]-(y) "
        "WHERE (type(r) IN $follow AND startNode(r).id = x.id) "
        "OR (type(r) IN $against AND endNode(r).id = x.id)){1,3}(b:Entity {id: $b}) "
        "WHERE type(last(relationships(p))) IN $last "
        "RETURN [n IN nodes(p) | n.id] AS ids ORDER BY length(p), ids LIMIT 1"
    )
    params = {"a": "a", "b": "b", "follow": ["AFFECTED", "READS"], "last": ["READS"]}
    assert detour_db.execute(query, {**params, "against": ["READS"]}).fetchall() == [DETOUR]
    assert detour_db.execute(query, {**params, "against": []}).fetchall() == []


def test_execute_takes_one_statement(db):
    with pytest.raises(relate.ProgrammingError, match="parse error"):
        db.execute("CREATE (:A); CREATE (:B)")


def test_maps_as_properties_and_quoted_names(db):
    rows = [{"props": {"id": "x", "tags": ["a", "b"]}}, {"props": {"id": "y"}}]
    db.execute(
        "UNWIND $rows AS row CREATE (n:`Entity`:`Odd Label`) SET n = row.props", {"rows": rows}
    )
    db.execute(
        "MATCH (a:Entity {id: 'x'}), (b:Entity {id: 'y'}) CREATE (a)-[r:`ODD TYPE`]->(b) SET r = $p",
        {"p": {"w": 1}},
    )
    found = db.execute(
        "MATCH (s:Entity {id: 'x'})-[r:`ODD TYPE`|`ABSENT`]-{1,2}(n:`Odd Label`) "
        "RETURN n.id AS id, min(size(r)) AS hops, properties(s) AS props ORDER BY hops, id LIMIT $k",
        {"k": 5},
    ).fetchall()
    assert found == [{"id": "y", "hops": 1, "props": {"id": "x", "tags": ["a", "b"]}}]


def test_read_only_open_refuses_a_missing_store(tmp_path):
    with pytest.raises(relate.OperationalError, match="database not found"):
        relate.connect(str(tmp_path / "missing.rl"), read_only=True)
    assert not (tmp_path / "missing.rl").exists()


# 11. EXISTS subquery (verifier, supersession)


def test_exists_subquery_with_a_missing_property(db):
    db.execute(
        "CREATE (:Entity {id: 'new', status: 'accepted'})-[:SUPERSEDES]->(:Entity {id: 'old'}), "
        "(:Entity {id: 'marked', status: 'Superseded'}), (:Entity {id: 'plain'})"
    )
    rows = db.execute(
        "MATCH (n:Entity) WHERE toLower(n.status) = 'superseded' "
        "OR EXISTS { MATCH (:Entity)-[:SUPERSEDES]->(n) } RETURN n.id AS id ORDER BY id"
    ).fetchall()
    assert [row["id"] for row in rows] == ["marked", "old"]


# 12. Full-text search over several properties of :Entity (anchors, D-024)


def test_fulltext_index_on_entity_and_query_syntax(db):
    db.execute(
        "CREATE (:Entity:Incident {id: 'i', summary: '504 spike at checkout'}), "
        "(:Entity:Service {id: 's', name: 'checkout-api'}), (:Entity {id: 'x'})"
    )
    index = (
        "CREATE FULLTEXT INDEX entity_text IF NOT EXISTS FOR (n:Entity) ON EACH [n.name, n.summary]"
    )
    db.execute(index)
    db.execute(index)  # idempotent
    search = (
        "MATCH (n:Entity) SEARCH n IN (FULLTEXT INDEX entity_text FOR $t LIMIT 5) SCORE AS score "
        "RETURN n.id AS id, score ORDER BY score DESC, id"
    )
    rows = db.execute(search, {"t": "504 spike checkout"}).fetchall()
    assert [r["id"] for r in rows] == ["i", "s"]
    assert rows == db.execute(search, {"t": "504 spike checkout"}).fetchall()
    for bad, error in [
        ('"504 spike"', "phrase, which is not supported"),
        ("AND OR", "an operator needs a term before it"),
        ("(", "grouping parentheses are not supported"),
        ("[x]", "range brackets are not supported"),
        ("   ", "the query is empty"),
    ]:
        with pytest.raises(relate.ProgrammingError, match=re.escape(error)):
            db.execute(search, {"t": bad}).fetchall()
    shown = db.execute(
        "SHOW INDEXES YIELD name, type, labelsOrTypes RETURN name, type, labelsOrTypes ORDER BY name"
    ).fetchall()
    assert {"name": "entity_text", "type": "FULLTEXT", "labelsOrTypes": ["Entity"]} in shown


# 13. Fast forms around hubs: one hop at a time, and ALL SHORTEST inside a node list (D-034)


def test_one_hop_from_a_list_of_nodes(chain_db):
    rows = chain_db.execute(
        "MATCH (u:Entity)-[r:DEPENDS_ON]-(n:Entity) WHERE u.id IN $frontier AND NOT n.id IN $found "
        "RETURN DISTINCT n.id AS id ORDER BY id LIMIT $limit",
        {"frontier": ["b", "d"], "found": ["b", "c", "d"], "limit": 10},
    ).fetchall()
    assert rows == [{"id": "a"}, {"id": "e"}]


def test_all_shortest_inside_a_node_list(detour_db):
    query = (
        "MATCH p = ALL SHORTEST (a:Entity {id: $a})((x)-[r]-(y:Entity WHERE y.id IN $near)){1,4}"
        "(b:Entity {id: $b}) RETURN [n IN nodes(p) | n.id] AS ids ORDER BY ids"
    )
    everything = ["a", "b", "c", "d", "late"]
    assert detour_db.execute(query, {"a": "a", "b": "b", "near": everything}).fetchall() == [
        {"ids": ["a", "b"]}
    ]
    without = {"a": "a", "b": "b", "near": ["a", "c", "d", "late"]}  # b itself must be allowed
    assert detour_db.execute(query, without).fetchall() == []
