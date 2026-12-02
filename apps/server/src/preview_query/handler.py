"""HTTP handler that shows the OCLC query a search would send for one row. It doesn't contact OCLC."""

import json
import logging
import os
import uuid
from typing import Any, Dict, Optional

import azure.functions as func
from pydantic import BaseModel, Field

from src.shared.auth_token_validation import has_allowed_role, validate_token
from src.shared.oclc_service import OCLCService


class PreviewQueryRequestDTO(BaseModel):
    """Data Transfer Object for a query preview request"""
    appendSearchQuery: Optional[str] = Field("", description="Custom query, as sent to search_books")
    row: Dict[str, Any] = Field(..., description="One row's search values, as sent to search_books")


class _NoOCLCTokens:
    def get_shared_token(self):
        raise RuntimeError("Query previews must not contact OCLC")


def _json(body: Dict[str, Any], status_code: int) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(body), status_code=status_code, headers={"Content-Type": "application/json"})


async def main(req: func.HttpRequest) -> func.HttpResponse:
    correlation_id = str(uuid.uuid4())

    decoded_token = await validate_token(req)
    if not decoded_token:
        return _json({"success": False, "error": "Unauthorized", "message": "Invalid token"}, 401)
    if not has_allowed_role(decoded_token):
        return _json({"success": False, "error": "Forbidden", "message": "Your account does not have an allowed role"}, 403)

    try:
        request = PreviewQueryRequestDTO.model_validate(req.get_json())
    except Exception as e:
        logging.warning(f"[{correlation_id}] Invalid preview request: {e}")
        return _json({"success": False, "error": "Invalid request"}, 400)

    # OCLCService needs credentials to start, but a preview never uses them
    if not os.environ.get("OCLC_WSKEY") or not os.environ.get("OCLC_SECRET"):
        return _json({"success": False, "error": "OCLC credentials not configured"}, 503)

    preview = OCLCService(_NoOCLCTokens()).preview_query(request.row, request.appendSearchQuery or "")
    return _json({"success": True, **preview}, 200)
