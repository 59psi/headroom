"""Linking a purchase to a hat by hand, and receipt colorways wired through.

The matcher links what its rules can tell apart. On the owner's real shelf
that left 95 of 294 purchase units unmatched: 78 were travel cases, and most
of the 17 hat lines missed on spelling — receipts say "Odyssey" where every
hat says "Odysea", and "The Shore Hydro" where the hat says "Shore Hydro".
The rest needed a person: fifteen `Trenches Hydro` hats with nothing on
record to tell them apart. These cover the matcher's spelling fixes, the
accessory flag, the ranked pick lists, the hand-made link (and its undo),
and the receipt's colorway reaching the picker and the analyzer's validator.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select
from sqlalchemy import update as sa_update

from headroom.models import Hat, Purchase
from headroom.services import catalog_service, naming, purchase_service

pytestmark = pytest.mark.anyio


def _hat(model, **extra):
    return {"condition": "new", "size": "classic", "style": "odysea", "model_name": model, **extra}


def _line(title, ref, **extra):
    return {"item_title": title, "order_ref": ref, "price": 79.0, "quantity": 1,
            "size": "Classic", "order_date": "2025-03-05", **extra}


async def _import(client, *lines):
    resp = await client.post("/api/admin/purchases/import", json={"items": list(lines)})
    assert resp.status_code == 200, resp.text
    return {p["order_ref"]: p for p in (await client.get("/api/admin/purchases")).json()}


async def _new_hat(client, model, **extra):
    resp = await client.post("/api/hats", json=_hat(model, **extra))
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


async def _set_colorway(db_session, hat_id, colorway):
    await db_session.execute(sa_update(Hat).where(Hat.id == hat_id).values(colorway=colorway))
    await db_session.commit()


# ---- the matcher's spelling fixes ------------------------------------------ #


async def test_a_receipt_spelling_odyssey_matches_an_odysea_hat(client):
    hat_id = await _new_hat(client, "Odysea Hydro")
    rows = await _import(client, _line("Odyssey Aloha Hydro - Black", "R1"))
    assert rows["R1"]["hat_id"] == hat_id, "the Odyssey spelling kept the receipt off its hat"


async def test_a_leading_the_is_ignored_on_either_side(client):
    """A receipt with MORE words already reaches a hat by containment, so
    the article only decides anything the other way round: a hat recorded
    as "The Shore Hydro" against a receipt that leaves it off."""
    hat_id = await _new_hat(client, "The Shore Hydro")
    rows = await _import(client, _line("Shore Hydro - Ink Camo", "R1"))
    assert rows["R1"]["hat_id"] == hat_id


async def test_the_same_line_with_and_without_the_is_an_exact_model_match():
    assert purchase_service._model_tier("Shore Hydro", "The Shore Hydro") == purchase_service.MODEL_EXACT


# ---- re-importing an export of the same history ---------------------------- #


async def test_an_order_number_with_a_hash_is_the_same_order(client):
    """The owner's second export printed `#1294073` where the first had
    `1294073`, and every one of 341 units imported again."""
    await _import(client, _line("Odysea Hydro - Navy", "1294073"))
    resp = await client.post("/api/admin/purchases/import",
                             json={"items": [_line("Odysea Hydro - Navy", "#1294073")]})
    assert resp.json()["imported"] == 0
    assert len((await client.get("/api/admin/purchases")).json()) == 1


async def test_a_line_with_no_size_is_not_a_new_unit_of_one_that_has_one(client):
    await _import(client, _line("All Day Beanie - Black", "1715774", size="Small", price=0.0))
    resp = await client.post("/api/admin/purchases/import",
                             json={"items": [_line("All Day Beanie - Black", "1715774", size=None, price=0.0)]})
    assert resp.json()["imported"] == 0, "an unknown size duplicated a beanie already on record"


async def test_two_stated_sizes_are_still_two_units(client):
    await _import(client, _line("Odysea Hydro - Navy", "R1", size="Classic"))
    resp = await client.post("/api/admin/purchases/import",
                             json={"items": [_line("Odysea Hydro - Navy", "R1", size="Small")]})
    assert resp.json()["imported"] == 1


async def test_a_sales_tag_in_parentheses_is_not_a_colorway(client):
    """The eBay line "…HAWAII MAUI STRONG (RARE)" gave a hat the colorway
    "RARE" — the title splitter's "(…)" rule is for the analyzer's old model
    names, not for a seller's listing title."""
    rows = await _import(client, {
        "item_title": "MELIN TRENCHES ICON HYDRO HAWAII MAUI STRONG (RARE)",
        "order_ref": "15-12273-68404", "price": 130.0, "quantity": 1,
    })
    assert rows["15-12273-68404"]["colorway"] is None


