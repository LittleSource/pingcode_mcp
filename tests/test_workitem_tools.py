"""Unit tests for all 11 registered MCP tools (2 auth + 9 work item management)."""

import json
from types import SimpleNamespace

import httpx
import pytest
import respx

from pingcode_mcp.auth import EnterpriseTokenManager
from pingcode_mcp.client import PingCodeClient
from pingcode_mcp.config import PingCodeSettings
from pingcode_mcp.server import AppContext, create_server

EXPECTED_TOOLS = {
    "pingcode_get_auth_status",
    "pingcode_refresh_token",
    "pingcode_create_workitem",
    "pingcode_get_workitem",
    "pingcode_bulk_get_workitems",
    "pingcode_update_workitem",
    "pingcode_bulk_set_workitem_property",
    "pingcode_list_workitems",
    "pingcode_search_workitems",
    "pingcode_archive_workitem",
    "pingcode_delete_workitem",
}


def _make_settings() -> PingCodeSettings:
    return PingCodeSettings(_env_file=None, client_id="cid", client_secret="csec")


def _make_ctx(app_ctx: AppContext) -> SimpleNamespace:
    return SimpleNamespace(request_context=SimpleNamespace(lifespan_context=app_ctx))


async def test_all_11_tools_registered() -> None:
    server = create_server(_make_settings())
    tools = await server.list_tools()
    tool_names = {tool.name for tool in tools}
    assert tool_names == EXPECTED_TOOLS


@respx.mock
async def test_auth_and_all_9_workitem_tools_end_to_end() -> None:
    respx.get("https://open.pingcode.com/v2/auth/token").mock(
        return_value=httpx.Response(
            200,
            json={"access_token": "ent-tok", "token_type": "Bearer", "expires_in": 3600},
        )
    )
    create_route = respx.post("https://open.pingcode.com/v2/pjm/workitems").mock(
        return_value=httpx.Response(200, json={"id": "wi-new"})
    )
    get_route = respx.get("https://open.pingcode.com/v2/pjm/workitems/SCR-5").mock(
        return_value=httpx.Response(200, json={"id": "wi-5", "whole_identifier": "SCR-5"})
    )
    bulk_get_route = respx.post("https://open.pingcode.com/v2/pjm/workitems/bulk/get").mock(
        return_value=httpx.Response(200, json=[{"state": "success", "workitem": {"id": "wi-1"}}])
    )
    update_route = respx.patch("https://open.pingcode.com/v2/pjm/workitems/wi-5").mock(
        return_value=httpx.Response(200, json={"id": "wi-5", "title": "Updated"})
    )
    bulk_set_route = respx.post("https://open.pingcode.com/v2/pjm/workitems/bulk/set").mock(
        return_value=httpx.Response(200, json=[{"state": "success", "id": "wi-1"}])
    )
    list_route = respx.get("https://open.pingcode.com/v2/pjm/workitems").mock(
        return_value=httpx.Response(
            200,
            json={"page_size": 20, "page_index": 0, "total": 1, "values": []},
        )
    )
    search_route = respx.post("https://open.pingcode.com/v2/pjm/workitems/search").mock(
        return_value=httpx.Response(
            200,
            json={"page_size": 30, "page_index": 0, "total": 1, "values": []},
        )
    )
    archive_route = respx.post("https://open.pingcode.com/v2/pjm/workitems/wi-5/archive").mock(
        return_value=httpx.Response(200, json={"id": "wi-5", "is_archived": 1})
    )
    delete_route = respx.delete("https://open.pingcode.com/v2/pjm/workitems/wi-5").mock(
        return_value=httpx.Response(200, json={"id": "wi-5", "is_deleted": 1})
    )

    server = create_server(_make_settings())
    tool_map = server._tool_manager._tools

    async with httpx.AsyncClient(base_url="https://open.pingcode.com") as http:
        settings = _make_settings()
        mgr = EnterpriseTokenManager(settings, http)
        client = PingCodeClient(settings, http, mgr)
        ctx = _make_ctx(
            AppContext(settings=settings, http_client=http, token_manager=mgr, client=client)
        )

        # Auth tools
        status = await tool_map["pingcode_get_auth_status"].fn(ctx=ctx)
        assert status["has_token"] is False
        assert status["credentials_configured"] is True

        refreshed = await tool_map["pingcode_refresh_token"].fn(ctx=ctx)
        assert refreshed["refreshed"] is True
        assert refreshed["has_token"] is True
        assert "ent-tok" not in str(refreshed)

        # 1. Create
        created = await tool_map["pingcode_create_workitem"].fn(
            ctx=ctx,
            project_id="proj-1",
            type_id="type-1",
            title="New Bug",
            entry_status=1,
            properties={"severity": "high"},
        )
        assert created == {"id": "wi-new"}
        assert json.loads(create_route.calls[0].request.content) == {
            "project_id": "proj-1",
            "type_id": "type-1",
            "title": "New Bug",
            "entry_status": 1,
            "properties": {"severity": "high"},
        }

        # 2. Get
        got = await tool_map["pingcode_get_workitem"].fn(
            ctx=ctx, workitem_id="SCR-5", include_archived=True
        )
        assert got["id"] == "wi-5"
        assert get_route.calls[0].request.url.params["include_archived"] == "true"

        # 3. Bulk Get
        bulk_got = await tool_map["pingcode_bulk_get_workitems"].fn(
            ctx=ctx, ids=["wi-1"], include_deleted=True
        )
        assert bulk_got[0]["state"] == "success"
        assert json.loads(bulk_get_route.calls[0].request.content) == {
            "ids": ["wi-1"],
            "include_deleted": True,
            "include_archived": False,
        }

        # 4. Update
        updated = await tool_map["pingcode_update_workitem"].fn(
            ctx=ctx, workitem_id="wi-5", title="Updated"
        )
        assert updated["title"] == "Updated"
        assert json.loads(update_route.calls[0].request.content) == {"title": "Updated"}

        # 5. Bulk Set
        bulk_set = await tool_map["pingcode_bulk_set_workitem_property"].fn(
            ctx=ctx, ids=["wi-1"], property_name="state_id", property_value="st-2"
        )
        assert bulk_set[0]["state"] == "success"
        assert json.loads(bulk_set_route.calls[0].request.content) == {
            "ids": ["wi-1"],
            "property_name": "state_id",
            "property_value": "st-2",
        }

        # 6. List
        listed = await tool_map["pingcode_list_workitems"].fn(
            ctx=ctx, project_id="proj-1", page_size=20, page_index=0
        )
        assert listed["page_size"] == 20
        assert list_route.calls[0].request.url.params["project_id"] == "proj-1"
        assert list_route.calls[0].request.url.params["page_size"] == "20"

        # 7. Search
        searched = await tool_map["pingcode_search_workitems"].fn(
            ctx=ctx,
            mode="query",
            query={"title": {"contains": "Bug"}},
            keywords="SCR-5",
            page_size=30,
            page_index=0,
        )
        assert searched["total"] == 1
        assert json.loads(search_route.calls[0].request.content) == {
            "mode": "query",
            "payload": {
                "query": {"title": {"contains": "Bug"}},
                "keywords": "SCR-5",
                "page_size": 30,
                "page_index": 0,
            },
        }

        # 8. Archive
        archived = await tool_map["pingcode_archive_workitem"].fn(ctx=ctx, workitem_id="wi-5")
        assert archived["is_archived"] == 1
        assert archive_route.call_count == 1

        # 9. Delete
        deleted = await tool_map["pingcode_delete_workitem"].fn(ctx=ctx, workitem_id="wi-5")
        assert deleted["is_deleted"] == 1
        assert delete_route.call_count == 1


