"""One call from a question to a checked answer (docs/INTEGRATION_PLAN.md, W1 to W3).

    from relatepack import ask
    result = ask("Which PR caused INC-88?", store="data/eng_vault.rl")
    print(result.answer, result.status["label"])

The flow is the benchmark's own: compile, answer, verify. Nothing here changes the prompt or a
default. What is added: the failing sentences are dropped, one status says how far the answer is
established, and the result is worded for people. Graph detail (ids, relationship types, the [N...]
references, verdicts) is kept only under `details`.
"""

import json
import queue
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Self

import relate

from relatepack import adapters
from relatepack.answer import (
    CITATIONS,
    SAYS,
    STRUCTURE,
    AnswererUnavailable,
    Generation,
    answer_schema,
    from_structured,
    generate,
    graph_draft,
    ollama_host,
    openai_endpoint,
    openai_generate,
    prompt_for,
)
from relatepack.compiler import compile_question, match_anchors, profile_for_store
from relatepack.cypher import open_fixture, plain, read_nodes
from relatepack.intent import Intent, Profile, TimeRule, default_profile
from relatepack.packer import Status
from relatepack.search import search_for
from relatepack.time_order import CLAIM
from relatepack.verifier import ABSTENTION, FAILING, Verdict, verify

RESULT_FORMAT = 1  # version of the result below; docs/schema/ask-result.json describes it
MAX_TOKENS = 450
RELATED = 5  # nearby facts shown at most

# Status codes for programs, labels for people (INTEGRATION_PLAN section 8).
LABELS = {
    "grounded": "Confirmed",
    "partly_grounded": "Likely",
    "not_enough_information": "Couldn't establish",
    "needs_clarification": "Which one did you mean?",
}

# The model's reply, or a Generation with its token counts. It gets the compilation and the prompt.
Answerer = Callable[[Mapping[str, Any], str], "str | Generation"]

_ALIASES = re.compile(r"\s*\[N\d+(?:\s*[,;]\s*N\d+)*\]")
_AMBIGUOUS = re.compile(r"^'(?P<phrase>.+)' matches (?P<ids>.+); used ")
_NOT_FOUND = "not found in the store: "


# A fact line copied from the prompt, after its [N...] references are removed:
# Incident:INC-88 "504 spike" (sev=SEV-1) --RESOLVED_BY (props)--> PR:pr-415 "Raise TTL" (...)
def _part(group: str) -> str:
    """One end of a fact line: Label:id, then an optional "title" and (properties)."""
    return rf'(?:[A-Z]\w*):(?P<{group}>[^\s"]+)(?:\s+"[^"]*")?(?:\s+\([^)]*\))?'


_FACT_LINE = re.compile(
    _part("src") + r"\s+--(?P<rel>[A-Z][A-Z_]*)(?:\s+\([^)]*\))?-->\s+" + _part("dst")
)
_LABELLED = re.compile(r"\b[A-Z][\w]*:(?=[\w-])")  # "Team:team-payments" -> "team-payments"
_ARROW = re.compile(r"\s*--(?P<rel>[A-Z][A-Z_]*)(?:\s+\([^)]*\))?-->\s*")  # any arrow left
# Properties that tell a person where a record lives, in order of preference.
_PLACES = ("url", "link", "path", "file", "source", "repo")
_DESCRIPTIONS = ("title", "summary", "rule_text", "description")


@dataclass(frozen=True)
class AskResult:
    question: str
    answer: str
    status: dict[str, str]
    explanation: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    choices: list[str] = field(default_factory=list)
    extras: dict[str, list[str]] = field(default_factory=dict)
    sources: list[dict[str, str]] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answer": self.answer,
            "status": dict(self.status),
            "explanation": list(self.explanation),
            "related": list(self.related),
            "missing": list(self.missing),
            "choices": list(self.choices),
            "extras": {k: list(v) for k, v in self.extras.items()},
            "sources": [dict(s) for s in self.sources],
            "details": self.details,
        }