async def test_a_separated_colorway_is_still_read_from_the_title(client):
    rows = await _import(client, {"item_title": "Trenches Hydro - Bone", "order_ref": "R9", "quantity": 1})
    assert rows["R9"]["colorway"] == "Bone"


@pytest.mark.parametrize(("title", "colorway"), [
    # 2.84.1 only stopped a tag being read as the WHOLE colorway; after a
    # separator it still rode along.
    ("Melin Trenches Icon Hydro - Black (RARE)", "Black"),
    ("MELIN Odysea Hydro - Navy NEW WITH TAGS", "Navy"),
    ("Melin A-Game Hydro - RARE", None),
    # A real colorway is left whole, brackets included.
    ("Trenches Hydro - Moonbeam (Pirate Black)", "Moonbeam (Pirate Black)"),
    ("Odysea Hydro - Rare Earth Green", "Rare Earth Green"),
])
async def test_a_sellers_tag_comes_off_a_separated_colorway(client, title, colorway):
    rows = await _import(client, {"item_title": title, "order_ref": "T1", "quantity": 1})
    assert rows["T1"]["colorway"] == colorway


async def test_a_stated_colorway_loses_its_tags_too(client):
    rows = await _import(client, {
        "item_title": "Odysea Hydro", "colorway": "Sage (NWT)", "order_ref": "T2", "quantity": 1,
    })
    assert rows["T2"]["colorway"] == "Sage"


async def test_the_repair_cleans_old_tagged_colorways_and_their_copies(db_session):
    """Rows imported before the fix: the receipt's colorway, the hat colorway
    its link copied, and the link's record of that write — so an unlink still
    reverts exactly what was written. A hat the owner has since recolored is
    left alone."""
    copied = Hat(condition="new", size="classic", style="odysea", model_name="Odysea Hydro",
                 colorway="Black (RARE)")
    bare = Hat(condition="new", size="classic", style="odysea", model_name="Odysea Hydro",
               colorway="RARE")
    recolored = Hat(condition="new", size="classic", style="odysea", model_name="Odysea Hydro",
                    colorway="Navy")
    db_session.add_all([copied, bare, recolored])
    await db_session.flush()
    rows = [
        Purchase(item_title="Odysea Hydro - Black (RARE)", model_name="Odysea Hydro",
                 colorway="Black (RARE)", quantity=1, hat_id=copied.id,
                 match_writes=json.dumps({"colorway": "Black (RARE)", "purchase_price": 89.0})),
        Purchase(item_title="Odysea Hydro - RARE", model_name="Odysea Hydro",
                 colorway="RARE", quantity=1, hat_id=bare.id,
                 match_writes=json.dumps({"colorway": "RARE"})),
        Purchase(item_title="Odysea Hydro - Navy (RARE)", model_name="Odysea Hydro",
                 colorway="Navy (RARE)", quantity=1, hat_id=recolored.id),
    ]
    db_session.add_all(rows)
    await db_session.commit()

    assert await purchase_service.strip_sales_tag_colorways(db_session) == 3

    for row in (*rows, copied, bare, recolored):
        await db_session.refresh(row)
    assert [p.colorway for p in rows] == ["Black", None, "Navy"]
    assert (copied.colorway, bare.colorway, recolored.colorway) == ("Black", None, "Navy")
    assert json.loads(rows[0].match_writes) == {"colorway": "Black", "purchase_price": 89.0}
    assert json.loads(rows[1].match_writes) == {}
    # Idempotent: a second run (an imported backup that already had it) changes nothing.
    assert await purchase_service.strip_sales_tag_colorways(db_session) == 0


