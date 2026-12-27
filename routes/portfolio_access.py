"""Retired legacy portfolio-access endpoints.

Portfolio access is unified with ``/api/admin-auth``. Keep these routes registered
so old clients receive an explicit retirement response instead of the legacy verifier.
"""
from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter()


def _gone():
    return JSONResponse({"detail": "portfolio_access_retired"}, status_code=410)


@router.post("/login")
async def login():
    return _gone()


@router.get("/status")
async def status():
    return _gone()


@router.post("/logout")
async def logout():
    return _gone()
