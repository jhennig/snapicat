"""Choose real or demo OCLC access."""

import os

from src.shared.oclc_service import OCLCService


def demo_mode() -> bool:
    return os.environ.get("DEMO_MODE", "").strip().lower() == "true"


def get_oclc_service() -> OCLCService:
    """Return a service for one request. Raises ValueError if OCLC credentials are missing."""
    if demo_mode():
        from src.shared.demo_oclc import DemoOCLCService

        return DemoOCLCService()

    from src.shared.oclc_token_manager import get_token_manager

    return OCLCService(get_token_manager())
