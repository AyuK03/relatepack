"""Draw the D1 Stage 1 questions from the vault, with a fixed seed (D-059, as D-041 did for D2).

    uv run python eval/draw_d1_questions.py

Only chains whose answer the vault records as explicit links are drawn: a recorded cause or fix, an
owner, a governing decision record, a modified setting, and chains of those. Questions whose answer
would have to be reasoned out, such as the cause of an open incident, are left to Stage 2, after the
trap map is opened (D-044). Every chain shape is enumerated, shuffled with random.Random(SEED), and
taken in order; a chain is skipped when its answer is not unique, when its answer or start is
already used, or when a shape has reached its quota. The wording comes from fixed templates, chosen
with the same generator. Writes eval/questions/d1.jsonl, which stays unfrozen until Member 1
confirms it.
"""

import importlib.util
import json
import random
import sys
from collections.abc import Callable
from pathlib import Path

from relatepack.store import open_store

ROOT = Path(__file__).resolve().parents[1]
STORE, OUT = ROOT / "data" / "eng_vault.rl", ROOT / "eval" / "questions" / "d1.jsonl"
SEED = 20261211
DEV_SHARE = 0.3


def rows(db, query: str) -> list[dict]:
    return [dict(r) for r in db.execute(query).fetchall()]


def shapes(db) -> list[tuple[str, str, int, list[dict], Callable[[dict], tuple], list[str]]]:
    """(name, group, quota, chains, chain -> (gold, chain ids), templates)."""
    return [
        (
            "caused",
            "one_hop",
            4,
            rows(
                db,
                "MATCH (i:Incident)-[:CAUSED_BY]->(p:PR) RETURN i.id AS inc, p.id AS pr ORDER BY inc",
            ),
            lambda c: (c["pr"], []),
            [
                "Which change is recorded as the cause of {inc}?",
                "What does the incident note for {inc} name as its cause?",
            ],
        ),
        (
            "fixed",
            "one_hop",
            3,
            rows(
                db,
                "MATCH (i:Incident)-[:RESOLVED_BY]->(p:PR) RETURN i.id AS inc, p.id AS pr ORDER BY inc",
            ),
            lambda c: (c["pr"], []),
            ["Which PR resolved {inc}?", "What change closed out {inc}?"],
        ),
        (
            "owner",
            "one_hop",
            3,
            rows(
                db,
                "MATCH (t:Team)-[:OWNS]->(s:Service) RETURN s.id AS svc, t.id AS team ORDER BY svc",
            ),
            lambda c: (c["team"], []),
            ["Who is on call for {svc}?", "Which team should be paged when {svc} misbehaves?"],
        ),
        (
            "cause_setting",
            "two_hop",
            5,
            rows(
                db,
                "MATCH (i:Incident)-[:CAUSED_BY]->(p:PR)-[:MODIFIED]->(x) "
                "WITH i, p, collect(x.id) AS xs WHERE size(xs) = 1 "
                "RETURN i.id AS inc, p.id AS pr, xs[0] AS x ORDER BY inc",
            ),
            lambda c: (c["x"], [c["inc"], c["pr"], c["x"]]),
            [
                "What did the change recorded as causing {inc} modify?",
                "Which setting or service was touched by the change blamed for {inc}?",
            ],
        ),
        (
            "affected_owner",
            "two_hop",
            3,  # only 3 teams own an affected service
            rows(
                db,
                "MATCH (i:Incident)-[:AFFECTED]->(s:Service)<-[:OWNS]-(t:Team) "
                "WITH i, collect(DISTINCT t.id) AS ts, collect(DISTINCT s.id) AS ss "
                "WHERE size(ts) = 1 AND size(ss) = 1 RETURN i.id AS inc, ss[0] AS svc, ts[0] AS team ORDER BY inc",
            ),
            lambda c: (c["team"], [c["inc"], c["svc"], c["team"]]),
            [
                "Which team owns the service that {inc} hit?",
                "Who should be paged for the service affected in {inc}?",
            ],
        ),
        (
            # A fix changes the same setting its cause did, so a "what did the fix change" shape
            # repeats the cause_setting answers; readers of any PR's setting are drawn instead.
            "change_reader",
            "two_hop",
            4,
            rows(
                db,
                "MATCH (p:PR)-[:MODIFIED]->(c:Config) WITH p, collect(c) AS cs WHERE size(cs) = 1 "
                "WITH p, cs[0] AS c MATCH (c)<-[:READS]-(s:Service) "
                "WITH p, c, collect(s.id) AS ss WHERE size(ss) = 1 "
                "RETURN p.id AS pr, c.id AS cfg, ss[0] AS svc ORDER BY pr",
            ),
            lambda c: (c["svc"], [c["pr"], c["cfg"], c["svc"]]),
            [
                "Which service reads the setting that {pr} changed?",
                "{pr} edited one setting; which service consumes it?",
            ],
        ),
        (
            "cause_reader",
            "three_four_hop",
            4,
            rows(
                db,
                "MATCH (i:Incident)-[:CAUSED_BY]->(p:PR)-[:MODIFIED]->(c:Config)<-[:READS]-(s:Service) "
                "WITH i, p, c, collect(s.id) AS ss WHERE size(ss) = 1 "
                "RETURN i.id AS inc, p.id AS pr, c.id AS cfg, ss[0] AS svc ORDER BY inc",
            ),
            lambda c: (c["svc"], [c["inc"], c["pr"], c["cfg"], c["svc"]]),
            [
                "Which service reads the setting changed by the change blamed for {inc}?",
                "The change recorded as causing {inc} modified a setting; which service consumes it?",
            ],
        ),
        (
            "cause_owner",
            "three_four_hop",
            4,
            rows(
                db,
                "MATCH (i:Incident)-[:CAUSED_BY]->(p:PR)-[:MODIFIED]->(c:Config)<-[:READS]-(s:Service)<-[:OWNS]-(t:Team) "
                "WITH i, p, c, s, collect(t.id) AS ts WHERE size(ts) = 1 "
                "RETURN i.id AS inc, p.id AS pr, c.id AS cfg, s.id AS svc, ts[0] AS team ORDER BY inc",
            ),
            lambda c: (c["team"], [c["inc"], c["pr"], c["cfg"], c["svc"], c["team"]]),
            [
                "Which team owns the service that reads the setting changed by the cause of {inc}?",
                "Who would be paged for the service that consumes the setting the change behind {inc} altered?",
            ],
        ),
        (
            "cause_rule",
            "three_four_hop",
            4,
            rows(
                db,
                "MATCH (i:Incident)-[:CAUSED_BY]->(p:PR)-[:MODIFIED]->(c:Config)<-[:GOVERNS]-(a:ADR) "
                "WHERE a.status = 'active' WITH i, p, c, collect(a.id) AS adrs WHERE size(adrs) = 1 "
                "RETURN i.id AS inc, p.id AS pr, c.id AS cfg, adrs[0] AS adr ORDER BY inc",
            ),
            lambda c: (c["adr"], [c["inc"], c["pr"], c["cfg"], c["adr"]]),
            [
                "Which decision record, still in force, governs the setting changed by the cause of {inc}?",
                "The change blamed for {inc} modified a setting; which active decision record sets the rule for it?",
            ],
        ),
        (
            "change_owner",
            "three_four_hop",
            4,
            rows(
                db,
                "MATCH (p:PR)-[:MODIFIED]->(c:Config) WITH p, collect(c) AS cs WHERE size(cs) = 1 "
                "WITH p, cs[0] AS c MATCH (c)<-[:READS]-(s:Service)<-[:OWNS]-(t:Team) "
                "WITH p, c, collect(s.id) AS ss, collect(t.id) AS ts WHERE size(ss) = 1 "
                "RETURN p.id AS pr, c.id AS cfg, ss[0] AS svc, ts[0] AS team ORDER BY pr",
            ),
            lambda c: (c["team"], [c["pr"], c["cfg"], c["svc"], c["team"]]),
            [
                "Which team owns the service that reads the setting {pr} changed?",
                "Who is on call for the service that consumes the setting {pr} edited?",
            ],
        ),
        (
            "rule_in_force",
            "policy",
            6,
            rows(
                db,
                "MATCH (a:ADR)-[:GOVERNS]->(c:Config) WHERE a.status = 'active' "
                "WITH c, collect(a.id) AS adrs WHERE size(adrs) = 1 RETURN c.id AS cfg, adrs[0] AS adr ORDER BY cfg",
            ),
            lambda c: (c["adr"], []),
            [
                "Which decision record is in force for {cfg} today?",
                "What is the current architecture decision that governs {cfg}?",
            ],
        ),
    ]