async def test_a_one_size_line_split_at_its_last_slash_is_rejoined_on_import(client):
    """The owner's All Day Beanie receipt printed "Black / O/S"; an export
    split it at the last slash, and "S" read as Small."""
    rows = await _import(client, {
        "item_title": "All Day Beanie - Black", "colorway": "Black / O", "size": "S",
        "order_ref": "T3", "quantity": 1, "price": 0,
    })
    assert rows["T3"]["colorway"] == "Black"
    assert rows["T3"]["size"] is None


@pytest.mark.parametrize(("colorway", "size"), [
    ("Navy", "S"),               # a real Small
    ("Black / O", "Classic"),    # nothing was split off
    ("Canopy / Khaki", "OSK"),   # a colorway with its own slash
])
async def test_only_that_exact_split_is_rejoined(colorway, size):
    assert naming.rejoin_one_size(colorway, size) == (colorway, size)


async def test_the_repair_rejoins_old_split_one_size_lines(db_session):
    """Purchase 118 on the owner's shelf: colorway "Black / O", size Small,
    and the link had copied "Black / O" onto the beanie (hat 234)."""
    beanie = Hat(condition="new", size="classic", style="destination",
                 model_name="Destination Thermal", colorway="Black / O")
    small_cap = Hat(condition="new", size="small", style="trenches", model_name="Trenches Hydro",
                    colorway="Navy")
    db_session.add_all([beanie, small_cap])
    await db_session.flush()
    split = Purchase(
        item_title="All Day Beanie - Black", model_name="All Day Beanie", colorway="Black / O",
        size="small", quantity=1, price=0.0, hat_id=beanie.id,
        match_writes=json.dumps({"colorway": "Black / O", "purchase_price": 0.0}),
    )
    real_small = Purchase(
        item_title="Trenches Hydro - Navy", model_name="Trenches Hydro", colorway="Navy",
        size="small", quantity=1, hat_id=small_cap.id,
    )
    db_session.add_all([split, real_small])
    await db_session.commit()

    assert await purchase_service.rejoin_one_size_colorways(db_session) == 1

    for row in (split, real_small, beanie, small_cap):
        await db_session.refresh(row)
    assert (split.colorway, split.size) == ("Black", None)
    assert beanie.colorway == "Black"
    assert json.loads(split.match_writes) == {"colorway": "Black", "purchase_price": 0.0}
    assert (real_small.colorway, real_small.size, small_cap.colorway) == ("Navy", "small", "Navy")
    assert await purchase_service.rejoin_one_size_colorways(db_session) == 0


async def test_a_resellers_cl_size_reads_as_classic():
    assert naming.normalize_size("CL") == "classic"


# ---- what the matcher must NOT link on its own ----------------------------- #


async def test_a_hat_whose_series_the_receipt_never_names_is_not_its_hat(client, db_session):
    """The orange "Have More Fun" hat held a "23XI Hydro - White Speed Camo"
    receipt and had been given that colorway — 84 of 108 links to a hat with
    a series shared no word with their receipt, and every one checked was
    wrong."""
    hat_id = await _new_hat(client, "Odysea Hydro", artist_series="Have More Fun")
    rows = await _import(client, _line("Odysea 23XI Hydro - White Speed Camo", "R1"))
    assert rows["R1"]["hat_id"] is None
    assert (await client.get(f"/api/hats/{hat_id}")).json()["colorway"] is None


async def test_a_series_the_title_shares_a_word_with_still_links(client):
    hat_id = await _new_hat(client, "Trenches Icon Thermal", artist_series="CAMO")
    rows = await _import(client, _line("Trenches Icon Thermal - Black Camo", "R1"))
    assert rows["R1"]["hat_id"] == hat_id


async def test_a_real_coin_toss_is_left_for_the_owner(client):
    """Two free hats that read differently — a Classic and a Small — and one
    receipt that states no size, so it fits both equally: linking either is a
    guess that writes onto the hat."""
    await _new_hat(client, "Trenches Hydro", size="classic")
    await _new_hat(client, "Trenches Hydro", size="small")
    resp = await client.post("/api/admin/purchases/import",
                             json={"items": [_line("Trenches Hydro - Black", "R1", size=None)]})
    body = resp.json()
    assert (body["matched"], body["needs_choice"]) == (0, 1), body


