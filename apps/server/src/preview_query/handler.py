"""Show the OCLC query a search would send for one row. It doesn't contact OCLC."""

import logging
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel, Field

from src.shared.demo_oclc import DemoTokenManager
from src.shared.oclc_service import OCLCService

Result = Tuple[int, Dict[str, Any]]


class PreviewQueryRequestDTO(BaseModel):
    """Data Transfer Object for a query preview request"""
    appendSearchQuery: Optional[str] = Field("", description="Custom query, as sent to search_books")
    row: Dict[str, Any] = Field(..., description="One row's search values, as sent to search_books")


def preview_query(body: Any) -> Result:
    try:
        request = PreviewQueryRequestDTO.model_validate(body)
    except Exception as e:
        logging.warning(f"Invalid preview request: {e}")
        return 400, {"success": False, "error": "Invalid request"}

    # Building a query never uses a token, so no OCLC credentials are needed
    preview = OCLCService(DemoTokenManager()).preview_query(request.row, request.appendSearchQuery or "")
    return 200, {"success": True, **preview}