NEGATIVE_TEMPLATES = {
    "no_rule": "Which decision record governs {cfg}?",
    "open": "Which PR resolved {inc}?",
    "absent": "Which team owns {svc}?",
}


def negatives(db) -> list[tuple[str, dict]]:
    found = [
        ("no_rule", r)
        for r in rows(
            db,
            "MATCH (c:Config) WHERE NOT EXISTS { MATCH (:ADR)-[:GOVERNS]->(c) } RETURN c.id AS cfg ORDER BY cfg",
        )
    ]
    found += [
        ("open", r)
        for r in rows(
            db,
            "MATCH (i:Incident) WHERE i.status = 'open' AND NOT EXISTS { MATCH (i)-[:RESOLVED_BY]->() } RETURN i.id AS inc ORDER BY inc",
        )
    ]
    # Services of the upstream demo that the vault leaves out (data/vault_SOURCES.md).
    found += [("absent", {"svc": s}) for s in ("emailservice", "recommendationservice")]
    return found


def checker():
    """eval/check_questions.py (D-038), so a drawn question that fails it is skipped."""
    spec = importlib.util.spec_from_file_location("check", ROOT / "eval" / "check_questions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def draw() -> list[dict]:
    db = open_store(STORE)
    check = checker()
    nodes = check.load_nodes(db)
    try:
        rng = random.Random(SEED)
        drawn, used_answers, used_starts = [], set(), {}
        for name, group, quota, chains, answer, templates in shapes(db):
            chains = list(chains)
            rng.shuffle(chains)
            taken = 0
            for c in chains:
                if taken == quota:
                    break
                gold, chain = answer(c)
                start = next(iter(c.values()))
                key = (group, gold)
                if key in used_answers or used_starts.get(start, 0) >= 2:
                    continue
                text = rng.choice(templates).format(**c)
                probe = {"id": "probe", "question": text, "gold_node_ids": [gold]}
                if not check.check(probe, nodes).ok:
                    continue  # fails D-038 (an id whose words are also a title): next chain
                used_answers.add(key)
                used_starts[start] = used_starts.get(start, 0) + 1
                drawn.append(
                    {
                        "group": group,
                        "shape": name,
                        "question": text,
                        "gold_node_ids": [gold],
                        "gold_chain": chain,
                        "gold_rule": gold if group == "policy" or name == "cause_rule" else "",
                    }
                )
                taken += 1
            if taken < quota:  # the pool ran out, as in D-041; reported, never padded
                print(f"{name}: {taken} of {quota} (pool exhausted)", file=sys.stderr)
        pool = negatives(db)
        rng.shuffle(pool)
        kept = 0
        for kind, c in pool:
            if kept == 8:
                break
            text = NEGATIVE_TEMPLATES[kind].format(**c)
            if not check.check({"id": "probe", "question": text, "gold_node_ids": []}, nodes).ok:
                continue
            kept += 1
            drawn.append(
                {
                    "group": "negative",
                    "shape": kind,
                    "question": text,
                    "gold_node_ids": [],
                    "gold_chain": [],
                    "gold_rule": "",
                }
            )
    finally:
        db.close()
    # 30% dev per group, drawn with the same generator.
    by_group: dict[str, list[dict]] = {}
    for q in drawn:
        by_group.setdefault(q["group"], []).append(q)
    for items in by_group.values():
        dev = set(rng.sample(range(len(items)), round(DEV_SHARE * len(items))))
        for i, q in enumerate(items):
            q["split"] = "dev" if i in dev else "test"
    questions = []
    for n, q in enumerate(drawn, 1):
        chain = q["gold_chain"]
        questions.append(
            {
                "id": f"d1-{n:03d}",
                "dataset": "D1",
                "split": q["split"],
                "group": q["group"],
                "question": q["question"],
                "gold_node_ids": q["gold_node_ids"],
                "expects_abstain": q["group"] == "negative",
                "gold_chain": chain,
                # D-040: every chain question here names only the chain's start, so its final ask
                # cannot be answered without following the chain. Member 1 confirms each label.
                "needs_chain": True if len(chain) >= 3 else None,
                "gold_prevention": "",
                "gold_rule": q["gold_rule"],
                "as_of": "",
                "notes": f"Stage 1, drawn: {q['shape']} (D-059).",
            }
        )
    return questions


def main() -> int:
    questions = draw()
    OUT.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions), "utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(questions)} questions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