async def test_identical_hats_still_take_their_receipts(client):
    a = await _new_hat(client, "Trenches Hydro")
    b = await _new_hat(client, "Trenches Hydro")
    resp = await client.post("/api/admin/purchases/import",
                             json={"items": [_line("Trenches Hydro - Black", "R1", quantity=2)]})
    assert resp.json()["matched"] == 2
    for hat_id in (a, b):
        assert (await client.get(f"/api/hats/{hat_id}")).json()["purchase_price"] == 79.0


# ---- reviewing the links the old rules made -------------------------------- #


async def _legacy_wrong_link(client, db_session):
    """What the old matcher left behind: a "23XI" receipt on the orange "Have
    More Fun" hat, its colorway and price copied over, and — made before the
    record of a link's writes existed — `match_writes` NULL."""
    hat_id = await _new_hat(client, "Odysea Hydro", artist_series="Have More Fun")
    rows = await _import(client, _line("Odysea 23XI Hydro - White Speed Camo", "R1", price=89.0))
    pid = rows["R1"]["id"]
    await db_session.execute(sa_update(Purchase).where(Purchase.id == pid).values(hat_id=hat_id))
    await db_session.execute(sa_update(Hat).where(Hat.id == hat_id).values(
        colorway="White Speed Camo", purchase_price=89.0))
    await db_session.commit()
    return pid, hat_id


async def test_a_link_the_corrected_rules_reject_is_listed_as_suspect(client, db_session):
    pid, _ = await _legacy_wrong_link(client, db_session)
    row = next(p for p in (await client.get("/api/admin/purchases")).json() if p["id"] == pid)
    assert row["suspect"] is True
    # The rule that rejects it, so the page names the field rather than guessing.
    assert row["suspect_reason"] == "series"


async def test_the_hat_page_list_flags_its_suspect_link_too(client, db_session):
    pid, hat_id = await _legacy_wrong_link(client, db_session)
    linked = (await client.get(f"/api/admin/purchases/for-hat/{hat_id}")).json()["linked"]
    assert [(p["id"], p["suspect"], p["suspect_reason"]) for p in linked] == [(pid, True, "series")]


async def test_keeping_a_link_stops_it_being_suspect(client, db_session):
    pid, _ = await _legacy_wrong_link(client, db_session)
    resp = await client.post(f"/api/admin/purchases/{pid}/confirm")
    assert resp.status_code == 200, resp.text
    assert resp.json()["link_confirmed_at"] is not None
    row = next(p for p in (await client.get("/api/admin/purchases")).json() if p["id"] == pid)
    assert row["suspect"] is False


async def test_rejecting_an_old_link_clears_what_it_copied(client, db_session):
    pid, hat_id = await _legacy_wrong_link(client, db_session)
    resp = await client.post(f"/api/admin/purchases/{pid}/unmatch?clear_copied=true")
    assert resp.status_code == 200, resp.text
    hat = (await client.get(f"/api/hats/{hat_id}")).json()
    assert (hat["colorway"], hat["purchase_price"]) == (None, None), (
        "the wrong receipt's colorway and price stayed on the hat"
    )


async def test_a_plain_unlink_of_an_old_link_still_leaves_values_alone(client, db_session):
    pid, hat_id = await _legacy_wrong_link(client, db_session)
    await client.post(f"/api/admin/purchases/{pid}/unmatch")
    hat = (await client.get(f"/api/hats/{hat_id}")).json()
    assert (hat["colorway"], hat["purchase_price"]) == ("White Speed Camo", 89.0)


async def test_unlink_all_suspect_spares_kept_and_hand_made_links(client, db_session):
    suspect, suspect_hat = await _legacy_wrong_link(client, db_session)
    kept_hat = await _new_hat(client, "Eagle Denim", artist_series="Union")
    rows = await _import(client, _line("Odysea Hydro - Navy", "K1"))
    await client.post(f"/api/admin/purchases/{rows['K1']['id']}/link", json={"hat_id": kept_hat})

    resp = await client.post("/api/admin/purchases/unlink-suspect")
    assert resp.status_code == 200, resp.text
    assert resp.json()["unmatched"] == 1
    after = {p["id"]: p for p in (await client.get("/api/admin/purchases")).json()}
    assert after[suspect]["hat_id"] is None
    assert after[rows["K1"]["id"]]["hat_id"] == kept_hat, "a hand-made link is vouched for"
    assert (await client.get(f"/api/hats/{suspect_hat}")).json()["colorway"] is None


# ---- accessories ------------------------------------------------------------ #


