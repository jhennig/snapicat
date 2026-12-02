"""Batch search: find an OCLC record for each row."""

import asyncio
import logging
import uuid
from typing import Any, Dict, List, Tuple

from src.search_books.dto_class import SearchRequestDTO
from src.shared.constants import BATCH_SIZE
from src.shared.oclc_service import OCLCService
from src.shared.services import get_oclc_service

Result = Tuple[int, Dict[str, Any]]


async def process_batch(
    oclc_service: OCLCService,
    books: List[Dict[str, Any]],
    append_query: str,
    sorting_order: str,
    is_refining: bool,
    correlation_id: str
) -> tuple[List[Dict[str, Any]], int]:
    """Process a batch of books and return results with API usage"""
    try:
        return await oclc_service.batch_search(
            books,
            append_query=append_query.strip() if append_query else '',
            sorting_order=sorting_order,
            isRefining=is_refining
        )
    except Exception:
        logging.exception(f"[{correlation_id}] Error processing batch")
        return [], 0


async def search_books(body: Any) -> Result:
    """Search OCLC for each row and return (status code, JSON body)"""
    correlation_id = str(uuid.uuid4())
    logging.info(f'[{correlation_id}] Processing search request')
    try:
        try:
            search_request = SearchRequestDTO.model_validate(body)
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

        all_results = []
        total_processed = 0
        api_usage = 0
        books_data = search_request.books

        for i in range(0, len(books_data), BATCH_SIZE):
            batch = books_data[i:i + BATCH_SIZE]
            batch_results, batch_api_usage = await process_batch(
                oclc_service,
                batch,
                search_request.appendSearchQuery,
                search_request.sortingOrder,
                search_request.isRefining,
                correlation_id
            )
            all_results.extend(batch_results)
            total_processed += len(batch)
            api_usage = batch_api_usage  # Keep track of the latest API usage

            # Add a small delay between batches to prevent rate limiting
            if i + BATCH_SIZE < len(books_data):
                await asyncio.sleep(1)

        if not all_results:
            return 404, {"success": False, "error": "No results found for the provided search criteria"}

        if api_usage == 0:
            logging.warning(f"[{correlation_id}] Rate limit exceeded, no results returned")
            return 429, {
                "success": False,
                "error": "Rate limit exceeded",
                "message": "No results returned due to rate limiting"
            }

        return 200, {
            "success": True,
            "books": all_results,
            "total_processed": total_processed,
            "api_usage_remaining": api_usage
        }

    except Exception:
        logging.exception(f"[{correlation_id}] Error processing search request")
        return 500, {
            "success": False,
            "error": "Error processing search request",
            "message": f"Reference: {correlation_id}"
        }