async def test_validation_boundaries() -> None:
    server = create_server(_make_settings())
    tool_map = server._tool_manager._tools
    dummy_ctx = _make_ctx(
        AppContext(
            settings=_make_settings(),
            http_client=None,  # type: ignore[arg-type]
            token_manager=None,  # type: ignore[arg-type]
            client=None,  # type: ignore[arg-type]
        )
    )

    with pytest.raises(ValueError, match="between 1 and 100"):
        await tool_map["pingcode_bulk_get_workitems"].fn(ctx=dummy_ctx, ids=[])

    with pytest.raises(ValueError, match="between 1 and 100"):
        await tool_map["pingcode_bulk_get_workitems"].fn(
            ctx=dummy_ctx, ids=[f"id-{i}" for i in range(101)]
        )

    with pytest.raises(ValueError, match="between 1 and 100"):
        await tool_map["pingcode_bulk_set_workitem_property"].fn(
            ctx=dummy_ctx, ids=[f"id-{i}" for i in range(101)], property_name="title"
        )

    with pytest.raises(ValueError, match="At least one field"):
        await tool_map["pingcode_update_workitem"].fn(ctx=dummy_ctx, workitem_id="wi-1")

    with pytest.raises(ValueError, match="filter_id is required"):
        await tool_map["pingcode_search_workitems"].fn(ctx=dummy_ctx, mode="filter")

    with pytest.raises(ValueError, match="page_size must be between 1 and 100"):
        await tool_map["pingcode_list_workitems"].fn(ctx=dummy_ctx, page_size=101)

    with pytest.raises(ValueError, match="page_index must be >= 0"):
        await tool_map["pingcode_list_workitems"].fn(ctx=dummy_ctx, page_index=-1)