def model_answerer(model: str | None = None, endpoint: str | None = None) -> Answerer | None:
    """The model to ask: an OpenAI-compatible server if an endpoint is given or set in
    RELATEPACK_ENDPOINT, else Ollama if OLLAMA_HOST is set, else None."""
    endpoint = endpoint or openai_endpoint()
    if endpoint:
        return lambda c, prompt: openai_generate(
            prompt, endpoint=endpoint, model=model, schema=answer_schema(c)
        )
    if ollama_host():
        return lambda c, prompt: generate(prompt, model=model, schema=answer_schema(c))
    return None


class Names:
    """How the records of one compilation are named for people."""

    def __init__(self, compilation: Mapping[str, Any]):
        self.nodes = {n["id"]: n for n in compilation["nodes"]}

    def add(self, db: relate.Connection, ids: Sequence[str]) -> None:
        """Learn records that are not in the prompt, such as the end of a gap, from the store."""
        for n in read_nodes(db, [i for i in ids if i not in self.nodes]):
            self.nodes[n.id] = {"id": n.id, "labels": list(n.labels), "props": dict(n.props)}

    def kind(self, node_id: str) -> str:
        labels = [x for x in self.nodes.get(node_id, {}).get("labels", ()) if x != "Entity"]
        label = labels[0] if labels else "Record"
        return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)  # "ServiceAccount" -> "Service Account"

    def name(self, node_id: str) -> str:
        props = self.nodes.get(node_id, {}).get("props", {})
        if props.get("number") is not None:
            return f"{self.kind(node_id)} #{props['number']}"
        return str(props.get("name") or props.get("key") or node_id)

    def say(self, src: str, rel: str, dst: str) -> str:
        verb = SAYS.get(rel, rel.lower().replace("_", " "))
        return f"{self.name(src)} {verb} {self.name(dst)}."

    def plain(self, text: str) -> str:
        """Remove [N...] references and put names in place of ids."""
        text = _ALIASES.sub("", text)
        text = _FACT_LINE.sub(lambda m: self.say(m["src"], m["rel"], m["dst"]).rstrip("."), text)
        text = _LABELLED.sub("", text)
        text = _ARROW.sub(
            lambda m: " " + SAYS.get(m["rel"], m["rel"].lower().replace("_", " ")) + " ", text
        )
        for node_id in sorted(self.nodes, key=len, reverse=True):
            name = self.name(node_id)
            if name == node_id:
                continue
            kind = self.kind(node_id)
            text = re.sub(
                rf"(?<![\w-])(?:{re.escape(kind)}\s+)?{re.escape(node_id)}(?![\w-])",
                name.replace("\\", "\\\\"),
                text,
            )
        return text.strip()

    def choice(self, node_id: str) -> str:
        """A name to pick from, with what it is, since two records may share a name."""
        found = self.source(node_id)
        about = (
            f"{found['kind']}: {found['description']}" if "description" in found else found["kind"]
        )
        return f"{found['name']} ({about})"

    def source(self, node_id: str) -> dict[str, str]:
        props = plain(dict(self.nodes.get(node_id, {}).get("props", {})))
        found = {"name": self.name(node_id), "kind": self.kind(node_id)}
        description = next((str(props[k]) for k in _DESCRIPTIONS if props.get(k)), "")
        if description and description != found["name"]:
            found["description"] = description
        place = next((str(props[k]) for k in _PLACES if props.get(k)), "")
        if place:
            found["location"] = place
        return found


