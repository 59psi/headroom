"""I/O models for the `/api/admin` routes.

Mirrors `routes/admin/` — these were previously declared inline in the route
module, which put half the admin schemas here and half there.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from headroom.schemas.common import Colorway, Money, api_key_text, clean_text
from headroom.schemas.hat import AnalysisStage, AnalysisStatus
from headroom.services import backup_service, naming


class RecentError(BaseModel):
    hat_id: int
    display_id: str | None
    analysis_error: str | None
    analyzed_at: datetime | None
    photo_path: str | None
    #: The 320 px WebP. The card shows a small tile per failure, and without
    #: this it loaded each full-size cutout to draw it — the cost the
    #: thumbnail exists to avoid everywhere else a hat is a tile.
    thumb_path: str | None = None


class BackupInfo(BaseModel):
    filename: str
    size_bytes: int
    created_at: datetime


class BackupHealthRead(BaseModel):
    """Whether the scheduler is working — which the file list cannot answer.

    A scheduler that died weeks ago and one that ran minutes ago produce an
    identical inventory; the newest file is the last success in both cases.
    """

    enabled: bool
    running: bool
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None

    last_success_derived: bool = False
    """True when `last_success_at` came from a file's mtime, not a recorded run.

    The health record is process-local and a restart clears it — and on a Pi
    with a restart policy, restarts are routine. Rather than report `null` and
    let it read as "never succeeded", the newest backup's mtime stands in, and
    this says which of the two you are looking at. Derived means a backup was
    written; it does NOT mean the scheduler is still alive to write another,
    which is what `running` is for.
    """

    last_error: str | None = None

    last_skip_reason: str | None = None
    """Why the last cycle wrote nothing, when that was the right answer.

    Backups are only written when the data has actually changed, so on a quiet
    collection the newest tarball can be legitimately old. Without this the UI
    could only show a stale timestamp and let the reader guess whether the
    scheduler had died.
    """

    consecutive_failures: int = 0


class BackupUploadProvider(BaseModel):
    """One transport, described well enough for the card to render it.

    The setup steps travel with the provider rather than living in the
    frontend, because they are facts about what the SERVER will run — the
    binary it needs, whether a secret comes from the host environment — and a
    second copy in TypeScript is a second thing to keep in step.
    """

    name: str
    label: str
    #: Shape of a valid destination, e.g. `user@host::module/path`.
    destination_hint: str
    example: str
    #: Host-side work the operator still has to do. "Configured" and "working"
    #: are different states, and everything between them is on this list.
    setup: list[str] = []
    #: Env var carrying the transport's secret, where it takes one. Named, not
    #: read: the value never leaves the host.
    secret_env: str | None = None
    binary: str
    binary_available: bool = False


class BackupUploadStatus(BaseModel):
    """Whether the off-box copy is configured, and whether it is working.

    Separate from `BackupHealthRead` because the two fail independently: a
    local backup can succeed every night while the upload has been failing for
    a month, and only the second means the archive exists nowhere but the SD
    card it is protecting against.
    """

    configured: bool
    provider: str | None = None
    destination: str | None = None
    #: True when the command comes from `HEADROOM_BACKUP_UPLOAD_CMD`. That
    #: variable wins over the stored setting and cannot be changed from here —
    #: it is settable only with host access, which is a privilege boundary the
    #: web UI must not be able to cross.
    from_environment: bool = False
    available_providers: list[BackupUploadProvider] = []
    #: Whether the CONFIGURED provider's binary exists in this container. None
    #: when nothing is configured. Published because none of these binaries are
    #: in the base image, and a missing one fails every unattended upload while
    #: the card would otherwise still read "configured".
    binary_available: bool | None = None
    #: These four survive a restart (persisted beside the backups). They answer
    #: "does a copy of my data exist off this card, and how old is it" — a fact
    #: about the world, not about this process. None here means genuinely never,
    #: not merely "not since the last restart".
    last_upload_at: datetime | None = None
    last_upload_ok: bool | None = None
    last_upload_error: str | None = None
    #: The archive the last attempt shipped. "It ran" is not actionable; the
    #: file and the timestamp are.
    last_upload_name: str | None = None
    upload_successes: int = 0
    upload_failures: int = 0


#: The upload transports this app knows, as a closed vocabulary — generated
#: from `backup_service.UPLOAD_PROVIDERS`, the one registry, so adding a
#: provider there is the whole change. Published as an enum in the OpenAPI
#: document, and an unknown name is refused at the schema like any other enum.
BackupProviderName = StrEnum(
    "BackupProviderName", {name: name for name in sorted(backup_service.UPLOAD_PROVIDERS)}
)


class BackupUploadUpdate(BaseModel):
    provider: BackupProviderName
    destination: str = Field(min_length=1, max_length=200)


class BackupUploadTestResult(BaseModel):
    ok: bool
    detail: str


class RestorePointKind(StrEnum):
    """What a file in `backups/` is — decided by the server, from its name."""

    #: A `headroom-backup-*.tar.gz`: the database, and usually the photos.
    archive = "archive"
    #: A one-file copy taken before an upgrade migrated the database.
    pre_upgrade = "pre_upgrade"
    #: A one-file copy of a collection an import replaced — its undo.
    pre_import = "pre_import"
    #: Any other one-file database copy someone left in `backups/`.
    snapshot = "snapshot"


class RestorePointRead(BaseModel):
    """A file in `backups/` a database import can start from."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    kind: RestorePointKind
    size_bytes: int
    created_at: datetime


