"""Azure Function HTTP handler for generating MARC/MARCXML from OCLC numbers."""

import azure.functions as func
import base64
import json
import logging
from typing import List, Literal
from pydantic import BaseModel, Field
import uuid

from src.shared.oclc_service import OCLCService
from src.shared.oclc_token_manager import get_token_manager
from src.shared.auth_token_validation import has_allowed_role, validate_token

class GenerateXmlRequestDTO(BaseModel):
    """Data Transfer Object for XML generation request"""
    books: List[str] = Field(..., description="List of OCLC numbers")
    format: Literal["marcxml", "marc"] = Field("marcxml", description="Format type: 'marcxml' for MARCXML format (application/marcxml+xml), 'marc' for raw MARC format (application/marc)")

async def main(req: func.HttpRequest) -> func.HttpResponse:
    """Generate XML for OCLC records"""
    correlation_id = str(uuid.uuid4())
    logging.info(f'[{correlation_id}] Processing XML generation request')

    try:
        # Validate Microsoft token
        decoded_token = await validate_token(req)
        if not decoded_token:
            logging.error(f"[{correlation_id}] Token validation failed")
            return func.HttpResponse(
                json.dumps({
                    "success": False,
                    "error": "Unauthorized",
                    "message": "Invalid token"
                }),
                status_code=401,
                headers={"Content-Type": "application/json"}
            )

        if not has_allowed_role(decoded_token):
            logging.warning(f"[{correlation_id}] User does not have an allowed role")
            return func.HttpResponse(
                json.dumps({
                    "success": False,
                    "error": "Forbidden",
                    "message": "Your account does not have an allowed role"
                }),
                status_code=403,
                headers={"Content-Type": "application/json"}
            )

        # Parse request body
        try:
            req_body = req.get_json()
        except (ValueError, TypeError):
            return func.HttpResponse(
                json.dumps({
                    "success": False,
                    "error": "Request body is required and must be valid JSON"
                }),
                status_code=400,
                headers={"Content-Type": "application/json"}
            )
        if not req_body:
            return func.HttpResponse(
                json.dumps({
                    "success": False,
                    "error": "Request body is required"
                }),
                status_code=400,
                headers={"Content-Type": "application/json"}
            )

        # Validate request body
        try:
            xml_request = GenerateXmlRequestDTO.model_validate(req_body)
        except Exception as e:
            logging.error(f"[{correlation_id}] Validation error: {str(e)}")
            return func.HttpResponse(
                json.dumps({
                    "success": False,
                    "error": "Validation error",
                    "message": str(e)
                }),
                status_code=400,
                headers={"Content-Type": "application/json"}
            )

        # Initialize OCLC service
        try:
            token_manager = get_token_manager()
            oclc_service = OCLCService(token_manager)
        except ValueError as ve:
            logging.error(f"[{correlation_id}] OCLC config error: {str(ve)}")
            return func.HttpResponse(
                json.dumps({
                    "success": False,
                    "error": "Service unavailable",
                    "message": "OCLC credentials not configured"
                }),
                status_code=503,
                headers={"Content-Type": "application/json"}
            )

        # Generate XML with specified format
        content, missing = await oclc_service.generate_xml(xml_request.books, xml_request.format)

        if len(missing) == len(xml_request.books):
            return func.HttpResponse(
                json.dumps({
                    "success": False,
                    "error": "None of the requested records could be downloaded",
                    "missing": missing
                }),
                status_code=404,
                headers={"Content-Type": "application/json"}
            )

        # Base64 keeps binary MARC unchanged and lets us report missing records with the file
        return func.HttpResponse(
            json.dumps({
                "success": True,
                "content_base64": base64.b64encode(content).decode("ascii"),
                "missing": missing
            }),
            status_code=200,
            headers={"Content-Type": "application/json"}
        )

    except ValueError as e:
        logging.error(f"[{correlation_id}] Validation error: {str(e)}")
        return func.HttpResponse(
            json.dumps({
                "success": False,
                "error": "Validation error",
                "message": f"Reference: {correlation_id}"
            }),
            status_code=400,
            headers={"Content-Type": "application/json"}
        )
    except Exception as e:
        logging.exception(f"[{correlation_id}] Error generating XML: %s", e)
        return func.HttpResponse(
            json.dumps({
                "success": False,
                "error": "Error generating XML",
                "message": f"Reference: {correlation_id}"
            }),
            status_code=500,
            headers={"Content-Type": "application/json"}
        )