class Asker:
    """Keeps one store open and answers questions against it (for `serve` and MCP)."""

    def __init__(
        self,
        store: str = "fixture",
        *,
        model: str | None = None,
        endpoint: str | None = None,
        max_tokens: int = MAX_TOKENS,
        profile: Profile | None = None,
        retry: int = 0,
        answerer: Answerer | None = None,
        use_model: bool = True,
    ):
        self.store = store
        self.db: relate.Connection = (
            open_fixture() if store == "fixture" else adapters.open_source(store)
        )
        self.profile, self.generic = profile_for_store(self.db, profile or default_profile())
        self.max_tokens = max_tokens
        self.retry = retry
        self.model = model
        self.answerer = answerer or (model_answerer(model, endpoint) if use_model else None)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # -- steps --------------------------------------------------------------------------------

    def _compile(self, question: str) -> dict[str, Any]:
        search, note = search_for(self.store, question)
        try:
            data = compile_question(
                self.db,
                question,
                max_tokens=self.max_tokens,
                profile=None if self.generic else self.profile,
                search=search,
            ).to_json()
        finally:
            if search is not None:
                search.chunks.close()
        if note:
            data["warnings"].append(note)
        return data

    def _names_in(self, text: str) -> list[str]:
        matches, _ = match_anchors(self.db, text, self.profile)
        return [m.id for m in matches]

    def _choices(self, compilation: Mapping[str, Any]) -> list[str]:
        """Names a person may have meant: an ambiguous match, or a name not in the store that
        starts like one that is ("session-cache-v2" and session-cache). Never guessed."""
        ids: list[str] = []
        for warning in compilation["warnings"]:
            if m := _AMBIGUOUS.match(warning):
                ids += [i.strip() for i in m["ids"].split(",")]
            elif warning.startswith(_NOT_FOUND) and not compilation["anchors"]:
                for unknown in warning[len(_NOT_FOUND) :].split(", "):
                    ids += self._like(unknown.strip().lower())
        return list(dict.fromkeys(ids))

    def _like(self, unknown: str) -> list[str]:
        rows = self.db.execute(
            "MATCH (n:Entity) RETURN n.id AS id, n.name AS name, n.key AS key ORDER BY id"
        ).fetchall()
        found = []
        for row in rows:
            for value in (row["id"], row["name"], row["key"]):
                v = str(value or "").lower()
                if (
                    len(v) >= 3
                    and v != unknown
                    and (unknown.startswith(v) or v.startswith(unknown))
                ):
                    found.append(row["id"])
                    break
        return found

    def _answer(self, compilation: Mapping[str, Any], prompt: str) -> tuple[str, dict[str, Any]]:
        """The model's reply and how it was made; the graph's own draft when no model answers."""
        if self.answerer is not None:
            try:
                reply = self.answerer(compilation, prompt)
            except AnswererUnavailable as error:
                return graph_draft(compilation), {
                    "answer_source": "graph",
                    "model_error": str(error),
                }
            if isinstance(reply, Generation):
                return _sentences(reply.text, compilation), {
                    "answer_source": "model",
                    "model": reply.model,
                    "prompt_tokens": reply.prompt_tokens,
                    "output_tokens": reply.output_tokens,
                }
            return _sentences(str(reply), compilation), {
                "answer_source": "model",
                "model": self.model,
            }
        return graph_draft(compilation), {"answer_source": "graph"}

    # -- the call -----------------------------------------------------------------------------

    def ask(self, question: str, *, context: str | None = None) -> AskResult:
        """Answer one question. `context` is the previous question in a conversation: when this
        one names nothing the store knows, the names in the previous one are used."""
        compilation = self._compile(question)
        if not compilation["anchors"] and context:
            carried = self._names_in(context)
            if carried:
                question_used = f"{question} ({', '.join(carried)})"
                compilation = self._compile(question_used)
                compilation["warnings"].append(
                    f"names carried from the previous question: {carried}"
                )
        return self._result(question, compilation)

    def _result(self, question: str, c: dict[str, Any]) -> AskResult:
        names = Names(c)
        gap_ends = [i for g in c["gaps"] for i in (g["start"], g["end"]) if i]
        names.add(self.db, [*c["anchors"], *gap_ends])
        details: dict[str, Any] = {
            "format": RESULT_FORMAT,
            "intent": c["intent"],
            "anchors": c["anchors"],
            "compile_status": c["status"],
            "budget": c["budget"],
            "used": c["used"],
            "sha256": c["sha256"],
            "edges": [[e["src"], e["rel"], e["dst"], e["part"]] for e in c["edges"]],
            "aliases": c["aliases"],
            "warnings": c["warnings"],
            "prevention": c["prevention"],
            "findings": [],
            "removed": [],
            "retries": 0,
        }

        def done(code: str, answer: str, **parts: Any) -> AskResult:
            return AskResult(
                question=question,
                answer=answer,
                status={"code": code, "label": LABELS[code]},
                details=details,
                **parts,
            )

        choices = self._choices(c)
        names.add(self.db, choices)
        if choices:
            asked = [w[len(_NOT_FOUND) :] for w in c["warnings"] if w.startswith(_NOT_FOUND)]
            lead = (
                f"I couldn't find {asked[0]}." if asked else "That name fits more than one record."
            )
            return done(
                "needs_clarification",
                f"{lead} Did you mean one of these?",
                choices=[names.choice(i) for i in choices],
            )

        missing = self._missing(c, names)
        if c["status"] == Status.NO_GROUNDED_PATH:
            return done(
                "not_enough_information",
                "I couldn't establish an answer from the available records.",
                missing=missing,
                related=self._related(c, names, set()),
            )

        # Arm G with constrained output, as D1 runs use (D-063): plain cited sentences, or abstain.
        prompt = prompt_for(f"{CITATIONS}\n\n{c['ir']}\n\n{STRUCTURE}", c["question"])
        text, how = self._answer(c, prompt)
        details.update(how)
        report = verify(text, c)
        for _ in range(self.retry if how["answer_source"] == "model" else 0):
            failed = [f for f in report.findings if f.verdict in FAILING]
            if not failed:
                break
            notes = "\n".join(f"- {f.sentence} ({f.reason})" for f in failed)
            again = f"{prompt}\n\nYour previous answer had sentences the facts do not support:\n{notes}\nAnswer again."
            text2, _how2 = self._answer(c, again)
            report2 = verify(text2, c)
            details["retries"] += 1
            if _score(report2) > _score(report):
                text, report = text2, report2

        if how["answer_source"] == "model" and not _kept(report):
            details["model_answer"] = text  # kept so the fallback can be explained
            text = graph_draft(c)  # nothing the model said held up: the graph answers instead
            report = verify(text, c)
            details["answer_source"] = "graph"

        details["raw_answer"] = text
        details["findings"] = [
            {"sentence": f.sentence, "verdict": str(f.verdict), "reason": f.reason}
            for f in report.findings
        ]
        details["removed"] = [
            {"sentence": f.sentence, "verdict": str(f.verdict), "reason": f.reason}
            for f in report.findings
            if f.verdict in FAILING
        ]
        kept = _kept(report)
        explanation, used = self._explanation(c, names)
        parts = {
            "explanation": explanation,
            "related": self._related(c, names, used),
            "extras": self._extras(c, names),
            "sources": [names.source(i) for i in self._source_ids(c, used)],
        }
        if not kept:
            return done(
                "not_enough_information",
                "I couldn't establish an answer from the available records.",
                missing=missing,
                **{k: v for k, v in parts.items() if k == "related"},
            )
        answer = " ".join(names.plain(f.sentence) for f in kept)
        direct = self._direct(c)
        if direct is False:
            missing.insert(
                0,
                "No record states the cause directly; the answer is the most strongly linked change.",
            )
        guessed = any(m["by"] == "hybrid" for m in c.get("anchor_matches", ()))
        if guessed:  # D-050: search chose the records, so they may not be the ones meant
            missing.insert(
                0,
                "The records were found by searching, not by name; check they are the ones you meant.",
            )
        grounded = (
            c["status"] == Status.GROUNDED
            and not guessed
            and not details["removed"]
            and all(f.verdict is Verdict.SUPPORTED for f in kept)
            and direct is not False
        )
        return done("grounded" if grounded else "partly_grounded", answer, missing=missing, **parts)

    # -- the general sections -----------------------------------------------------------------

    def _best_path(self, c: Mapping[str, Any]) -> list[tuple[str, str, str]]:
        if c["candidates"]:
            return [tuple(e) for e in c["candidates"][0]["path"]]
        return [(e["src"], e["rel"], e["dst"]) for e in c["edges"] if e["part"] == "proof"]

    def _explanation(self, c: Mapping[str, Any], names: Names) -> tuple[list[str], set[tuple]]:
        path = self._best_path(c)
        return [names.say(*e) for e in path], set(path)

    def _related(self, c: Mapping[str, Any], names: Names, used: set[tuple]) -> list[str]:
        facts = [(e["src"], e["rel"], e["dst"]) for e in c["edges"]]
        return [names.say(*e) for e in facts if e not in used][:RELATED]

    def _missing(self, c: Mapping[str, Any], names: Names) -> list[str]:
        found = []
        for warning in c["warnings"]:
            if warning.startswith(_NOT_FOUND):
                found.append(f"Nothing named {warning[len(_NOT_FOUND) :]} is recorded.")
            elif warning.startswith("no entity in the question was found"):
                found.append(
                    "The question names nothing the records know; name a record by its name."
                )
        for gap in c["gaps"]:
            a = names.name(gap["start"])
            if gap["end"] is None:
                found.append(f"No {gap.get('target') or 'record'} is linked to {a}.")
                continue
            b = names.name(gap["end"])
            found.append(
                {
                    "time_order": f"{a} and {b} are linked only in an order of events that rules it out.",
                    "too_far": f"{a} and {b} are connected only through a long chain of records.",
                    "edge_types": f"{a} and {b} are connected only through links that show no cause or fix.",
                }.get(gap["reason"], f"No record links {a} to {b}.")
            )
        return found

    def _extras(self, c: Mapping[str, Any], names: Names) -> dict[str, list[str]]:
        prevention = c.get("prevention")
        if not prevention or prevention.get("links") is None:
            return {}
        links = prevention["links"]
        if not links:
            return {
                "prevention": ["Another route remains, so no single link would have prevented it."]
            }
        return {
            "prevention": [
                "The chain depends on each of these links; stopping any one would have prevented it:",
                *(names.say(*link) for link in links),
            ]
        }

    def _source_ids(self, c: Mapping[str, Any], used: set[tuple]) -> list[str]:
        ids = list(c["anchors"])
        for src, _rel, dst in sorted(used):
            ids += [src, dst]
        return [i for i in dict.fromkeys(ids)]

    def _direct(self, c: Mapping[str, Any]) -> bool | None:
        """For an intent with a time rule: does the answer rest on a link that states the claim
        itself (a cause, a fix)? None when the intent states no such claim."""
        try:
            rule = (
                TimeRule.NONE
                if self.generic
                else self.profile.intents[Intent(c["intent"])].time_rule
            )
        except (KeyError, ValueError):
            return None
        claim = CLAIM.get(rule)
        if claim is None:
            return None
        return any(rel == claim for _s, rel, _d in self._best_path(c))


