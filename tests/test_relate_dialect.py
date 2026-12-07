"""Probe tests: which Cypher forms and Relate features relate-db 1.5.0 supports.

This file is the executable record behind docs/relate-dialect-findings.md. Each test pins one
form that RelatePack relies on. If a pinned form stops working after an upgrade, the test fails
and the findings file must be updated (see CONTRIBUTING.md, golden rule 3).
"""

import json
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
