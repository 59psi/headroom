"""Try a Claude model on hats whose receipts the owner confirmed, and score it.

The Claude model card could only say what Anthropic says about a model, and
"neither new model has been timed on hat photos" was the honest note under
two of the four current ones. This answers the question with the owner's
own shelf: every link they confirmed (the 2026-10-17 photo relink confirmed
234) is a photo whose true model and colorway are on a receipt. A run sends
a sample of those photos to the chosen model — the same request a real
analysis sends — and reports how often its answer agrees with the receipt,
how long each took, and what it cost.

Read-only on the collection. It calls `claude_analysis.analyze_hat_image`
and never `_apply_analysis`: no hat, color, price or activity row of a hat
changes. Its only writes are its own `model_check_runs` rows, which the
backup change-gate ignores.

Scored the way the app would USE the answer:

* The model name is cleaned exactly as the pipeline stores it — a leaked
  colorway split off (`naming.split_model_colorway`), a contradicting
  construction stripped (`hat_analysis_pipeline.strip_contradicting_construction`)
  — then judged by the matcher's own model rule (`purchase_service.model_agrees`):
  "right" means what would pass the matcher's gate for that receipt.
* The colorway is Claude's raw answer (or the half leaked into the model
  name), by the one "same name" rule (`naming.name_key`). A colorway it did
  not name is counted apart from a wrong one: the pipeline keeps no
  colorway rather than a wrong one, so "named nothing" costs less.

The sample is fixed: hats ordered by a hash of their id, so every model is
tried on the same hats and a run of 10 is the first half of a run of 20 —
runs of different models compare like for like.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from headroom.config import settings as config_settings
from headroom.models import Hat, ModelCheckRun, Purchase
from headroom.schemas.admin import ModelCheckState
from headroom.services import (
    activity_service,
    claude_analysis,
    errors,
    hat_analysis_pipeline,
    model_catalog,
    naming,
    purchase_service,
    settings_service,
)
from headroom.utils import paths

logger = logging.getLogger(__name__)

#: The sizes a run may ask for. Small on purpose: every hat is a paid call,
#: and twenty already separates a model that is right 18 times from one
#: right 12 times.
SAMPLE_SIZES: tuple[int, ...] = (5, 10, 20)

#: Runs kept; older ones are dropped when a new one starts.
KEEP_RUNS = 20

# ---- one run at a time ------------------------------------------------------ #

_claimed = False


def claim() -> bool:
    """Reserve the one run slot; False when a run is already claimed.

    Check-and-set with no await between, taken in the REQUEST (see
    `catalog_service.claim_harvest` for why not in the task)."""
    global _claimed
    if _claimed:
        return False
    _claimed = True
    return True


def release() -> None:
    """Free the slot — from `_background.launch`'s `finally`, however a run ends."""
    global _claimed
    _claimed = False


def in_flight() -> bool:
    return _claimed


def state_of(run: ModelCheckRun) -> ModelCheckState:
    """A stored 'running' that no live claim owns is a run the process died
    in — derived, not written at boot, the same way `analysis_job_service`
    derives progress rather than storing it."""
    if run.status == ModelCheckState.running and not in_flight():
        return ModelCheckState.interrupted
    return ModelCheckState(run.status)


# ---- the sample ------------------------------------------------------------- #


def _sample_key(hat_id: int) -> str:
    return hashlib.sha256(f"model-check:{hat_id}".encode()).hexdigest()


async def eligible(db: AsyncSession) -> list[tuple[Hat, Purchase]]:
    """Every active hat with an owner-confirmed receipt that states a model
    and a colorway, and a photo on disk — one receipt per hat — in sample
    order."""
    purchases = (await db.execute(
        select(Purchase)
        .where(
            Purchase.link_confirmed_at.is_not(None),
            Purchase.hat_id.is_not(None),
            Purchase.model_name.is_not(None),
            Purchase.colorway.is_not(None),
        )
        .order_by(Purchase.id)
    )).scalars().all()
    first: dict[int, Purchase] = {}
    for p in purchases:
        if not naming.is_accessory(p.item_title):
            first.setdefault(p.hat_id, p)
    if not first:
        return []
    hats = (await db.execute(
        select(Hat).where(Hat.id.in_(first), Hat.disposed_at.is_(None))
    )).scalars().all()
    pairs = [
        (hat, first[hat.id]) for hat in hats
        if hat.photo_path and paths.safe_file(config_settings.upload_dir, hat.photo_path)
    ]
    pairs.sort(key=lambda pair: _sample_key(pair[0].id))
    return pairs