async def test_travel_cases_are_flagged_as_accessories(client):
    rows = await _import(
        client,
        _line("3 Hat Travel Case - Black", "C1", size=None, price=49.0),
        _line("Odysea Hydro - Navy", "H1"),
    )
    assert rows["C1"]["accessory"] is True
    assert rows["H1"]["accessory"] is False


# ---- pick lists ------------------------------------------------------------- #


async def test_the_hat_list_leads_with_fits_and_still_offers_the_rest(client):
    rows = await _import(client, _line("Trenches Icon Hydro - Black Camo", "R1"))
    other = await _new_hat(client, "Eagle Denim")  # created first: order must come from the fit
    fits = await _new_hat(client, "Trenches Hydro")

    resp = await client.get(f"/api/admin/purchases/{rows['R1']['id']}/hats")
    assert resp.status_code == 200, resp.text
    options = resp.json()["options"]
    ids = [o["hat_id"] for o in options]
    assert ids[0] == fits and options[0]["fits"] is True
    assert other in ids, "a hat the rules exclude must still be offered — that is why a person picks"
    assert next(o for o in options if o["hat_id"] == other)["fits"] is False


async def test_the_hat_list_flags_a_hat_that_already_holds_a_purchase(client):
    taken = await _new_hat(client, "Odysea Hydro")
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1"), _line("Odysea Hydro - Navy", "R2"))
    holder = next(p for p in rows.values() if p["hat_id"] == taken)
    free = next(p for p in rows.values() if p["hat_id"] is None)

    options = (await client.get(f"/api/admin/purchases/{free['id']}/hats")).json()["options"]
    assert next(o for o in options if o["hat_id"] == taken)["linked_purchase_id"] == holder["id"]


async def test_a_taken_hats_price_is_not_evidence_for_another_receipt(client, db_session):
    """A hat linked to one receipt carries that receipt's price. At melin's
    common price points the pick list was marking a "Yellow Jacket" hat as
    fitting a "Chain Camo" receipt on $89 alone."""
    taken = await _new_hat(client, "Trenches Hydro")
    await _import(client, _line("Trenches Hydro - Yellow Jacket", "R1", price=89.0))
    assert (await client.get(f"/api/hats/{taken}")).json()["colorway"] == "Yellow Jacket"
    rows = await _import(client, _line("Trenches Hydro - Chain Camo", "R2", price=89.0))

    options = (await client.get(f"/api/admin/purchases/{rows['R2']['id']}/hats")).json()["options"]
    held = next(o for o in options if o["hat_id"] == taken)
    assert held["fits"] is False, "another receipt's $89 made a Yellow Jacket hat fit Chain Camo"
    assert "price" not in held["agrees"]


async def test_the_purchase_list_for_a_hat_skips_accessories(client):
    hat_id = await _new_hat(client, "Odysea Hydro")
    await _import(client, _line("3 Hat Travel Case - Black", "C1", size=None, price=49.0))
    resp = await client.get(f"/api/admin/purchases/for-hat/{hat_id}")
    assert resp.status_code == 200, resp.text
    assert resp.json()["options"] == []


async def test_the_purchase_list_for_a_hat_shows_its_link_and_flags_others(client):
    a = await _new_hat(client, "Odysea Hydro")
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1"))
    b = await _new_hat(client, "Odysea Hydro")

    for_b = (await client.get(f"/api/admin/purchases/for-hat/{b}")).json()
    assert for_b["linked"] == []
    elsewhere = next(o for o in for_b["options"] if o["id"] == rows["R1"]["id"])
    assert elsewhere["linked_hat_id"] == a, "a purchase on another hat is offered, flagged, to move"
    for_a = (await client.get(f"/api/admin/purchases/for-hat/{a}")).json()
    assert [p["id"] for p in for_a["linked"]] == [rows["R1"]["id"]]


# ---- linking ----------------------------------------------------------------- #


