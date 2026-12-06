"""The model check: a Claude model tried on hats with confirmed receipts.

Claude is a canned reply here (the `claude_analysis.analyze_hat_image` seam);
what is under test is everything around it — which hats are eligible, that
the sample is the same for every model, that answers are judged the way the
pipeline would store them and the matcher would accept them, the cost, the
one-run slot, and that a run changes nothing on any hat.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from headroom.config import settings
from headroom.models import ActivityLog, Hat, ModelCheckRun, Purchase
from headroom.routes.admin import model_check as model_check_routes
from headroom.services import claude_analysis, collection_fingerprint, model_catalog, model_check
from headroom.services.claude_analysis import (
    ClaudeAnalysisError,
    ClaudeAuthError,
    HatAnalysis,
    TokenUsage,
)

pytestmark = pytest.mark.anyio

USAGE = TokenUsage(input_tokens=1000, output_tokens=500, cache_read_tokens=3000, cache_write_tokens=0)


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    async def fake_key(_db):
        return "sk-ant-test", "database"
    monkeypatch.setattr("headroom.services.settings_service.get_anthropic_key", fake_key)


@pytest.fixture(autouse=True)
def _slot_free():
    model_check.release()
    yield
    model_check.release()


def _answer(model_name, colorway=None, usage=USAGE):
    return HatAnalysis(
        brand="Melin", model_name=model_name, model_confidence="high", style_descriptor="",
        design_notes="", estimated_new_price_usd=None, colorway=colorway, usage=usage,
    )


def _reply(answers: dict, calls: list | None = None):
    """A fake analyzer answering per photo file name; an Exception is raised."""
    async def fake(path, _key, model=None, **_kw):
        if calls is not None:
            calls.append((path.name, model))
        answer = answers[path.name]
        if isinstance(answer, Exception):
            raise answer
        return answer
    return fake


async def _confirmed_hat(db, model, colorway, *, receipt_model=None, receipt_colorway=None,
                         title=None, construction=None, confirmed=True, photo=True, disposed=False):
    """A hat with a photo on disk and a receipt linked to it."""
    name = f"{uuid.uuid4().hex}.png"
    if photo:
        (settings.upload_dir / "hats" / name).write_bytes(b"\x89PNG fake")
    hat = Hat(condition="new", size="classic", style="trenches", model_name=model, colorway=colorway,
              construction=construction, photo_path=f"hats/{name}",
              disposed_at=datetime.now(timezone.utc) if disposed else None)
    db.add(hat)
    await db.flush()
    receipt_model = receipt_model or model
    receipt_colorway = receipt_colorway or colorway
    db.add(Purchase(
        item_title=title or f"{receipt_model} - {receipt_colorway}", model_name=receipt_model,
        colorway=receipt_colorway, hat_id=hat.id, price=89.0,
        link_confirmed_at=datetime.now(timezone.utc) if confirmed else None,
    ))
    await db.commit()
    return hat.id, name


async def _run(client, model_id="claude-sonnet-5-5", size=5):
    resp = await client.post("/api/admin/model-check", json={"model_id": model_id, "sample_size": size})
    assert resp.status_code == 202, resp.text
    await asyncio.gather(*list(model_check_routes._running_checks))
    run_id = resp.json()["run_id"]
    detail = await client.get(f"/api/admin/model-check/{run_id}")
    assert detail.status_code == 200, detail.text
    return detail.json()


async def test_a_run_scores_every_hat_against_its_receipt(client, db_session, monkeypatch):
    _a, right = await _confirmed_hat(db_session, "Trenches Icon Hydro", "Chain Camo")
    _b, half = await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    _c, wrong = await _confirmed_hat(db_session, "A-Game Hydro", "Black")
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply({
        right: _answer("Trenches Icon Hydro", "chain camo"),   # same name, other case
        half: _answer("Odysea Hydro", "Black"),                 # right line, wrong colorway
        wrong: _answer("Coronado Hydro", None),                 # wrong line, named nothing
    }))
    run = await _run(client)
    assert run["status"] == "done"
    assert (run["done"], run["errors"]) == (3, 0)
    assert (run["model_right"], run["colorway_right"], run["colorway_named"]) == (2, 1, 2)
    by_photo = {h["hat_id"]: h for h in run["hats"]}
    assert by_photo[_c]["colorway_right"] is None, "named nothing is not the same as wrong"
    assert by_photo[_b]["colorway_right"] is False
    # Sonnet 5.5: 1000 x $2 + 500 x $10 + 3000 cache reads x $0.10, per million.
    assert by_photo[_a]["cost"] == pytest.approx(0.0073)
    assert run["cost_total"] == pytest.approx(3 * 0.0073)
    assert run["cost_per_hat"] == pytest.approx(0.0073)
    assert run["avg_seconds"] is not None


async def test_the_answer_is_cleaned_as_the_pipeline_would_store_it(client, db_session, monkeypatch):
    """A colorway leaked into the model name is split off and counted as the
    colorway; a contradicting construction is stripped. The receipt names
    the sub-line the photo can't show, which the matcher's rule accepts."""
    _hat, photo = await _confirmed_hat(
        db_session, "Trenches Icon Thermal", "Pine Green", construction="Thermal")
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply({
        photo: _answer("Trenches Hydro - Pine Green"),
    }))
    [hat] = (await _run(client))["hats"]
    assert (hat["answer_model"], hat["answer_colorway"]) == ("Trenches", "Pine Green")
    assert hat["model_right"] is True
    assert hat["colorway_right"] is True


async def test_a_run_changes_nothing_on_any_hat(client, db_session, monkeypatch):
    hat_id, photo = await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    before = (await client.get(f"/api/hats/{hat_id}")).json()
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply({
        photo: _answer("Coronado Hydro", "Hot Pink"),
    }))
    await _run(client)
    after = (await client.get(f"/api/hats/{hat_id}")).json()
    assert after == before
    hat_rows = (await db_session.execute(
        select(func.count()).select_from(ActivityLog).where(ActivityLog.entity_type == "hat")
    )).scalar_one()
    assert hat_rows == 0
    [row] = (await db_session.execute(
        select(ActivityLog).where(ActivityLog.kind == "analysis.model_check")
    )).scalars().all()
    assert "model right on 0 of 1" in row.summary


async def test_every_model_is_tried_on_the_same_hats_and_small_runs_nest(client, db_session, monkeypatch):
    photos = {}
    for i in range(7):
        hat_id, photo = await _confirmed_hat(db_session, "Odysea Hydro", f"Color {i}")
        photos[photo] = hat_id
    calls: list = []
    monkeypatch.setattr(claude_analysis, "analyze_hat_image",
                        _reply({p: _answer("Odysea Hydro") for p in photos}, calls))
    sonnet = [h["hat_id"] for h in (await _run(client, "claude-sonnet-5-5", 5))["hats"]]
    opus = [h["hat_id"] for h in (await _run(client, "claude-opus-5-5", 5))["hats"]]
    assert sonnet == opus, "two models on different hats compare nothing"
    eligible = [hat.id for hat, _p in await model_check.eligible(db_session)]
    assert sonnet == eligible[:5]
    assert {model for _name, model in calls} == {"claude-sonnet-5-5", "claude-opus-5-5"}


async def test_only_confirmed_receipts_on_active_hats_with_photos_count(client, db_session):
    ok, _ = await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    await _confirmed_hat(db_session, "Odysea Hydro", "Black", confirmed=False)   # matcher's link
    await _confirmed_hat(db_session, "Odysea Hydro", "Red", disposed=True)
    await _confirmed_hat(db_session, "Odysea Hydro", "Teal", photo=False)
    await _confirmed_hat(db_session, "3 Hat Travel Case", "Black", title="3 Hat Travel Case - Black")
    assert [hat.id for hat, _p in await model_check.eligible(db_session)] == [ok]
    assert (await client.get("/api/admin/model-check")).json()["eligible"] == 1


async def test_a_second_run_is_refused_while_one_is_going(client, db_session):
    await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    assert model_check.claim()
    resp = await client.post("/api/admin/model-check", json={"model_id": "claude-sonnet-5-5", "sample_size": 5})
    assert resp.status_code == 409


@pytest.mark.parametrize(("body", "expect"), [
    ({"model_id": "claude-sonnet-5-5", "sample_size": 7}, "Sample size"),
    ({"model_id": "claude-sonnet-4-5", "sample_size": 5}, "retired"),
])
async def test_a_bad_request_is_refused_and_frees_the_slot(client, db_session, monkeypatch, body, expect):
    hat_id, photo = await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    resp = await client.post("/api/admin/model-check", json=body)
    assert resp.status_code == 400 and expect in resp.json()["detail"]
    assert not model_check.in_flight(), "a refusal kept the slot, refusing every later run"
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply({photo: _answer("Odysea Hydro")}))
    assert (await _run(client))["status"] == "done"


async def test_no_key_and_no_receipts_are_refused(client, db_session, monkeypatch):
    resp = await client.post("/api/admin/model-check", json={"model_id": "claude-sonnet-5-5", "sample_size": 5})
    assert resp.status_code == 400 and "confirmed purchase" in resp.json()["detail"]
    await _confirmed_hat(db_session, "Odysea Hydro", "Navy")

    async def no_key(_db):
        return None, None
    monkeypatch.setattr("headroom.services.settings_service.get_anthropic_key", no_key)
    resp = await client.post("/api/admin/model-check", json={"model_id": "claude-sonnet-5-5", "sample_size": 5})
    assert resp.status_code == 400 and "No Claude API key" in resp.json()["detail"]


async def test_a_refused_key_stops_the_run_after_one_call(client, db_session, monkeypatch):
    names = [(await _confirmed_hat(db_session, "Odysea Hydro", f"C{i}"))[1] for i in range(3)]
    calls: list = []
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply(
        {n: ClaudeAuthError("Invalid Anthropic API key.") for n in names}, calls))
    run = await _run(client)
    assert run["status"] == "failed"
    assert run["error"] == "Invalid Anthropic API key."
    assert len(calls) == 1


async def test_one_hat_failing_does_not_end_the_run(client, db_session, monkeypatch):
    _a, good = await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    _b, bad = await _confirmed_hat(db_session, "Odysea Hydro", "Black")
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply({
        good: _answer("Odysea Hydro", "Navy"),
        bad: ClaudeAnalysisError("Claude did not return a tool_use block (stop_reason: max_tokens)."),
    }))
    run = await _run(client)
    assert run["status"] == "done"
    assert (run["done"], run["errors"], run["model_right"]) == (2, 1, 1)
    assert run["cost_per_hat"] == pytest.approx(0.0073), "a failed hat is not part of the average"


async def test_a_run_the_process_died_in_reads_interrupted(client, db_session):
    db_session.add(ModelCheckRun(model_id="claude-sonnet-5-5", sample_size=5, status="running",
                                 results=json.dumps([])))
    await db_session.commit()
    [run] = (await client.get("/api/admin/model-check")).json()["runs"]
    assert run["status"] == "interrupted"
    assert (await client.get("/api/admin/model-check")).json()["running"] is False


async def test_runs_are_kept_to_the_last_twenty(client, db_session, monkeypatch):
    for _ in range(25):
        db_session.add(ModelCheckRun(model_id="claude-sonnet-5-5", sample_size=5, status="done"))
    _hat, photo = await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply({photo: _answer("Odysea Hydro")}))
    await _run(client)
    runs = (await client.get("/api/admin/model-check")).json()["runs"]
    assert len(runs) == model_check.KEEP_RUNS
    assert runs[0]["done"] == 1, "the newest run is the one kept first"


async def test_a_model_with_no_price_on_record_reports_no_cost(client, db_session, monkeypatch):
    _hat, photo = await _confirmed_hat(db_session, "Odysea Hydro", "Navy")
    monkeypatch.setattr(claude_analysis, "analyze_hat_image", _reply({photo: _answer("Odysea Hydro")}))
    run = await _run(client, "claude-someday-9")
    assert (run["model_name"], run["cost_total"], run["cost_per_hat"]) == ("claude-someday-9", None, None)
    assert run["hats"][0]["input_tokens"] == 1000


async def test_the_runs_table_is_bookkeeping_to_the_backup_gate():
    assert "model_check_runs" in collection_fingerprint.EXCLUDED_TABLES


async def test_every_model_still_served_has_a_price_and_a_retired_one_none():
    for m in model_catalog.CATALOG:
        assert (m.prices is None) == (m.status == "retired"), m.id
    sonnet = model_catalog.lookup("claude-sonnet-5-5").prices
    assert sonnet.cache_write == pytest.approx(2.50)
    assert sonnet.cost(USAGE) == pytest.approx(0.0073)


async def test_token_usage_is_read_off_the_response():
    class Usage:
        input_tokens, output_tokens = 12, 34
        cache_read_input_tokens, cache_creation_input_tokens = 56, None

    class Message:
        usage = Usage()

    assert TokenUsage.of(Message()) == TokenUsage(12, 34, 56, 0)
    assert TokenUsage.of(object()) is None