# ---- starting --------------------------------------------------------------- #


async def start(db: AsyncSession, model_id: str, sample_size: int) -> tuple[ModelCheckRun, list[tuple[int, int]]]:
    """Validate, record the run, and return it with the (hat, purchase) ids
    to try. The caller holds the claim and launches `run_check`."""
    if sample_size not in SAMPLE_SIZES:
        raise errors.Invalid(f"Sample size must be one of {', '.join(map(str, SAMPLE_SIZES))}.")
    entry = model_catalog.lookup(model_id)
    if entry is not None and entry.status == "retired":
        raise errors.Invalid(f"{entry.name} is retired; Anthropic no longer serves it.")
    api_key, _source = await settings_service.get_anthropic_key(db)
    if not api_key:
        raise errors.Invalid("No Claude API key configured.")
    pairs = (await eligible(db))[:sample_size]
    if not pairs:
        raise errors.Invalid(
            "No hat has a confirmed purchase to check against. Link or keep a"
            " purchase on a hat first (Settings → Data → Purchase history)."
        )

    # Older runs go first, so the table never holds more than KEEP_RUNS.
    keep = select(ModelCheckRun.id).order_by(ModelCheckRun.id.desc()).limit(KEEP_RUNS - 1)
    await db.execute(delete(ModelCheckRun).where(ModelCheckRun.id.not_in(keep)))
    run = ModelCheckRun(model_id=model_id, sample_size=len(pairs), status=ModelCheckState.running)
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run, [(hat.id, purchase.id) for hat, purchase in pairs]


# ---- running ---------------------------------------------------------------- #


async def run_check(session_factory, run_id: int, pairs: list[tuple[int, int]], model_id: str) -> None:
    """Try `model_id` on each pair in turn, saving after every hat.

    Its own session: the request's is closed by the time this runs. One
    hat failing is a row with an error, not the end of the run; a refused
    key IS the end (every later call would be refused too).
    """
    async with session_factory() as db:
        run = await db.get(ModelCheckRun, run_id)
        results: list[dict] = []
        try:
            api_key, _source = await settings_service.get_anthropic_key(db)
            series = await hat_analysis_pipeline.known_series(db)
            prices = _prices(model_id)
            for hat_id, purchase_id in pairs:
                hat = await db.get(Hat, hat_id)
                purchase = await db.get(Purchase, purchase_id)
                if hat is None or purchase is None:
                    continue  # deleted mid-run
                try:
                    results.append(await _check_one(hat, purchase, api_key, model_id, series, prices))
                except claude_analysis.ClaudeAuthError as exc:
                    raise _RunStopped(str(exc)) from exc
                run.results = json.dumps(results)
                await db.commit()
            run.status = ModelCheckState.done
        except _RunStopped as exc:
            run.status, run.error = ModelCheckState.failed, str(exc)
        except Exception as exc:
            # A run must end recorded, whatever broke it — or the card shows
            # it running until the next restart.
            logger.exception("Model check %s crashed", run_id)
            run.status, run.error = ModelCheckState.failed, f"Stopped: {exc}"
        finally:
            run.results = json.dumps(results)
            run.finished_at = datetime.now(timezone.utc)
            summary = summarize(results)
            await activity_service.log_activity(
                db,
                kind="analysis.model_check",
                entity_type="system",
                entity_id=None,
                summary=_activity_line(model_id, run.status, summary),
                details={"run_id": run_id, "model_id": model_id, **summary},
            )
            await db.commit()


class _RunStopped(Exception):
    """A failure that ends the run with its own message (a refused key)."""


def _prices(model_id: str) -> model_catalog.Prices | None:
    entry = model_catalog.lookup(model_id)
    return entry.prices if entry is not None else None


