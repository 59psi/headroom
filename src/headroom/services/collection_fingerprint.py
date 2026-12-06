"""Has the COLLECTION changed? — the question the backup gate asks of the database.

The scheduled backup writes an archive only when something changed since the
last one, so a fixed-size window of archives spans as much history as the
collection took to change that many times. It answered "changed" from the
database FILE — the size and mtime of `headroom.db` and its WAL — and the file
moves on writes that change nothing anyone would restore:

* the nightly re-pricing sweep stamps `resale_checked_at` on every hat it
  consults, and commits, even when no price moved;
* a clean shutdown checkpoints the WAL into the main file, which rewrites both;
* the retention prune deletes old audit rows and expired sessions every day;
* a login writes a session row and an audit row, and a passkey login bumps the
  credential's `sign_count`.

Measured: with re-pricing on (the default) every daily cycle wrote a full
tarball, and a stop/start with no activity at all wrote another. KEEP=5 then
covered five DAYS rather than five changes — each "restatement of the newest
one" evicting a real historical snapshot, the pattern the gate exists to stop.

So this digests the ROWS instead: every mapped table's content, minus the
tables and columns that are the app's own bookkeeping. A checkpoint moves no
rows; a login writes only excluded tables. Reading a few thousand rows is
milliseconds, cheap beside the tarball it decides about.

Scraped market prices are not collection content either (2.86.0). The melin
median and the eBay comps are re-read from live marketplaces by every sweep
and drift night to night with no one touching the shelf, so while a moved
median counted, the nightly sweep reopened the gate almost every night and
KEEP=5 again spanned five days of drift instead of five edits. A restore does
not need last night's median — the next sweep re-reads it — it needs the hats,
cases, wears, purchases and the prices a person typed in. Those last share the
scraped columns (`resale_price`, told apart by `resale_price_scope`), so the
price is not dropped outright: it is digested through `_OWNER_VALUES`, which
reads it only where the scope is `manual`. Typing, changing or clearing your
own price is a change; a sweep's new median never is.

Synchronous on purpose: the gate runs in a worker thread, and this opens its
own read-only engine rather than borrowing the app's async one. Statements are
built from the models' metadata, so no SQL is assembled from strings.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import ColumnElement, Table, case, create_engine, select

from headroom.database import Base
from headroom.models import __all_models__
from headroom.models.hat import ResaleScope

# Imported for its side effect: every model registered on `Base.metadata`, so
# the digest covers every table the app declares, not only the ones some
# earlier import happened to load.
_ = __all_models__

#: Tables whose rows record what the APP did rather than what the collection
#: holds. They are still in every archive — the backup copies the whole file —
#: they just do not, on their own, make a new archive worth writing: an audit
#: row or a session appears with every login and disappears with every prune.
EXCLUDED_TABLES: frozenset[str] = frozenset({
    "activity_log",
    "auth_sessions",
    "analysis_jobs",
    "import_jobs",
    "import_job_items",
    # The app measuring Claude models against the owner's receipts: a run
    # writes a row per check and changes nothing about any hat.
    "model_check_runs",
})

#: Columns rewritten on rows whose content did not change, or holding a
#: scraped market figure. Everything else in a table is content.
EXCLUDED_COLUMNS: dict[str, frozenset[str]] = {
    "hats": frozenset({
        # "When the marketplace was last asked" — stamped on every consult,
        # whatever the answer.
        "resale_checked_at",
        "ebay_checked_at",
        # The price's source LABEL, which every consult rewrites with the
        # listing count ("median of 8 live … listings"): that count moves with
        # every listing that comes or goes, median unchanged.
        "resale_price_source",
        # The melin median and what it is a median OF (model or category). A
        # MANUAL price lives here too and is digested via `_OWNER_VALUES`.
        "resale_price",
        "resale_price_scope",
        # The eBay comps (`hat_service.EBAY_COMP_FIELDS`). The search URL is
        # built from the hat's own name and does not drift, so it stays in.
        "ebay_avg_price",
        "ebay_median_price",
        "ebay_listing_count",
    }),
    # A counter every passkey login increments.
    "passkey_credentials": frozenset({"sign_count"}),
}


def _owner_resale_price(table: Table) -> ColumnElement:
    """The resale price where a PERSON set it, NULL where a sweep did.

    Scope `manual` is written only by the owner's edit (`hat_service`), and
    the sweep and re-analysis both leave such a hat alone, so this reads the
    owner's number and nothing else: entering, changing or clearing it moves
    the digest; a scraped median never does.
    """
    return case(
        (table.c.resale_price_scope == ResaleScope.MANUAL.value, table.c.resale_price),
        else_=None,
    ).label("owner_resale_price")


#: Owner content read out of a column `EXCLUDED_COLUMNS` drops because it is
#: shared with scraped data. Digested after the table's own columns.
_OWNER_VALUES: dict[str, tuple[Callable[[Table], ColumnElement], ...]] = {
    "hats": (_owner_resale_price,),
}

#: `updated_at` is an `onupdate=now()` stamp wherever it appears, so it moves
#: with any UPDATE — including one that wrote only an excluded column.
_EXCLUDED_EVERYWHERE: frozenset[str] = frozenset({"updated_at"})


def digest(db_path: Path) -> str:
    """A hex digest of the collection's content in the SQLite file at `db_path`.

    Rows are read in primary-key order, so the digest does not depend on
    where SQLite happens to keep them on disk. Raises SQLAlchemy's
    `DBAPIError` if the file cannot be read — the caller decides what an
    unreadable database means for its gate.
    """
    engine = create_engine(f"sqlite:///file:{db_path}?mode=ro&uri=true")
    try:
        h = hashlib.sha256()
        with engine.connect() as conn:
            for table in Base.metadata.sorted_tables:
                if table.name in EXCLUDED_TABLES:
                    continue
                skip = EXCLUDED_COLUMNS.get(table.name, frozenset()) | _EXCLUDED_EVERYWHERE
                columns: list[ColumnElement] = [c for c in table.columns if c.name not in skip]
                columns += [owner(table) for owner in _OWNER_VALUES.get(table.name, ())]
                if not columns:
                    continue
                h.update(f"\x00{table.name}:{','.join(c.name for c in columns)}\x00".encode())
                ordered = select(*columns).order_by(*table.primary_key.columns)
                for row in conn.execute(ordered):
                    h.update(repr(tuple(row)).encode())
                    h.update(b"\x1e")
        return h.hexdigest()[:32]
    finally:
        engine.dispose()
