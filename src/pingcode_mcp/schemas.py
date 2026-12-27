"""Pydantic schemas and validation helpers for PingCode V2 work items."""

from typing import Literal

from pydantic import BaseModel, Field

MIN_BULK_IDS = 1
MAX_BULK_IDS = 100
MIN_PAGE_SIZE = 1
MAX_PAGE_SIZE = 100


class WorkItemTime(BaseModel):
    """PingCode work item time object (10-digit Unix timestamp in seconds)."""

    date: int = Field(description="10 位 Unix 秒级时间戳，例如 1583290309。")
    with_time: Literal[0, 1] = Field(
        default=0,
        description="是否包含具体时分秒：0 表示仅日期，1 表示包含时间。",
    )


def validate_bulk_ids(ids: list[str]) -> list[str]:
    """Validate that a bulk work item ID list contains 1 to 100 items."""
    if len(ids) < MIN_BULK_IDS or len(ids) > MAX_BULK_IDS:
        raise ValueError(
            f"ids must contain between {MIN_BULK_IDS} and {MAX_BULK_IDS} items (got {len(ids)})."
        )
    return ids


def validate_pagination(page_size: int | None, page_index: int | None) -> None:
    """Validate pagination parameters against PingCode V2 constraints."""
    if page_size is not None and not (MIN_PAGE_SIZE <= page_size <= MAX_PAGE_SIZE):
        raise ValueError(
            f"page_size must be between {MIN_PAGE_SIZE} and {MAX_PAGE_SIZE} (got {page_size})."
        )
    if page_index is not None and page_index < 0:
        raise ValueError(f"page_index must be >= 0 (got {page_index}).")


def validate_search_mode(mode: Literal["query", "filter"], filter_id: str | None) -> None:
    """Validate search mode requirements."""
    if mode == "filter" and (not filter_id or not filter_id.strip()):
        raise ValueError("filter_id is required when mode is 'filter'.")


def validate_non_empty_update(payload: dict[str, object]) -> None:
    """Ensure at least one updatable field is supplied for PATCH workitem."""
    if not payload:
        raise ValueError("At least one field must be provided to update a work item.")