async def _check_one(
    hat: Hat, purchase: Purchase, api_key: str, model_id: str,
    series: list[str], prices: model_catalog.Prices | None,
) -> dict:
    row = {
        "hat_id": hat.id, "purchase_id": purchase.id, "thumb_path": hat.thumb_path,
        "receipt_title": purchase.item_title, "receipt_model": purchase.model_name,
        "receipt_colorway": purchase.colorway,
    }
    photo = paths.safe_file(config_settings.upload_dir, hat.photo_path) if hat.photo_path else None
    if photo is None:
        return {**row, "error": "The photo is missing."}
    started = time.monotonic()
    try:
        # The request a real analysis sends: the owner's style and
        # construction as ground truth, the collection's series names.
        analysis = await claude_analysis.analyze_hat_image(
            photo, api_key, model=model_id, selected_style=hat.style,
            selected_construction=hat.construction, known_series=series,
        )
    except claude_analysis.ClaudeAuthError:
        raise
    except claude_analysis.ClaudeAnalysisError as exc:
        return {**row, "seconds": round(time.monotonic() - started, 2), "error": str(exc)}
    seconds = round(time.monotonic() - started, 2)
    return {**row, **score(analysis, hat.construction, purchase), "seconds": seconds,
            **_usage(analysis.usage, prices)}


def score(analysis: claude_analysis.HatAnalysis, construction: str | None, purchase: Purchase) -> dict:
    """What the model said, cleaned as the pipeline stores it, against the receipt."""
    model_name, leaked = naming.split_model_colorway(analysis.model_name)
    model_name = hat_analysis_pipeline.strip_contradicting_construction(model_name, construction)
    colorway = analysis.colorway or leaked
    named = naming.name_key(colorway)
    return {
        "answer_model": model_name,
        "answer_colorway": colorway,
        "model_right": purchase_service.model_agrees(model_name, purchase.model_name),
        "colorway_right": (named == naming.name_key(purchase.colorway)) if named else None,
    }


def _usage(usage: claude_analysis.TokenUsage | None, prices: model_catalog.Prices | None) -> dict:
    if usage is None:
        return {}
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_read_tokens": usage.cache_read_tokens,
        "cache_write_tokens": usage.cache_write_tokens,
        "cost": round(prices.cost(usage), 6) if prices is not None else None,
    }


# ---- reading ---------------------------------------------------------------- #


def summarize(results: list[dict]) -> dict:
    """The run's totals, from its per-hat rows — derived, never stored."""
    answered = [r for r in results if not r.get("error")]
    seconds = [r["seconds"] for r in answered if r.get("seconds") is not None]
    costs = [r["cost"] for r in answered if r.get("cost") is not None]
    priced = bool(answered) and len(costs) == len(answered)
    return {
        "done": len(results),
        "errors": len(results) - len(answered),
        "model_right": sum(1 for r in answered if r.get("model_right")),
        "colorway_right": sum(1 for r in answered if r.get("colorway_right")),
        "colorway_named": sum(1 for r in answered if r.get("colorway_right") is not None),
        "avg_seconds": round(sum(seconds) / len(seconds), 2) if seconds else None,
        "cost_total": round(sum(costs), 6) if priced else None,
        "cost_per_hat": round(sum(costs) / len(costs), 6) if priced else None,
    }


def _activity_line(model_id: str, status: str, s: dict) -> str:
    name = _model_name(model_id)
    if status != ModelCheckState.done:
        return f"Model check of {name} stopped after {s['done']} hat(s)"
    scored = s["done"] - s["errors"]
    return (
        f"Model check of {name}: model right on {s['model_right']} of {scored},"
        f" colorway on {s['colorway_right']} of {scored}"
    )


def _model_name(model_id: str) -> str:
    entry = model_catalog.lookup(model_id)
    return entry.name if entry is not None else model_id


def _read(run: ModelCheckRun) -> dict:
    results = json.loads(run.results or "[]")
    return {
        "id": run.id, "model_id": run.model_id, "model_name": _model_name(run.model_id),
        "status": state_of(run), "started_at": run.started_at, "finished_at": run.finished_at,
        "sample_size": run.sample_size, "error": run.error, **summarize(results),
    }


async def status(db: AsyncSession) -> dict:
    runs = (await db.execute(
        select(ModelCheckRun).order_by(ModelCheckRun.id.desc())
    )).scalars().all()
    return {
        "running": in_flight(),
        "eligible": len(await eligible(db)),
        "sample_sizes": list(SAMPLE_SIZES),
        "prices_as_of": model_catalog.PRICES_AS_OF,
        "runs": [_read(run) for run in runs],
    }


async def detail(db: AsyncSession, run_id: int) -> dict:
    run = await db.get(ModelCheckRun, run_id)
    if run is None:
        raise errors.NotFound("Model check not found")
    return {**_read(run), "hats": json.loads(run.results or "[]")}
