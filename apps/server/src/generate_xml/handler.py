"""Export: combine full OCLC records into one MARC or MARCXML file."""

import base64
import logging
import uuid
from typing import Any, Dict, List, Literal, Tuple

from pydantic import BaseModel, Field

from src.shared.services import get_oclc_service

Result = Tuple[int, Dict[str, Any]]


class GenerateXmlRequestDTO(BaseModel):
    """Data Transfer Object for XML generation request"""
    books: List[str] = Field(..., description="List of OCLC numbers")
    format: Literal["marcxml", "marc"] = Field("marcxml", description="Format type: 'marcxml' for MARCXML format (application/marcxml+xml), 'marc' for raw MARC format (application/marc)")


async def generate_xml(body: Any) -> Result:
    """Return (status code, JSON body) with the file in base64 and any missing OCLC numbers"""
    correlation_id = str(uuid.uuid4())
    logging.info(f'[{correlation_id}] Processing XML generation request')
    try:
        try:
            xml_request = GenerateXmlRequestDTO.model_validate(body)
        except Exception as e:
            logging.warning(f"[{correlation_id}] Validation error: {e}")
            return 400, {"success": False, "error": "Validation error", "message": str(e)}

        try:
            oclc_service = get_oclc_service()
        except ValueError as e:
            logging.error(f"[{correlation_id}] OCLC config error: {e}")
            return 503, {
                "success": False,
                "error": "Service unavailable",
                "message": "OCLC credentials not configured"
            }

        content, missing = await oclc_service.generate_xml(xml_request.books, xml_request.format)

        if len(missing) == len(xml_request.books):
            return 404, {
                "success": False,
                "error": "None of the requested records could be downloaded",
                "missing": missing
            }

        # Base64 keeps binary MARC unchanged and lets us report missing records with the file
        return 200, {
            "success": True,
            "content_base64": base64.b64encode(content).decode("ascii"),
            "missing": missing
        }

    except Exception:
        logging.exception(f"[{correlation_id}] Error generating XML")
        return 500, {
            "success": False,
            "error": "Error generating XML",
            "message": f"Reference: {correlation_id}"
        }