class AskWorker:
    """One Asker on a thread of its own, for servers that answer on many threads: a Relate
    connection may only be used on the thread that opened it. Questions are answered in turn."""

    def __init__(self, make: Callable[[], Asker]):
        self._jobs: queue.Queue = queue.Queue()
        ready: queue.Queue = queue.Queue(maxsize=1)
        self._thread = threading.Thread(target=self._run, args=(make, ready), daemon=True)
        self._thread.start()
        started = ready.get()
        if isinstance(started, BaseException):
            raise started
        self.has_model: bool = started

    def _run(self, make: Callable[[], Asker], ready: queue.Queue) -> None:
        try:
            asker = make()
        except Exception as error:  # noqa: BLE001 - passed to the caller of __init__
            ready.put(error)
            return
        ready.put(asker.answerer is not None)
        with asker:
            while (job := self._jobs.get()) is not None:
                (question, context), reply = job
                try:
                    reply.put(asker.ask(question, context=context))
                except Exception as error:  # noqa: BLE001 - passed to the caller of ask
                    reply.put(error)

    def ask(self, question: str, *, context: str | None = None) -> AskResult:
        reply: queue.Queue = queue.Queue(maxsize=1)
        self._jobs.put(((question, context), reply))
        result = reply.get()
        if isinstance(result, BaseException):
            raise result
        return result

    def close(self) -> None:
        self._jobs.put(None)
        self._thread.join(timeout=30)