async def test_linking_fills_the_hats_empty_fields_and_unlink_undoes_it(client):
    rows = await _import(client, _line("Trenches Icon Hydro - Black Camo", "R1", price=89.0))
    hat_id = await _new_hat(client, "Eagle Denim")  # nothing the matcher would pair
    pid = rows["R1"]["id"]

    resp = await client.post(f"/api/admin/purchases/{pid}/link", json={"hat_id": hat_id})
    assert resp.status_code == 200, resp.text
    assert resp.json()["wrote"] == ["colorway", "purchase_price", "purchased_at"]
    hat = (await client.get(f"/api/hats/{hat_id}")).json()
    assert (hat["purchase_price"], hat["colorway"]) == (89.0, "Black Camo")

    assert (await client.post(f"/api/admin/purchases/{pid}/unmatch")).status_code == 200
    hat = (await client.get(f"/api/hats/{hat_id}")).json()
    assert (hat["purchase_price"], hat["colorway"]) == (None, None)


async def test_linking_never_overwrites_what_the_hat_already_says(client, db_session):
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1", price=79.0))
    hat_id = await _new_hat(client, "Eagle Denim", purchase_price=60.0)
    await _set_colorway(db_session, hat_id, "Bone")

    resp = await client.post(f"/api/admin/purchases/{rows['R1']['id']}/link", json={"hat_id": hat_id})
    assert resp.json()["wrote"] == ["purchased_at"]
    hat = (await client.get(f"/api/hats/{hat_id}")).json()
    assert (hat["purchase_price"], hat["colorway"]) == (60.0, "Bone")


async def test_the_receipt_colorway_replaces_a_wrong_one_only_when_asked(client, db_session):
    rows = await _import(client, _line("Eagle Mill Union - Hickory Denim", "R1", price=200.0))
    hat_id = await _new_hat(client, "Eagle Denim")
    await _set_colorway(db_session, hat_id, "Navy Denium")
    pid = rows["R1"]["id"]

    resp = await client.post(
        f"/api/admin/purchases/{pid}/link", json={"hat_id": hat_id, "receipt_colorway": True}
    )
    assert resp.status_code == 200, resp.text
    assert "colorway" in resp.json()["wrote"]
    assert (await client.get(f"/api/hats/{hat_id}")).json()["colorway"] == "Hickory Denim"

    await client.post(f"/api/admin/purchases/{pid}/unmatch")
    assert (await client.get(f"/api/hats/{hat_id}")).json()["colorway"] == "Navy Denium", (
        "unlinking must put back the colorway the receipt replaced, not blank it"
    )


