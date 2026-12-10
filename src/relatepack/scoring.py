"""Whether a reply names its gold entities (D-039; SPEC, "Abstention and denial scoring").

Aliases are generated from the store by eval/make_aliases.py and committed before any arm runs. The
same aliases and the same matching rule apply to every arm. Matching ignores case, a hyphen equals a
space, and an alias must stand as whole words. A flag matches only in its -- form.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any
from urllib.parse import urlparse

from relatepack.abstention import Reply, classify


def _words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower().replace("_", " ")))


def node_aliases(label: str, props: Mapping[str, Any]) -> list[str]:
    """The names a reply may use for a node, by the rules of D-039."""
    found: list[str] = []
    if label == "Flag":
        found += [f"--{_words(props.get('flag') or props.get('name') or '').replace(' ', '-')}"]
    elif label == "Command":
        word = props.get("word") or props.get("name") or props["id"]
        found += [f"relate {word}", word]
    elif label in ("Page", "CookbookRecipe"):  # by title or URL path
        path = urlparse(str(props.get("url") or "")).path.strip("/").removeprefix("docs/")
        title = props.get("title")
        # D-054: a one-word title ("Search") would match almost any reply, so such a page is
        # matched by its URL path only.
        if title and len(re.findall(r"[a-z0-9]+", title.lower())) < 2:
            title = None
        found += [title, path or None]
    elif label == "Section":
        found += [props.get("heading"), props.get("anchor")]
    else:  # Term, Capability, CookbookRecipe and any other label: by name, title or term
        found += [props.get("term"), props.get("name"), props.get("title")]
    out: list[str] = []
    for alias in found:
        if alias and alias.strip() and alias not in out:
            out.append(alias.strip())
    return out


def _pattern(alias: str) -> re.Pattern[str]:
    if alias.startswith("--"):
        body = r"[\s-]+".join(map(re.escape, re.findall(r"[a-z0-9]+", alias.lower())))
        return re.compile(rf"(?<![a-z0-9-])--{body}(?![a-z0-9])")
    body = r"[\s/_-]+".join(map(re.escape, re.findall(r"[a-z0-9]+", alias.lower())))
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])")


def names(reply: str, aliases: Iterable[str]) -> bool:
    text = reply.lower()
    return any(_pattern(a).search(text) for a in aliases)


def names_gold(reply: str, gold: Sequence[str], aliases: Mapping[str, Sequence[str]]) -> bool:
    """True when the reply names every gold entity."""
    return bool(gold) and all(names(reply, aliases[g]) for g in gold)


def score_reply(
    reply: str, question: Mapping[str, Any], aliases: Mapping[str, Sequence[str]]
) -> Reply:
    negative = bool(question["expects_abstain"])
    hit = not negative and names_gold(reply, question["gold_node_ids"], aliases)
    return classify(reply, question["question"], negative=negative, names_gold=hit)