def _sentences(text: str, compilation: Mapping[str, Any]) -> str:
    """A constrained reply as cited sentences (P12.6); any other reply as it came."""
    if text.lstrip().startswith("{"):
        try:
            json.loads(text)
        except ValueError:
            return text
        return from_structured(text, compilation)
    return text


def _kept(report: Any) -> list[Any]:
    return [
        f
        for f in report.findings
        if f.verdict not in FAILING and not f.sentence.strip().startswith(ABSTENTION)
    ]


def _score(report: Any) -> tuple[int, int]:
    supported = sum(f.verdict is Verdict.SUPPORTED for f in report.findings)
    failing = sum(f.verdict in FAILING for f in report.findings)
    return supported, -failing


def ask(
    question: str,
    store: str = "fixture",
    *,
    model: str | None = None,
    endpoint: str | None = None,
    max_tokens: int = MAX_TOKENS,
    profile: Profile | None = None,
    retry: int = 0,
    answerer: Answerer | None = None,
    use_model: bool = True,
    context: str | None = None,
) -> AskResult:
    """Answer one question from a store: compile, answer, verify, and drop what fails. With no
    model reachable (or use_model=False) the graph's own draft answers."""
    with Asker(
        store,
        model=model,
        endpoint=endpoint,
        max_tokens=max_tokens,
        profile=profile,
        retry=retry,
        answerer=answerer,
        use_model=use_model,
    ) as asker:
        return asker.ask(question, context=context)


