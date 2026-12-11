"""The MCP server, through an in-memory MCP client: tools, resources and offline use."""

import json

import anyio
import pytest
from mcp.client.client import Client

from relatepack import mcp_server


def call(coro_fn):
    return anyio.run(coro_fn)


@pytest.fixture(autouse=True)
def seed_store(monkeypatch):
    monkeypatch.setenv("RELATEPACK_STORE", "fixture")
    for name in ("OLLAMA_HOST", "RELATEPACK_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(mcp_server, "_askers", {})


def test_tools_and_resources_over_mcp(subtests):
    async def run():
        async with Client(mcp_server.server) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            templates = await client.list_resource_templates()
            resources = await client.list_resources()
            schema = await client.read_resource("relatepack://schema")
            node = await client.read_resource("relatepack://node/INC-88")
            return (
                tools,
                templates,
                resources,
                json.loads(schema.contents[0].text),
                json.loads(node.contents[0].text),
            )

    tools, templates, resources, schema, node = call(run)
    with subtests.test("lists tools and resources"):
        assert tools == {"ask", "compile_context", "verify_citations"}
        assert [str(r.uri) for r in resources.resources] == ["relatepack://schema"]
        assert [t.uri_template for t in templates.resource_templates] == [
            "relatepack://node/{node_id}"
        ]
    with subtests.test("reads schema and node resources"):
        assert schema["labels"]["Incident"] >= 1 and "AFFECTED" in schema["relationship_types"]
        assert "Incident" in node["labels"]
        assert ["INC-88", "AFFECTED", "svc-checkout"] in node["links"]


def test_compile_verify_and_ask_over_mcp(subtests):
    async def run():
        async with Client(mcp_server.server) as client:
            compiled = await client.call_tool(
                "compile_context", {"question": "Did PR 415 fix INC-88?"}
            )
            data = compiled.structured_content
            alias = {v: k for k, v in data["compilation"]["aliases"].items()}
            answer = f"Incident INC-88 [{alias['INC-88']}] was resolved by PR pr-415 [{alias['pr-415']}]."
            checked = await client.call_tool(
                "verify_citations", {"answer": answer, "compilation": data["compilation"]}
            )
            wrong = await client.call_tool(
                "verify_citations",
                {
                    "answer": answer.replace("resolved by", "caused by"),
                    "compilation": data["compilation"],
                },
            )
            first = await client.call_tool("ask", {"question": "Did PR 415 fix INC-88?"})
            again = await client.call_tool(
                "ask", {"question": "Who owns it?", "context": "Is checkout-api down?"}
            )
            return (
                data,
                checked.structured_content,
                wrong.structured_content,
                first.structured_content,
                again.structured_content,
            )

    data, checked, wrong, first, again = call(run)
    with subtests.test("compile then verify"):
        assert data["status"] == "GROUNDED" and data["ir"].startswith("# RelatePack IR")
        assert checked["ok"] and checked["grounding_score"] == 1.0
        assert not wrong["ok"] and wrong["gated_answer"].strip() == "Not enough information."
    with subtests.test("ask over mcp"):
        assert first["status"]["label"] == "Confirmed" and "PR #415" in first["answer"]
        assert "Payments Team" in again["answer"]
        assert list(mcp_server._askers) == ["fixture"]
