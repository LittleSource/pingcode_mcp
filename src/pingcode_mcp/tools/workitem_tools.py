"""MCP tools for the 9 core PingCode REST API V2 Manage Work Items endpoints."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from pingcode_mcp.schemas import (
    WorkItemTime,
    validate_bulk_ids,
    validate_non_empty_update,
    validate_pagination,
    validate_search_mode,
)


def _get_client(ctx: Context):
    return ctx.request_context.lifespan_context.client


def _drop_none(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if v is not None}


def register_workitem_tools(mcp: MCPServer) -> None:
    """Register all 9 core Manage Work Items MCP tools."""

    @mcp.tool()
    async def pingcode_create_workitem(
        ctx: Context,
        project_id: Annotated[str, Field(description="项目的 id。")],
        type_id: Annotated[str, Field(description="工作项类型的 id。")],
        title: Annotated[str, Field(description="工作项的标题。")],
        description: Annotated[str | None, Field(description="工作项的描述。")] = None,
        start: Annotated[
            WorkItemTime | None,
            Field(description="工作项的开始时间（里程碑类型无效）。"),
        ] = None,
        due: Annotated[WorkItemTime | None, Field(description="工作项的截止时间。")] = None,
        priority_id: Annotated[str | None, Field(description="工作项优先级的 id。")] = None,
        state_id: Annotated[
            str | None,
            Field(description="工作项状态的 id（需满足状态方案与流转规则）。"),
        ] = None,
        assignee_id: Annotated[str | None, Field(description="工作项负责人的 id。")] = None,
        parent_id: Annotated[str | None, Field(description="父工作项的 id。")] = None,
        sprint_id: Annotated[
            str | None,
            Field(description="所属迭代 id（仅 scrum/hybrid 项目有效）。"),
        ] = None,
        release_ids: Annotated[
            list[str] | None,
            Field(description="所属发布的 id 列表。"),
        ] = None,
        board_id: Annotated[
            str | None,
            Field(description="看板 id（仅 kanban/hybrid 项目有效）。"),
        ] = None,
        entry_id: Annotated[
            str | None,
            Field(description="看板栏 id（仅 kanban/hybrid 项目有效）。"),
        ] = None,
        entry_status: Annotated[
            Literal[1, 2] | None,
            Field(description="看板栏分区：1=进行中(doing)，2=已完成(done)。"),
        ] = None,
        swimlane_id: Annotated[
            str | None,
            Field(description="泳道 id（仅 kanban/hybrid 项目有效）。"),
        ] = None,
        participant_ids: Annotated[
            list[str] | None,
            Field(description="工作项关注人的 id 列表。"),
        ] = None,
        properties: Annotated[
            dict[str, Any] | None,
            Field(description="工作项自定义属性的键值对集合。"),
        ] = None,
    ) -> Any:
        """创建一个工作项（POST /v2/pjm/workitems）。"""
        body: dict[str, Any] = {
            "project_id": project_id,
            "type_id": type_id,
            "title": title,
            **_drop_none(
                {
                    "description": description,
                    "start": start.model_dump() if start is not None else None,
                    "due": due.model_dump() if due is not None else None,
                    "priority_id": priority_id,
                    "state_id": state_id,
                    "assignee_id": assignee_id,
                    "parent_id": parent_id,
                    "sprint_id": sprint_id,
                    "release_ids": release_ids,
                    "board_id": board_id,
                    "entry_id": entry_id,
                    "entry_status": entry_status,
                    "swimlane_id": swimlane_id,
                    "participant_ids": participant_ids,
                    "properties": properties,
                }
            ),
        }
        return await _get_client(ctx).create_workitem(body)

    @mcp.tool()
    async def pingcode_get_workitem(
        ctx: Context,
        workitem_id: Annotated[
            str,
            Field(description="工作项的 id、short_id 或 whole_identifier（例如 SCR-5）。"),
        ],
        include_public_image_token: Annotated[
            str | None,
            Field(description="包含图片资源 token 的属性，多个用 ',' 分割（最多 32 个）。"),
        ] = None,
        include_deleted: Annotated[
            bool | None,
            Field(description="是否包含已删除的工作项，默认 false。"),
        ] = None,
        include_archived: Annotated[
            bool | None,
            Field(description="是否包含已归档的工作项，默认 false。"),
        ] = None,
    ) -> Any:
        """获取一个工作项全量信息（GET /v2/pjm/workitems/{workitem_id}）。"""
        params = _drop_none(
            {
                "include_public_image_token": include_public_image_token,
                "include_deleted": include_deleted,
                "include_archived": include_archived,
            }
        )
        return await _get_client(ctx).get_workitem(workitem_id, params=params)

    @mcp.tool()
    async def pingcode_bulk_get_workitems(
        ctx: Context,
        ids: Annotated[
            list[str],
            Field(description="工作项对象 id 列表（1–100 条）。"),
        ],
        include_deleted: Annotated[
            bool,
            Field(description="是否包含已删除的工作项，默认 false。"),
        ] = False,
        include_archived: Annotated[
            bool,
            Field(description="是否包含已归档的工作项，默认 false。"),
        ] = False,
    ) -> Any:
        """按对象 id 批量获取工作项全量信息（POST /v2/pjm/workitems/bulk/get，单次最多 100 条）。"""
        validate_bulk_ids(ids)
        body = {
            "ids": ids,
            "include_deleted": include_deleted,
            "include_archived": include_archived,
        }
        return await _get_client(ctx).bulk_get_workitems(body)

    @mcp.tool()
    async def pingcode_update_workitem(
        ctx: Context,
        workitem_id: Annotated[str, Field(description="工作项的 id。")],
        title: Annotated[str | None, Field(description="工作项的标题。")] = None,
        description: Annotated[str | None, Field(description="工作项的描述。")] = None,
        start: Annotated[
            WorkItemTime | None,
            Field(description="工作项的开始时间（里程碑类型无效）。"),
        ] = None,
        due: Annotated[WorkItemTime | None, Field(description="工作项的截止时间。")] = None,
        priority_id: Annotated[str | None, Field(description="工作项优先级的 id。")] = None,
        state_id: Annotated[
            str | None,
            Field(description="工作项状态的 id（需满足状态方案与流转规则）。"),
        ] = None,
        assignee_id: Annotated[str | None, Field(description="工作项负责人的 id。")] = None,
        parent_id: Annotated[str | None, Field(description="父工作项的 id。")] = None,
        release_ids: Annotated[
            list[str] | None,
            Field(description="所属发布的 id 列表。"),
        ] = None,
        sprint_id: Annotated[
            str | None,
            Field(description="所属迭代 id（仅 scrum/hybrid 项目有效）。"),
        ] = None,
        board_id: Annotated[
            str | None,
            Field(description="看板 id（仅 kanban/hybrid 项目有效）。"),
        ] = None,
        entry_id: Annotated[
            str | None,
            Field(description="看板栏 id（仅 kanban/hybrid 项目有效）。"),
        ] = None,
        entry_status: Annotated[
            Literal[1, 2] | None,
            Field(description="看板栏分区：1=进行中(doing)，2=已完成(done)。"),
        ] = None,
        swimlane_id: Annotated[
            str | None,
            Field(description="泳道 id（仅 kanban/hybrid 项目有效）。"),
        ] = None,
        phase_id: Annotated[
            str | None,
            Field(description="所属计划 id（仅 waterfall/hybrid 项目有效）。"),
        ] = None,
        properties: Annotated[
            dict[str, Any] | None,
            Field(description="工作项自定义属性的键值对集合。"),
        ] = None,
    ) -> Any:
        """部分更新一个工作项（PATCH /v2/pjm/workitems/{workitem_id}）。"""
        body = _drop_none(
            {
                "title": title,
                "description": description,
                "start": start.model_dump() if start is not None else None,
                "due": due.model_dump() if due is not None else None,
                "priority_id": priority_id,
                "state_id": state_id,
                "assignee_id": assignee_id,
                "parent_id": parent_id,
                "release_ids": release_ids,
                "sprint_id": sprint_id,
                "board_id": board_id,
                "entry_id": entry_id,
                "entry_status": entry_status,
                "swimlane_id": swimlane_id,
                "phase_id": phase_id,
                "properties": properties,
            }
        )
        validate_non_empty_update(body)
        return await _get_client(ctx).update_workitem(workitem_id, body)

    @mcp.tool()
    async def pingcode_bulk_set_workitem_property(
        ctx: Context,
        ids: Annotated[
            list[str],
            Field(description="工作项 id 列表（1–100 条）。"),
        ],
        property_name: Annotated[
            str,
            Field(
                description=(
                    "要设置的属性名，支持内置字段（如 title、state_id）"
                    "或自定义属性（如 properties.prop_a）。"
                )
            ),
        ],
        property_value: Annotated[
            Any,
            Field(description="要写入的属性值，取值规则与部分更新工作项中同名参数一致。"),
        ] = None,
        clear_value: Annotated[
            bool,
            Field(description="为 true 时显式发送 property_value: null 清空该属性。"),
        ] = False,
    ) -> Any:
        """批量为多个工作项设置相同的属性值（POST /v2/pjm/workitems/bulk/set，单次最多 100 条）。"""
        validate_bulk_ids(ids)
        body: dict[str, Any] = {
            "ids": ids,
            "property_name": property_name,
        }
        if clear_value:
            body["property_value"] = None
        elif property_value is not None:
            body["property_value"] = property_value
        return await _get_client(ctx).bulk_set_workitem_property(body)

    @mcp.tool()
    async def pingcode_list_workitems(
        ctx: Context,
        identifier: Annotated[int | None, Field(description="工作项的编号。")] = None,
        keywords: Annotated[str | None, Field(description="关键字，匹配编号或标题。")] = None,
        project_id: Annotated[str | None, Field(description="项目的 id。")] = None,
        type_id: Annotated[str | None, Field(description="工作项类型的 id。")] = None,
        parent_id: Annotated[str | None, Field(description="父工作项的 id。")] = None,
        assignee_id: Annotated[str | None, Field(description="负责人的 id。")] = None,
        state_id: Annotated[str | None, Field(description="状态的 id。")] = None,
        priority_id: Annotated[str | None, Field(description="优先级的 id。")] = None,
        bug_type_id: Annotated[str | None, Field(description="缺陷类型的 id。")] = None,
        tag_id: Annotated[str | None, Field(description="标签的 id。")] = None,
        sprint_id: Annotated[str | None, Field(description="迭代的 id。")] = None,
        board_id: Annotated[str | None, Field(description="看板的 id。")] = None,
        entry_id: Annotated[str | None, Field(description="看板栏的 id。")] = None,
        swimlane_id: Annotated[str | None, Field(description="泳道的 id。")] = None,
        phase_id: Annotated[str | None, Field(description="计划的 id。")] = None,
        release_id: Annotated[str | None, Field(description="发布的 id。")] = None,
        created_by: Annotated[str | None, Field(description="创建人的 id。")] = None,
        participant_id: Annotated[str | None, Field(description="关注人的 id。")] = None,
        created_between: Annotated[
            str | None,
            Field(description="创建时间范围，使用 ',' 分割起止 10 位时间戳。"),
        ] = None,
        updated_between: Annotated[
            str | None,
            Field(description="更新时间范围，使用 ',' 分割起止 10 位时间戳。"),
        ] = None,
        include_public_image_token: Annotated[
            str | None,
            Field(description="包含获取图片资源 token 的属性。"),
        ] = None,
        include_deleted: Annotated[
            bool | None,
            Field(description="是否包含已删除的工作项。"),
        ] = None,
        include_archived: Annotated[
            bool | None,
            Field(description="是否包含已归档的工作项。"),
        ] = None,
        page_size: Annotated[
            int | None,
            Field(description="每页条数，取值范围 1–100（默认 30）。"),
        ] = None,
        page_index: Annotated[
            int | None,
            Field(description="页码，从 0 开始。"),
        ] = None,
    ) -> Any:
        """分页获取工作项列表（GET /v2/pjm/workitems）。默认不含已删除/已归档项。"""
        validate_pagination(page_size, page_index)
        params = _drop_none(
            {
                "identifier": identifier,
                "keywords": keywords,
                "project_id": project_id,
                "type_id": type_id,
                "parent_id": parent_id,
                "assignee_id": assignee_id,
                "state_id": state_id,
                "priority_id": priority_id,
                "bug_type_id": bug_type_id,
                "tag_id": tag_id,
                "sprint_id": sprint_id,
                "board_id": board_id,
                "entry_id": entry_id,
                "swimlane_id": swimlane_id,
                "phase_id": phase_id,
                "release_id": release_id,
                "created_by": created_by,
                "participant_id": participant_id,
                "created_between": created_between,
                "updated_between": updated_between,
                "include_public_image_token": include_public_image_token,
                "include_deleted": include_deleted,
                "include_archived": include_archived,
                "page_size": page_size,
                "page_index": page_index,
            }
        )
        return await _get_client(ctx).list_workitems(params=params)

    @mcp.tool()
    async def pingcode_search_workitems(
        ctx: Context,
        mode: Annotated[
            Literal["query", "filter"],
            Field(description="搜索模式：query=结构化条件查询，filter=已保存筛选器查询。"),
        ],
        query: Annotated[
            dict[str, Any] | None,
            Field(description="类 MongoDB 查询条件（mode='query' 时生效）。"),
        ] = None,
        filter_id: Annotated[
            str | None,
            Field(description="筛选器 id（mode='filter' 时必填）。"),
        ] = None,
        keywords: Annotated[
            str | None,
            Field(description="关键字，支持完整编号与标题。"),
        ] = None,
        include_public_image_token: Annotated[
            str | None,
            Field(description="包含获取图片资源 token 的属性，多个用 ',' 分割。"),
        ] = None,
        include_deleted: Annotated[
            bool | None,
            Field(description="是否查询已删除的工作项。"),
        ] = None,
        include_archived: Annotated[
            bool | None,
            Field(description="是否查询已归档的工作项。"),
        ] = None,
        page_size: Annotated[
            int | None,
            Field(description="每页条数，取值范围 1–100。"),
        ] = None,
        page_index: Annotated[
            int | None,
            Field(description="页码，从 0 开始。"),
        ] = None,
    ) -> Any:
        """按结构化条件或筛选器搜索工作项列表（POST /v2/pjm/workitems/search）。"""
        validate_search_mode(mode, filter_id)
        validate_pagination(page_size, page_index)
        payload = _drop_none(
            {
                "filter_id": filter_id,
                "query": query,
                "keywords": keywords,
                "include_public_image_token": include_public_image_token,
                "include_deleted": include_deleted,
                "include_archived": include_archived,
                "page_size": page_size,
                "page_index": page_index,
            }
        )
        return await _get_client(ctx).search_workitems({"mode": mode, "payload": payload})

    @mcp.tool()
    async def pingcode_archive_workitem(
        ctx: Context,
        workitem_id: Annotated[str, Field(description="工作项的 id。")],
    ) -> Any:
        """归档一个工作项（POST /v2/pjm/workitems/{workitem_id}/archive）。"""
        return await _get_client(ctx).archive_workitem(workitem_id)

    @mcp.tool()
    async def pingcode_delete_workitem(
        ctx: Context,
        workitem_id: Annotated[str, Field(description="工作项的 id。")],
    ) -> Any:
        """删除一个工作项（DELETE /v2/pjm/workitems/{workitem_id}）。"""
        return await _get_client(ctx).delete_workitem(workitem_id)