async def test_a_hat_holding_a_purchase_is_a_conflict_unless_replaced(client):
    hat_id = await _new_hat(client, "Odysea Hydro")
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1", price=79.0),
                         _line("Odysea Hydro - Navy", "R2", price=99.0))
    holder = next(p for p in rows.values() if p["hat_id"] == hat_id)
    other = next(p for p in rows.values() if p["hat_id"] is None)

    refused = await client.post(f"/api/admin/purchases/{other['id']}/link", json={"hat_id": hat_id})
    assert refused.status_code == 409
    assert "already linked" in refused.json()["detail"]

    resp = await client.post(
        f"/api/admin/purchases/{other['id']}/link", json={"hat_id": hat_id, "replace": True}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["replaced_purchase_id"] == holder["id"]
    after = {p["id"]: p for p in (await client.get("/api/admin/purchases")).json()}
    assert after[holder["id"]]["hat_id"] is None
    assert after[other["id"]]["hat_id"] == hat_id
    assert (await client.get(f"/api/hats/{hat_id}")).json()["purchase_price"] == other["price"], (
        "the replaced purchase's price must be reverted and the new one written"
    )


async def test_linking_a_purchase_from_one_hat_to_another_moves_it(client):
    a = await _new_hat(client, "Odysea Hydro")
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1", price=79.0))
    b = await _new_hat(client, "Odysea Hydro")
    pid = rows["R1"]["id"]

    resp = await client.post(f"/api/admin/purchases/{pid}/link", json={"hat_id": b})
    assert resp.status_code == 200, resp.text
    assert resp.json()["moved_from_hat_id"] == a
    assert (await client.get(f"/api/hats/{a}")).json()["purchase_price"] is None
    assert (await client.get(f"/api/hats/{b}")).json()["purchase_price"] == 79.0


async def test_linking_logs_who_made_the_link(client, db_session):
    from headroom.models import ActivityLog

    rows = await _import(client, _line("Odysea Hydro - Navy", "R1"))
    hat_id = await _new_hat(client, "Eagle Denim")
    await client.post(f"/api/admin/purchases/{rows['R1']['id']}/link", json={"hat_id": hat_id})
    kinds = (await db_session.execute(select(ActivityLog.kind))).scalars().all()
    assert "purchase.linked" in kinds


async def test_a_link_that_replaces_moves_or_reconfirms_is_on_record(client, db_session):
    """Replacing a hat's purchase and moving one off another hat each revert
    fields on a hat, and re-choosing the hat a purchase is on vouches for it
    — all three were silent in the activity log."""
    from headroom.models import ActivityLog

    a = await _new_hat(client, "Odysea Hydro")
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1", price=79.0))
    b = await _new_hat(client, "Odysea Hydro")
    first = rows["R1"]["id"]
    rows = await _import(client, _line("Odysea Hydro - Sage", "R2", price=69.0))
    second = rows["R2"]["id"]
    await client.post(f"/api/admin/purchases/{second}/unmatch")

    async def kinds_for(pid):
        rows = (await db_session.execute(
            select(ActivityLog.kind, ActivityLog.details)
            .where(ActivityLog.entity_type == "purchase", ActivityLog.entity_id == pid)
            .order_by(ActivityLog.id)
        )).all()
        return [(kind, json.loads(details or "{}")) for kind, details in rows]

    # Move: R1 goes from hat a to hat b.
    assert (await client.post(f"/api/admin/purchases/{first}/link", json={"hat_id": b})).status_code == 200
    moved = [d for k, d in await kinds_for(first) if k == "purchase.unmatched"]
    assert moved and moved[-1]["hat_id"] == a and moved[-1]["moved_to_hat_id"] == b

    # Replace: R2 takes hat b from R1.
    resp = await client.post(f"/api/admin/purchases/{second}/link", json={"hat_id": b, "replace": True})
    assert resp.status_code == 200, resp.text
    replaced = [d for k, d in await kinds_for(first) if k == "purchase.unmatched"]
    assert replaced[-1]["hat_id"] == b and replaced[-1]["replaced_by_purchase_id"] == second

    # Re-confirm: an unvouched link re-chosen from the picker.
    await db_session.execute(sa_update(Purchase).where(Purchase.id == second).values(link_confirmed_at=None))
    await db_session.commit()
    before = [k for k, _ in await kinds_for(second)].count("purchase.confirmed")
    assert (await client.post(f"/api/admin/purchases/{second}/link", json={"hat_id": b})).status_code == 200
    assert [k for k, _ in await kinds_for(second)].count("purchase.confirmed") == before + 1


async def test_linking_unknown_rows_is_not_found(client):
    hat_id = await _new_hat(client, "Odysea Hydro")
    assert (await client.post("/api/admin/purchases/999/link", json={"hat_id": hat_id})).status_code == 404
    rows = await _import(client, _line("Odysea Hydro - Navy", "R1"))
    pid = next(iter(rows.values()))["id"]
    assert (await client.post(f"/api/admin/purchases/{pid}/link", json={"hat_id": 999})).status_code == 404
    assert (await client.get("/api/admin/purchases/999/hats")).status_code == 404
    assert (await client.get("/api/admin/purchases/for-hat/999")).status_code == 404


# ---- receipt colorways, wired through -------------------------------------- #


async def test_the_colorway_picker_offers_what_was_bought_first(client, db_session):
    # The case names the line it fits — the shape where only the accessory
    # rule, not the model rule, keeps its colorway out.
    await _import(client, _line("Odyssey Neon Hydro - Neon Orange", "R1"),
                  _line("Odysea Hydro Travel Case - Black", "C1", size=None, price=49.0))
    options = await catalog_service.catalog_options(db_session, model="Odysea Hydro")
    values = [o["value"] for o in options]
    assert values and values[0] == "Neon Orange", "a colorway on the owner's receipt must be offered"
    assert "Black" not in values, "a travel case's colorway is not a hat's"


async def test_a_colorway_on_a_receipt_counts_as_a_real_product(client, db_session):
    await _import(client, _line("Eagle Mill Union - Hickory Denim", "R1"))
    assert await catalog_service.is_real_product(db_session, "Eagle Mill Union", "Hickory Denim")
    assert not await catalog_service.is_real_product(db_session, "Eagle Mill Union", "Hickory")
    count = len((await db_session.execute(select(Purchase))).scalars().all())
    assert count == 1
