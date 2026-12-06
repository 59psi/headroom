"""The hat page's one-tap receipt offer (`purchase_service._suggestion`).

A hat with no purchase may be offered ONE free receipt, linked with a tap.
The bar is deliberately above the matcher's `fits`: on the owner's shelf a
2024 Pine Green receipt fit two grey hats added in 2026 on the model alone
(neither had a colorway on record), and an offer shown on either hat would
have been a confident wrong answer. So an offer needs the colorway to agree
by name, or the order to fall in the weeks before the hat was added — and a
tie between different receipts is the owner's to break in the full list.

Receipts are imported BEFORE their hats here: an import runs the matcher,
which would otherwise link them and leave nothing to offer.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import update as sa_update

from headroom.models import Hat
from headroom.services import purchase_service

pytestmark = pytest.mark.anyio


def _days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


def _line(title, ref, **extra):
    return {"item_title": title, "order_ref": ref, "price": 89.0, "quantity": 1,
            "size": "Classic", "order_date": _days_ago(10), **extra}


async def _import(client, *lines):
    resp = await client.post("/api/admin/purchases/import", json={"items": list(lines)})
    assert resp.status_code == 200, resp.text
    rows = (await client.get("/api/admin/purchases")).json()
    assert all(r["hat_id"] is None for r in rows), "a receipt linked at import — make the hat after"
    return rows


async def _new_hat(client, model="Odysea Hydro", **extra):
    body = {"condition": "new", "size": "classic", "style": "odysea", "model_name": model, **extra}
    resp = await client.post("/api/hats", json=body)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


async def _for_hat(client, hat_id):
    resp = await client.get(f"/api/admin/purchases/for-hat/{hat_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _set_colorway(db_session, hat_id, colorway):
    await db_session.execute(sa_update(Hat).where(Hat.id == hat_id).values(colorway=colorway))
    await db_session.commit()


async def test_a_receipt_ordered_just_before_the_hat_was_added_is_offered(client):
    """The hat that just arrived: same line, ordered ten days ago, and no
    colorway on record yet — the common case for a new photo."""
    [row] = await _import(client, _line("Odysea Hydro - Smoked Paprika", "R1"))
    hat_id = await _new_hat(client)
    assert (await _for_hat(client, hat_id))["suggested_purchase_id"] == row["id"]


async def test_an_old_receipt_that_fits_on_the_model_alone_is_not_offered(client):
    """The Pine Green case: it FITS (the list still ranks it first), but a
    two-year-old order and no colorway to compare are no evidence it is this
    hat."""
    [row] = await _import(client, _line(
        "Trenches Icon Infinite Thermal - Pine Green", "R1", order_date=_days_ago(700)))
    hat_id = await _new_hat(client, "Trenches Thermal", style="trenches")
    body = await _for_hat(client, hat_id)
    option = next(o for o in body["options"] if o["id"] == row["id"])
    assert option["fits"] is True
    assert body["suggested_purchase_id"] is None


async def test_an_old_receipt_whose_colorway_agrees_by_name_is_offered(client, db_session):
    [row] = await _import(client, _line("Odysea Hydro - Navy", "R1", order_date=_days_ago(700)))
    hat_id = await _new_hat(client)
    await _set_colorway(db_session, hat_id, "navy")  # the same name, as `name_key` reads it
    assert (await _for_hat(client, hat_id))["suggested_purchase_id"] == row["id"]


async def test_two_different_receipts_that_tie_are_left_to_the_owner(client):
    """Two colorways of one line ordered together, and a hat whose colorway
    nobody named: either could be it, so neither is offered."""
    await _import(
        client,
        _line("Odysea Hydro - Navy", "R1"),
        _line("Odysea Hydro - Black", "R2"),
    )
    hat_id = await _new_hat(client)
    body = await _for_hat(client, hat_id)
    assert sum(o["fits"] for o in body["options"]) == 2
    assert body["suggested_purchase_id"] is None


async def test_the_colorway_breaks_that_tie(client, db_session):
    rows = await _import(
        client,
        _line("Odysea Hydro - Navy", "R1"),
        _line("Odysea Hydro - Black", "R2"),
    )
    hat_id = await _new_hat(client)
    await _set_colorway(db_session, hat_id, "Black")
    black = next(r for r in rows if r["order_ref"] == "R2")
    assert (await _for_hat(client, hat_id))["suggested_purchase_id"] == black["id"]


async def test_units_of_one_order_line_are_interchangeable(client):
    """Quantity 2 imports as two rows of one line: whichever is offered, the
    hat gets the same price, date and colorway."""
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1", quantity=2))
    assert len(rows) == 2
    hat_id = await _new_hat(client)
    assert (await _for_hat(client, hat_id))["suggested_purchase_id"] == min(r["id"] for r in rows)


async def test_a_receipt_on_another_hat_is_never_offered(client):
    [row] = await _import(client, _line("Odysea Hydro - Navy", "R1"))
    first = await _new_hat(client)
    linked = await client.post(f"/api/admin/purchases/{row['id']}/link", json={"hat_id": first})
    assert linked.status_code == 200, linked.text
    second = await _new_hat(client)
    body = await _for_hat(client, second)
    assert any(o["id"] == row["id"] for o in body["options"]), "still listed, to move"
    assert body["suggested_purchase_id"] is None


async def test_a_hat_that_has_its_purchase_is_offered_nothing(client):
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1", quantity=2))
    hat_id = await _new_hat(client)
    linked = await client.post(f"/api/admin/purchases/{rows[0]['id']}/link", json={"hat_id": hat_id})
    assert linked.status_code == 200, linked.text
    assert (await _for_hat(client, hat_id))["suggested_purchase_id"] is None


async def test_a_receipt_dated_after_the_hat_was_added_is_not_offered(client):
    """The date veto stands under the offer: a later order is a hat still to
    be photographed, not this one."""
    await _import(client, _line("Odysea Hydro - Navy", "R1", order_date=_days_ago(-5)))
    hat_id = await _new_hat(client)
    assert (await _for_hat(client, hat_id))["suggested_purchase_id"] is None


async def test_the_window_runs_from_the_order_day_to_ninety_days_on():
    """Measured on the dates alone, both edges — and the one-day slack the
    date veto gives a Pacific-evening hat whose UTC day reads one ahead."""
    from datetime import datetime, timezone

    hat = Hat(created_at=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc))

    def at(d):
        return datetime.fromisoformat(d).replace(tzinfo=timezone.utc)
    within = purchase_service.SUGGEST_ORDERED_WITHIN.days
    assert purchase_service._ordered_just_before(at("2026-12-01"), hat)
    assert purchase_service._ordered_just_before(at("2026-12-02"), hat)  # the slack
    assert not purchase_service._ordered_just_before(at("2026-12-03"), hat)
    edge = (hat.created_at - timedelta(days=within)).date().isoformat()
    assert purchase_service._ordered_just_before(at(edge), hat)
    past = (hat.created_at - timedelta(days=within + 1)).date().isoformat()
    assert not purchase_service._ordered_just_before(at(past), hat)
    assert not purchase_service._ordered_just_before(None, hat)