class RestorePointStage(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ImportSourceKind(StrEnum):
    archive = "archive"
    database = "database"


class DatabaseImportPreview(BaseModel):
    """A staged import: what it holds, and what it would replace."""

    model_config = ConfigDict(from_attributes=True)

    token: str
    source: str
    from_server: bool
    kind: ImportSourceKind
    version: str | None
    hats: int
    disposed_hats: int
    cases: int
    rooms: int
    purchases: int
    wear_logs: int
    newest_change_at: datetime | None
    photos_included: int
    #: Hats whose photo is in neither the archive nor this server's uploads.
    photos_missing: int
    degraded: bool
    current_hats: int
    #: This install's account (and sign-in) survives the import.
    keeps_account: bool


class DatabaseImportResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    hats: int
    photos_restored: int
    #: The `pre-import-*.db` copy of what was replaced — itself a restore point.
    snapshot: str
    keeps_account: bool


class ActivityRow(BaseModel):
    id: int
    occurred_at: datetime
    kind: str
    entity_type: str
    entity_id: int | None
    summary: str
    details: str | None


class EbayCredsStatus(BaseModel):
    configured: bool
    app_id_masked: str | None = None
    # Read back as stored — a value saved before the vocabulary below existed
    # must still render rather than 500 the card.
    marketplace: str = "EBAY_US"
    detected_env: Literal["production", "sandbox", "unknown"] | None = None


class EbayMarketplace(StrEnum):
    """The marketplace ids eBay's REST APIs accept (`X-EBAY-C-MARKETPLACE-ID`),
    per eBay's developer guide. A free `str` stored `<b>NOPE</b>` as a
    marketplace and sent it on every Browse call."""

    EBAY_US = "EBAY_US"
    EBAY_AT = "EBAY_AT"
    EBAY_AU = "EBAY_AU"
    EBAY_BE = "EBAY_BE"
    EBAY_CA = "EBAY_CA"
    EBAY_CH = "EBAY_CH"
    EBAY_DE = "EBAY_DE"
    EBAY_ES = "EBAY_ES"
    EBAY_FR = "EBAY_FR"
    EBAY_GB = "EBAY_GB"
    EBAY_HK = "EBAY_HK"
    EBAY_IE = "EBAY_IE"
    EBAY_IT = "EBAY_IT"
    EBAY_MY = "EBAY_MY"
    EBAY_NL = "EBAY_NL"
    EBAY_PH = "EBAY_PH"
    EBAY_PL = "EBAY_PL"
    EBAY_SG = "EBAY_SG"
    EBAY_TW = "EBAY_TW"
    EBAY_MOTORS_US = "EBAY_MOTORS_US"


def _unwrap_pasted(value: object) -> object:
    """Strip whitespace AND any quotes copied along with a pasted value.

    Very common when pasting from a code snippet or env-var docs. Repeated
    until nothing changes, because the two nest: `' KEY '` is quotes around
    spaces, and stripping them in one fixed order left `"    "` behind as a
    four-character credential that read back as configured. Here rather than
    in the route, so the length check below runs on what is actually stored.
    """
    if not isinstance(value, str):
        return value
    previous = None
    while previous != value:
        previous = value
        value = value.strip().strip("'\"`")
    return value


class EbayCredsUpdate(BaseModel):
    # Unwrapped of pasted quotes, then held to the same header-safe rule as
    # every other key (`common.header_safe_key`): both halves travel in the
    # OAuth request's Basic authorization header.
    app_id: api_key_text(4, 120, unwrap=_unwrap_pasted)
    cert_id: api_key_text(4, 200, unwrap=_unwrap_pasted)
    marketplace: EbayMarketplace = EbayMarketplace.EBAY_US

    @field_validator("marketplace", mode="before")
    @classmethod
    def _marketplace_is_an_id(cls, v: object) -> object:
        # Trim and upper-case: `ebay_us ` is the same marketplace as EBAY_US.
        # Blank is "not stated", as a blank is everywhere else on the wire, and
        # takes the default — what the route's `.strip() or "EBAY_US"` did
        # before the enum, so a client sending "" keeps getting EBAY_US rather
        # than a new 422.
        if isinstance(v, str):
            return v.strip().upper() or EbayMarketplace.EBAY_US
        return v


#: One order line may stand for this many units. A hat is one unit and the
#: importer writes one row per unit, so the cap is really a cap on how many
#: rows one line can create — and a preview builds a transient row per unit
#: too. The body used to be `list[dict]`, unvalidated: `quantity: 1e9` on a
#: DRY RUN allocated 15 GB before it was killed, `quantity: 100000` wrote
#: 100,000 rows, and one hallucinated digit in the assistant-produced JSON the
#: card asks the owner to paste was enough. Nobody buys twenty of one hat on
#: one line; twenty is generous.
MAX_UNITS_PER_LINE = 20

#: Lines per import. Years of order history came to 294 lines on the real
#: collection; the matcher is quadratic in purchases × hats.
MAX_IMPORT_LINES = 500


class PurchaseLine(BaseModel):
    """One order line, as the email-import prompt promises it.

    Every field here is one the importer reads — `tests/test_purchase_prompt_
    parity.py` checks the prompt against THIS model. Unknown keys are ignored
    rather than refused, because the assistant producing the JSON is allowed
    to be chatty; what it must not be is wrong about a field it does name.

    `price` used to be stored verbatim: `"abc"` passed the preview (which
    counted it as importable) and 500'd the real import at commit with the
    whole batch rolled back, and a negative price wrote a negative cost basis
    onto the matched hat — `PAID $-5`, `$-5.00/wear`. `order_date` used to be
    silently dropped to NULL when unparseable; a bad date is now the caller's
    422, naming the line.

    `price` is the shared `Money`, not a local restatement of it: the copy
    here had drifted (no upper bound), and a `1e308` line wrote `$1e+308` onto
    the matched hat as its cost basis. The text fields are cleaned and capped
    at the `purchases` columns like every other name on the wire — the title
    and colorway reach the hat and the purchases list verbatim.
    """

    model_config = ConfigDict(extra="ignore")

    #: Blank is kept as "" rather than refused: a line with no title is one the
    #: preview reports as unusable, not a reason to reject the whole file.
    item_title: clean_text(200) = ""
    colorway: Colorway = None
    #: The line's own spelling ("X-Large", "Small/Medium"); normalized to the
    #: hat vocabulary before it is stored, so capped looser than the column.
    size: clean_text(40) = None
    quantity: int = Field(1, ge=1, le=MAX_UNITS_PER_LINE)
    price: Money | None = None
    order_ref: clean_text(80) = None
    order_date: datetime | None = None
    source: clean_text(20) = None
    raw: clean_text(4000, multiline=True) = None

    @field_validator("item_title", mode="after")
    @classmethod
    def _blank_title_is_empty(cls, v: str | None) -> str:
        return v or ""

    @field_validator("order_ref", mode="after")
    @classmethod
    def _order_number_without_its_hash(cls, v: str | None) -> str | None:
        """`#1294073` and `1294073` are one order. The re-import dedupe keys
        on the order number, and the two spellings made the owner's whole
        history look new: a second export printing the `#` would have added
        all 341 units again on top of the 294 already there."""
        return v.lstrip("#").strip() or None if v else v

    @model_validator(mode="after")
    def _one_size_split_at_its_last_slash(self) -> Self:
        """"Black / O/S" exported as colorway "Black / O" + size "S" is put
        back together here, before the dedupe key or the matcher reads either
        (`naming.rejoin_one_size`) — "S" would otherwise mean Small."""
        self.colorway, self.size = naming.rejoin_one_size(self.colorway, self.size)
        return self


class PurchaseImport(BaseModel):
    items: list[PurchaseLine] = Field(max_length=MAX_IMPORT_LINES)


class PendingHat(BaseModel):
    """One hat waiting on analysis, enough to render a row."""

    id: int
    display_id: str | None = None
    label: str | None = None
    photo_path: str | None = None
    # Set only while a hat is actually being worked on, which is what separates
    # the one in progress from the ones merely queued behind it.
    stage: AnalysisStage | None = None


class AnalysisJobStatus(StrEnum):
    """`analysis_job_service.RUNNING` / `DONE` — held equal by
    `tests/test_wire_vocabulary.py`."""

    running = "running"
    done = "done"


class AnalysisJobRead(BaseModel):
    """A bulk re-analysis run. `done`/`failed` are derived, not stored."""

    id: int
    total: int
    done: int
    failed: int
    status: AnalysisJobStatus
    started_at: datetime
    finished_at: datetime | None = None


class AnalysisJobHat(BaseModel):
    """What one run did to one hat — the row behind a run's log view."""

    id: int
    display_id: str | None = None
    label: str | None = None
    photo_path: str | None = None
    analysis_status: AnalysisStatus | None = None
    #: The failure text, verbatim and untruncated. The failures CARD groups on a
    #: cleaned key so one problem reads as one; here the point is the opposite —
    #: this is the log for a single hat, so the whole string is what you came for.
    analysis_error: str | None = None
    analyzed_at: datetime | None = None


class AnalysisJobDetail(AnalysisJobRead):
    """A run plus what happened to each hat in it.

    There is no separate log store: a run's record IS the hats it tagged, which
    is the same reason `AnalysisJob` keeps no counters. So this reads them back.

    `still_tagged` exists because `hats.analysis_job_id` is one column and every
    new run overwrites it — a hat belongs to the LATEST run that covered it, so
    an older run's rows drain away as newer runs claim them. Without this number
    a run whose hats had all been re-analyzed since would render an empty list
    and read as a run that did nothing, which is the opposite of the truth.
    """

    #: Hats still attributed to this run — a COUNT, never `len(hats)`, which is
    #: capped at `hat_service.JOB_HAT_LIMIT`.
    still_tagged: int
    #: How many of those carry a failure. Also a COUNT.
    failed_count: int
    #: Failures first; capped.
    hats: list[AnalysisJobHat] = []


class AnalysisQueueStatus(BaseModel):
    """`queued` is the in-memory depth, `pending_count` what the DB says.

    They differ on purpose: the DB number survives a restart, so a non-empty
    `pending_count` alongside `worker_alive: false` is the signal that nothing
    is draining the queue.
    """

    worker_alive: bool
    queued: int
    pending_count: int
    pending: list[PendingHat] = []
    # The run in flight, if any, and a short history — enough to answer "did
    # the last one finish, and did anything fail?"
    current_job: AnalysisJobRead | None = None
    recent_jobs: list[AnalysisJobRead] = []


class ReanalyzeAllResult(BaseModel):
    queued: int
    worker_alive: bool
    job: AnalysisJobRead | None = None


class SuspectReason(StrEnum):
    """The rule that rules a hat out for a receipt (`purchase_service._veto`)."""

    #: The receipt's model is not this hat's.
    model = "model"
    #: The receipt is dated after the hat was already in the collection.
    date = "date"
    #: The hat's construction (Hydro, Thermal…) contradicts the title's.
    construction = "construction"
    #: The hat names a series the receipt never mentions.
    series = "series"
    #: Both state a colorway and they differ (and no own price vouches).
    colorway = "colorway"
    #: Both state a size and they differ.
    size = "size"


class LinkedHat(BaseModel):
    """The hat a purchase is linked to, as the review list shows it: enough to
    put its photo and its own record beside the receipt."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    display_id: str | None = None
    model_name: str | None = None
    artist_series: str | None = None
    colorway: str | None = None
    #: With construction, what a size or construction `suspect_reason`
    #: compares — so the page can name both values.
    size: str | None = None
    construction: str | None = None
    #: When the hat was added — what a `date` suspect_reason compares the
    #: receipt's order date against.
    created_at: datetime | None = None
    photo_path: str | None = None
    thumb_path: str | None = None


class PurchaseRead(BaseModel):
    """A purchase-history line item.

    Was a hand-built dict in the route, so the one endpoint carrying prices had
    no declared shape.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_ref: str | None = None
    order_date: datetime | None = None
    item_title: str
    model_name: str | None = None
    colorway: str | None = None
    size: str | None = None
    price: float | None = None
    quantity: int | None = None
    hat_id: int | None = None
    source: str | None = None
    #: When the owner vouched for the link (made it, or kept it in review).
    link_confirmed_at: datetime | None = None
    #: The linked hat (`Purchase.hat`, loaded with the row).
    hat: LinkedHat | None = None
    #: A matcher-made link its corrected rules reject (`purchase_service.
    #: suspect_reason`) — listed for review. Set by the routes.
    suspect: bool = False
    #: Which rule rejects it, so the page can say why instead of guessing.
    suspect_reason: SuspectReason | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def accessory(self) -> bool:
        """A travel case, gift card or other non-hat line (`naming.is_accessory`)
        — never matched to a hat, so the card lists them apart rather than as
        "unmatched"."""
        return naming.is_accessory(self.item_title)


class MatchAgreement(StrEnum):
    """A field a purchase and a hat visibly agree on — a pick-list row's "why".

    A pick-list row says, about one candidate pairing: `fits` (the matcher's
    own rules accept it), `score` (its score when they do, a looser
    resemblance when they do not — ranked after every fitting row) and
    `agrees` (these)."""

    model = "model"
    series = "series"
    colorway = "colorway"
    size = "size"
    price = "price"


class HatOption(BaseModel):
    """One hat a purchase could be linked to."""

    hat_id: int
    display_id: str | None = None
    model_name: str | None = None
    artist_series: str | None = None
    colorway: str | None = None
    size: str | None = None
    construction: str | None = None
    photo_path: str | None = None
    thumb_path: str | None = None
    purchase_price: float | None = None
    #: The purchase this hat is already linked to, if any (possibly this one).
    linked_purchase_id: int | None = None
    fits: bool
    score: int
    agrees: list[MatchAgreement]


class HatsForPurchase(BaseModel):
    purchase: PurchaseRead
    options: list[HatOption]


class PurchaseOption(PurchaseRead):
    """One purchase a hat could be linked to."""

    #: Set when this purchase is linked to ANOTHER hat; linking moves it.
    linked_hat_id: int | None = None
    linked_hat_display_id: str | None = None
    fits: bool
    score: int
    agrees: list[MatchAgreement]


class PurchasesForHat(BaseModel):
    linked: list[PurchaseRead]
    options: list[PurchaseOption]
    #: The one free receipt the hat page offers to link with a tap — it fits
    #: AND agrees on colorway by name (`purchase_service._suggestion`). None
    #: when the hat is linked, nothing qualifies, or the best are a real tie.
    suggested_purchase_id: int | None = None


class PurchaseLink(BaseModel):
    hat_id: int
    #: Unlink the purchase already on that hat first. Without it, a hat that
    #: holds one is a 409 — never a silent takeover.
    replace: bool = False
    #: Put the receipt's colorway on the hat even though it already has one
    #: (usually a guess read off the photo). Undone by an unlink.
    receipt_colorway: bool = False


class PurchaseLinkResult(BaseModel):
    hat_id: int
    #: The hat fields this link filled in (only empty ones are ever written).
    wrote: list[str]
    moved_from_hat_id: int | None = None
    replaced_purchase_id: int | None = None


class SweepProgressRead(BaseModel):
    """How far along a long in-process sweep is, right now.

    Shared by re-pricing and the colorway harvest because they pose the same
    question and a second copy of the shape is a second thing to keep in step.
    `pct` is computed server-side so the two cards that render it cannot
    disagree about how it rounds.
    """

    running: bool = False
    done: int = 0
    total: int = 0
    #: What it is working on this instant. "37 of 235" says it is alive;
    #: naming the item says it is not wedged on one.
    label: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    #: Survives `running` going false — the point is to still be readable
    #: after the thing has stopped.
    error: str | None = None
    pct: int = 0


class CatalogStatus(BaseModel):
    """The catalog's real size, for the Settings card."""

    entries: int
    models: int
    colorways: int
    #: A timestamp, published as one — it was a `str`, so the OpenAPI document
    #: could not say what shape of string to expect.
    last_harvest: datetime | None
    #: The harvest returns 202 and runs in the background, so without this the
    #: card cannot tell a running sweep from a button that did nothing.
    progress: SweepProgressRead = SweepProgressRead()
    #: Claimed OR running. `progress.running` alone is not enough: the slot is
    #: claimed in the request and `begin()` is called inside the task, so a
    #: card watching only progress re-enables the button during the gap and
    #: the next press is refused for reasons it never showed.
    in_flight: bool = False
    #: Categories the last harvest could not read. Empty is good news only
    #: when `entries` is not zero; a harvest that lost every category used
    #: to report success with nothing to show for it.
    failed_categories: list[str] = []


class CatalogRefreshStarted(BaseModel):
    """202 body for the colorway harvest.

    The harvest walks up to 9 categories x 50 pages of an external API, which
    is minutes of sequential round-trips. It used to run inside the request, so
    the browser sat on an open connection long enough to hit any proxy timeout
    in front of it and the work was invisible while it ran. It now runs as a
    background task and this says so.
    """

    started: bool = True
    #: A harvest was already queued or running, so this press started nothing.
    #: Separate from `started` because "not started" has two meanings and the
    #: card has to tell them apart — the same pair `RepricingSweepStarted`
    #: carries, on the endpoint this one was modeled on but did not copy.
    already_running: bool = False
    detail: str = "Catalog refresh running in the background — check back shortly."


class ConstructionAuditRow(BaseModel):
    """One construction value on record, and what depends on it."""

    construction: str
    hat_count: int
    #: Hats whose retail price came from the price table — i.e. derived from
    #: this construction rather than checked by a person.
    priced_from_table: int


class ConstructionClearResult(BaseModel):
    """What reassigning a construction did, or would do under `dry_run`."""

    construction: str
    #: What the matched hats become. None clears the field.
    to: str | None = None
    dry_run: bool
    hats_cleared: int
    #: Skipped because the audit log proves the owner typed this value.
    owner_set_skipped: int = 0
    model_names_corrected: int
    prices_cleared: int
    manual_prices_kept: int
    samples: list[str]


class FrozenPriceRow(BaseModel):
    """One hat whose price analysis can no longer touch."""

    hat_id: int
    display_id: str | None = None
    model_name: str | None = None
    resale_price: float | None = None
    estimated_new_price: float | None = None
    #: The hat carries marketplace provenance (a listing URL or a checked-at
    #: timestamp), so it WAS priced by the feed before something marked it
    #: manual. A hint that this one is the pre-2.57.0 bug rather than a person.
    was_market_priced: bool = False


class PriceReleaseResult(BaseModel):
    """What releasing frozen prices did, or would do under `dry_run`."""

    dry_run: bool
    released: int
    hats: list[FrozenPriceRow] = []


class AnalysisFailureGroup(BaseModel):
    """One distinct analysis failure, and how many hats it hit.

    Grouped rather than listed per hat: 235 hats failing for one reason is one
    problem, and a flat list of 235 identical rows hides that it is one.
    """

    #: The failure, trimmed to the part that identifies it.
    reason: str
    hat_count: int
    #: How many of those a retry can actually re-queue — what the Retry button
    #: will do. Lower than `hat_count` when a hat in the group has no photo to
    #: re-analyze, which is its own failure ("Photo missing before analysis
    #: could run.") and is worth showing precisely because it cannot be retried.
    retryable_count: int = 0
    #: Why the rest of the group cannot be retried, for the card to SAY rather
    #: than show a dead button: `no_photo` (nothing on disk to analyze — only
    #: a new photo helps) or `no_api_key` (it failed for want of a Claude key,
    #: and there still is none — the card's one "Add a key" nudge). The service
    #: always computed it; without the field pydantic dropped it on the way out.
    unretryable_reason: Literal["no_photo", "no_api_key"] | None = None
    #: A few hat ids, so you can open one and see it for yourself.
    sample_hat_ids: list[int] = []
    #: Most recent time a hat hit this.
    last_seen: datetime | None = None
    #: True when the text looks like an Anthropic billing/quota refusal — the
    #: one failure that looks like a broken key but is not.
    is_billing: bool = False


class RepricingStatus(BaseModel):
    """Is the re-pricer alive, and what did its last sweep manage?

    Process-local, unlike the backup UPLOAD record — and correctly so. The
    durable answer already lives in the data: `Hat.resale_checked_at` is a
    per-hat timestamp, so how stale the prices are is readable from the hats
    themselves whatever this process remembers.
    """

    enabled: bool
    interval_hours: float
    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    #: Hats the last sweep could not consult the marketplace about — the
    #: difference between a flat market and a dead one. Non-zero alongside a
    #: success is a partial outage.
    last_unreachable: int = 0
    #: Hats whose price actually CHANGED, not hats visited — a sweep that
    #: checks 234 and moves none is a working sweep, and reporting 234 would
    #: make a dead market look like busy work.
    last_repriced: int = 0
    last_considered: int = 0
    #: Live state of the sweep in flight. Distinct from the fields above, which
    #: describe the last one that FINISHED — a scheduled sweep starts at boot
    #: and runs for minutes, and without this the card cannot show it happening.
    progress: SweepProgressRead = SweepProgressRead()


class UnclaimedFromPurchases(BaseModel):
    """What re-running matching would fill in from orders already imported.

    Matching runs at the end of an import and nowhere else, so a better matcher
    — or a re-analysis that finally gives a hat a `model_name` — creates pairs
    nothing ever looks at again. Measured on the real collection: 17 colorways
    and 16 prices sat unclaimed while the app told the owner a colorway was
    something only they could supply.
    """

    #: Hats that would gain a colorway. The whole set, never a sample — a low
    #: number here reads as "nothing to do".
    colorways: int = 0
    #: Hats that would gain a purchase price. Applying does both.
    prices: int = 0
    #: How many of the colorway fills the matcher itself flagged as tied.
    #: Reported rather than hidden: still better than a line median, but the
    #: owner should know which were a coin toss between equal candidates.
    ambiguous: int = 0


class SharedPriceHat(BaseModel):
    """One hat inside a shared-price group.

    One object rather than parallel id/label lists on the group: a hat with no
    case has no `display_id`, so the two lists fell out of step and the card
    drew one hat's shelf label on another hat's link.
    """

    hat_id: int
    display_id: str | None = None
    #: False is the actionable state — no colorway means no product can be
    #: named for this hat. The owner is one source; already-imported orders are
    #: the other (`UnclaimedFromPurchases` below), which is why the card offers
    #: a re-match before asking anyone to type anything.
    has_colorway: bool


class SharedPriceGroup(BaseModel):
    """One resale price, and every hat carrying it.

    The reported complaint was that values "are all very wrong" — they were not
    individually implausible, they were IDENTICAL, and nothing in the app said
    so. Each hat's page showed its own figure with its own source sentence;
    only a query over the whole collection revealed that 54 shared one.
    """

    resale_price: float
    #: A representative sentence, verbatim, as shown on these hats' pages.
    #: Members are grouped on a cleaned form of it that neutralizes the live
    #: listing count, so another member may quote a different count.
    source: str | None = None
    hat_count: int
    #: Hats missing a colorway come first — the sample the card shows should be
    #: the rows worth opening.
    hats: list[SharedPriceHat] = []
    #: How many carry no colorway — the actionable half. A missing colorway is
    #: what prevents naming a product. Not owner-only: `unclaimed_from_purchases`
    #: measured 17 colorways sitting in already-imported orders on the live
    #: collection, so the card offers that re-match first.
    missing_colorway: int = 0


class RepricingRunResult(BaseModel):
    repriced: int
    considered: int
    #: Hats still eligible for a sweep. A manual run is bounded, so without
    #: this the card cannot say whether pressing the button again would do
    #: anything — and "50 of 234" reads like a failure rather than a page.
    remaining: int = 0


class RepricingSweepStarted(BaseModel):
    """Answer to "re-price everything": did a sweep start, or was one running?

    Two booleans rather than one, because "not started" has two meanings and
    the card says different things for each — a sweep already in flight is the
    normal case when someone presses twice, and is not a failure.
    """

    started: bool
    already_running: bool = False


class WorkerConfig(BaseModel):
    expected: bool
    alive: bool
    queued: int | None = None


class WorkersConfig(BaseModel):
    import_: WorkerConfig = Field(alias="import")
    analysis: WorkerConfig

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class BackupsConfig(BaseModel):
    enabled: bool
    interval_hours: float
    keep: int
    off_box_upload_configured: bool


class LimitsConfig(BaseModel):
    max_body_bytes: int
    disk_min_free_mb: int
    disk_warn_pct: float


class StorageConfig(BaseModel):
    upload_dir: str
    free_bytes: int | None
    total_bytes: int | None
    free_pct: float | None
    low: bool


class EffectiveConfig(BaseModel):
    """`GET /api/admin/config` — the runtime toggles as the code will read them.

    Declared, like every other response in this app: it was a hand-built dict,
    so the one endpoint that exists to show an operator the truth had no stated
    shape and no client could be typed against it.
    """

    workers: WorkersConfig
    backups: BackupsConfig
    limits: LimitsConfig
    storage: StorageConfig
    model: str
    model_source: str


class CountRead(BaseModel):
    """A bare count — the nav badge and the activity-log header read these."""

    count: int


class TaskHealthRead(BaseModel):
    """`services/task_health.TaskHealth.snapshot()` — the prune's health record."""

    name: str
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    last_result: int | None


class RetentionStatus(BaseModel):
    retention_days: int
    health: TaskHealthRead


class EbayTestResult(BaseModel):
    ok: bool
    stage: str
    detail: str


class MatchProposal(BaseModel):
    """One proposed purchase → hat link.

    Both the matcher and the import PREVIEW build this through the one
    `purchase_service._proposal`, so every row carries `size` and
    `sets_colorway`. What still differs is provenance: the matcher names the
    purchase row (`purchase_id`), the preview scores transient rows with no id
    and says which half of the click each row is (`already_on_record`).
    """

    purchase_id: int | None = None
    item_title: str
    order_ref: str | None
    price: float | None
    size: str | None
    hat_id: int
    hat_display_id: str | None
    score: int
    matched_on: list[str]
    ambiguous: bool
    tied_hat_ids: list[int]
    sets_price: bool
    sets_colorway: bool
    already_on_record: bool | None = None


class MatchResult(BaseModel):
    """`match_purchases_to_hats`: what was linked, or would be (`dry_run`)."""

    dry_run: bool = False
    matched: int
    unmatched: int
    #: Linked although tied — only ever between hats identical on record.
    ambiguous: int
    #: Tied between hats that DIFFER, so left unlinked for the owner to pick.
    needs_choice: int = 0
    proposals: list[MatchProposal] = []


class ImportResult(BaseModel):
    """The write path of `POST /api/admin/purchases/import`: rows imported plus
    the matching run that follows — the one response in this app that reports
    prices having been written onto hats. It was `{**result, **match}` in the
    route, with no declared shape."""

    imported: int
    skipped: int
    matched: int
    unmatched: int
    ambiguous: int
    #: See `MatchResult.needs_choice`.
    needs_choice: int = 0


class ImportPreview(BaseModel):
    """`?dry_run=true`: what the click WOULD do, file lines and backlog apart."""

    dry_run: bool = True
    would_import: int
    duplicates: int
    unusable: int
    likely_accessories: int
    would_match: int
    would_not_match: int
    would_match_backlog: int
    would_match_total: int
    ambiguous: int
    #: See `MatchResult.needs_choice`.
    needs_choice: int = 0
    proposals: list[MatchProposal] = []


class UnmatchOneResult(BaseModel):
    unmatched: int
    hat_id: int | None
    cleared: list[str]


class UnmatchAllResult(BaseModel):
    unmatched: int
    fields_cleared: int


# ---- model check ------------------------------------------------------------ #


class ModelCheckState(StrEnum):
    """Where a model check run stands. `interrupted` is reported, never
    stored: a row still 'running' that no live process owns (the app
    restarted mid-run) — see `model_check.state_of`."""

    running = "running"
    done = "done"
    failed = "failed"
    interrupted = "interrupted"


class ModelCheckStart(BaseModel):
    #: The same id shape the model setting accepts — a dated snapshot or a
    #: model newer than this build's catalog is allowed.
    model_id: str = Field(min_length=3, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
    sample_size: int


class ModelCheckStarted(BaseModel):
    run_id: int
    #: The run's real size: the sample asked for, or every eligible hat when
    #: there are fewer.
    sample_size: int


class ModelCheckHat(BaseModel):
    """One hat of a run: what its confirmed receipt says, what the model said."""

    hat_id: int
    purchase_id: int
    thumb_path: str | None = None
    receipt_title: str
    receipt_model: str | None = None
    receipt_colorway: str | None = None
    #: The model's answer, cleaned exactly as the pipeline would store it.
    answer_model: str | None = None
    answer_colorway: str | None = None
    #: The matcher's model rule (`purchase_service.model_agrees`).
    model_right: bool | None = None
    #: Same name by `naming.name_key`; None when the model named no colorway.
    colorway_right: bool | None = None
    seconds: float | None = None
    #: US dollars at `prices_as_of` list prices; None for a model with none.
    cost: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    error: str | None = None


class ModelCheckRunRead(BaseModel):
    id: int
    model_id: str
    #: The catalog's name for it, else the id.
    model_name: str
    status: ModelCheckState
    started_at: datetime
    finished_at: datetime | None = None
    sample_size: int
    #: Hats tried so far, failures included.
    done: int
    errors: int
    model_right: int
    colorway_right: int
    #: Hats the model named any colorway for — right or wrong.
    colorway_named: int
    avg_seconds: float | None = None
    cost_total: float | None = None
    cost_per_hat: float | None = None
    error: str | None = None


class ModelCheckRunDetail(ModelCheckRunRead):
    hats: list[ModelCheckHat]


class ModelCheckStatus(BaseModel):
    running: bool
    #: Hats with an owner-confirmed receipt that a run can be scored on.
    eligible: int
    sample_sizes: list[int]
    prices_as_of: str
    runs: list[ModelCheckRunRead]
