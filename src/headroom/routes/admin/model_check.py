"""The model check: try a Claude model on hats with confirmed receipts.

Starting a run answers 202 and works in the background (`_background.launch`),
one hat at a time; the card polls `GET /model-check` for progress. Every
hat is a paid Claude call on the owner's key, so the page asks before it
starts one — this endpoint only refuses a second run while one is going.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from headroom.database import get_db
from headroom.routes import _background
from headroom.routes._api import DomainErrorRoute
from headroom.schemas.admin import (
    ModelCheckRunDetail,
    ModelCheckStart,
    ModelCheckStarted,
    ModelCheckStatus,
)
from headroom.services import errors, model_check

router = APIRouter(route_class=DomainErrorRoute)

#: In-flight runs, held strongly — see `_background.launch`.
_running_checks: set[asyncio.Task] = set()


@router.get("/model-check", response_model=ModelCheckStatus)
async def model_check_status(db: AsyncSession = Depends(get_db)):
    """Recent runs, newest first, with whether one is running and how many
    hats a run can be scored on."""
    return await model_check.status(db)


@router.get("/model-check/{run_id}", response_model=ModelCheckRunDetail)
async def model_check_run(run_id: int, db: AsyncSession = Depends(get_db)):
    """One run, hat by hat: what each receipt says and what the model said."""
    return await model_check.detail(db, run_id)


@router.post("/model-check", response_model=ModelCheckStarted, status_code=202)
async def start_model_check(
    data: ModelCheckStart, request: Request, db: AsyncSession = Depends(get_db),
):
    """Start a run of `model_id` on `sample_size` hats (409 while one runs)."""
    if not model_check.claim():
        raise errors.Conflict("A model check is already running.")
    try:
        run, pairs = await model_check.start(db, data.model_id, data.sample_size)
    except BaseException:
        # Refused before anything launched: nothing else would release it.
        model_check.release()
        raise
    _background.launch(
        model_check.run_check(request.app.state.session_factory, run.id, pairs, run.model_id),
        release=model_check.release,
        running=_running_checks,
    )
    return ModelCheckStarted(run_id=run.id, sample_size=run.sample_size)