# -- rendering for people -----------------------------------------------------------------------

_SECTIONS = (("Why", "explanation"), ("Related", "related"), ("Missing", "missing"))


def _section_lists(result: AskResult) -> list[tuple[str, Sequence[str]]]:
    found = [(title, getattr(result, key)) for title, key in _SECTIONS]
    found += [(key.replace("_", " ").capitalize(), items) for key, items in result.extras.items()]
    sources = [
        s["name"]
        + f" ({s['kind']})"
        + (f": {s['description']}" if s.get("description") else "")
        + (f" [{s['location']}]" if s.get("location") else "")
        for s in result.sources
    ]
    found.append(("Sources", sources))
    return [(t, items) for t, items in found if items]


def render_text(result: AskResult) -> str:
    """The answer as the `ask` command prints it."""
    lines = [result.answer, "", f"[{result.status['label']}]"]
    if result.choices:
        lines += ["", *(f"  - {c}" for c in result.choices)]
    for title, items in _section_lists(result):
        lines += ["", f"{title}:", *(f"  - {i}" for i in items)]
    return "\n".join(lines) + "\n"


def render_markdown(result: AskResult) -> str:
    """The answer as a chat app shows it: answer, status, then the rest folded away."""
    lines = [result.answer, "", f"**{result.status['label']}**"]
    if result.choices:
        lines += ["", *(f"- {c}" for c in result.choices)]
    sections = _section_lists(result)
    if sections:
        lines += ["", "<details><summary>Why, sources and what is missing</summary>", ""]
        for title, items in sections:
            lines += [f"**{title}**", "", *(f"- {i}" for i in items), ""]
        lines.append("</details>")
    return "\n".join(lines) + "\n"
