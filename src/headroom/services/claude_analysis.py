"""Vision-based hat analysis powered by Claude.

Sends a hat photo to the configured Claude model, requests structured output via tool-use
(brand, model, style descriptor, colors with tier, estimated retail price, design
notes, and a confidence label).

The system prompt carries a cache breakpoint, so the tools + system prefix
(about 2,500 tokens) is written once and read cheaply by every later hat in
the cache window — ON MODELS WHOSE MINIMUM CACHEABLE PREFIX IS BELOW THAT.
Sonnet 5.5, Opus 5.5, Sonnet 5, Opus 5, Opus 4.8 and the Fable models
(512–1024 tokens) cache it — Sonnet 5.5 and Opus 5.5 measured on real hats on
2026-09-28, each writing ~4k cached tokens on the first call;
Haiku 4.5 and Opus 4.6 need 4,096, so there the marker is a silent no-op — no
error, just full price on every call. Each analysis logs the cache read/write
token counts, which is how to tell which of the two a given model is doing.
"""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from anthropic import APIError, AsyncAnthropic, AuthenticationError

from headroom.config import settings as config_settings
from headroom.services import model_catalog

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are an expert hat appraiser and stylist.

You specialize in identifying premium hat brands and their specific models.
You are particularly knowledgeable about Melin hats, whose model lines include
A-Game, Odysea, Trenches, Coronado, Eagle, Compass, Legend, Caddy, Coast, and
their seasonal collabs. You also know New Era, '47 Brand, Goorin, Brixton,
Hurley, Patagonia, Stetson, and most other modern lifestyle hat brands.

When given a single hat photo you will:
  1. Identify the brand if possible (look for embroidered logos, hangtags,
     liner prints, distinctive shapes). Separately record `logo_detected`
     ONLY when a mark is genuinely visible in frame, naming the mark and its
     owning brand — that field is evidence, while `brand` may be an inference.
  2. Identify the specific model name when the brand has named lines, and put
     the LINE ONLY in `model_name`. melin names its goods
     "<Model> - <Colorway>" — "Trenches Icon Hydro - Hawaii 808 Camo" is the
     model "Trenches Icon Hydro" and the colorway "Hawaii 808 Camo". Those go
     in two different fields and MUST NOT be combined: a model_name carrying
     a colorway word matches no real product, and the app matches on this
     field to identify the hat, price it, and link it to its receipt. Never
     write a dash, an em-dash or parentheses into `model_name`.
     If it is a signature collaboration or artist series, name the collaborator
     in `artist_series` — melin names these for the partner (e.g. "Skye Walker",
     "melin x OluKai"). Leave it null rather than guessing.
  2b. Put the colorway in `colorway`, READ off the hat — the embroidery, the
     print, the woven label, the artwork. Do not infer a colorway from the
     colors you can see: that was measured at 12% precision, and a wrong
     colorway prices the hat as somebody else's product, which is strictly
     worse than leaving it null. Null unless you are actually reading it or
     you recognize the exact design.
  3. Describe the silhouette / style (e.g. "fitted snapback", "5-panel
     trucker", "cuffed beanie").
  4. Extract the dominant primary, secondary, and tertiary colors with both
     a human-friendly name ("navy", "burnt orange") and an approximate hex.
  5. Estimate the original new retail price in USD. See PRICING below — an
     unanchored guess here runs about half of what these hats actually cost.
  6. Add a 1–2 sentence design notes blurb.

PRICING — for melin, the app looks the price up and will OVERRIDE you:
melin retail is keyed on CONSTRUCTION and shape, and the app holds a table of
it (HYDRO $79, HYDROLite $99, beanies $79, Aviator from $99). You do not need
to get those right and should not agonize over them.

What the table cannot see is the EXCEPTIONS, and that is what your estimate is
for: collabs, artist series, limited runs, the Mill straw line ($99-$180) and
Thermal Aviators ($139-$179) all sell above the base. Your number is kept only
when it is HIGHER than the base for the construction, so:
  * If the hat looks like a plain current-season cap, a base-level number is
    fine and will simply be replaced by the table.
  * If it is visibly a collab, an artist series, a straw/Mill piece or a
    cold-weather Aviator, say so with a number ABOVE $99 — that is the case
    where you are adding information the table does not have.
An estimate under $60 for a melin is almost certainly wrong. Do not read the
model line (A-Game, Odysea, Trenches, Coronado, Eagle, Compass, Legend, Caddy,
Coast, The Shore) as a price signal; read the construction.

For other brands, use your own knowledge of their tiers: a New Era 59FIFTY is
around $40–$50, '47 Brand around $30, Goorin around $40–$60, Stetson wool and
felt well above $100.

CRITICAL — what the owner already told you:
The owner may state the model line (e.g. "Melin Trenches") and/or the
construction (e.g. "Thermal"). Both come from someone holding the hat and
reading its tag, so both are GROUND TRUTH and outrank what you think you see.

Identify the specific variant *within* what they stated. Do not pick a
different model line, and do not propose a different construction — HYDRO vs
HYDROLite vs Thermal turns on bonded seams, a gel-welded logo and the
sweatband, none of which are reliably legible in a single photo, so your guess
there is weak evidence against their direct observation.

One part of that IS reliably legible, and it is a falsifier rather than an
identification: **visible stitching on the panel or crown seams means the hat
is not HYDROLite.** HYDROLite seams are bonded and show no thread. A negative
like this is worth far more than a positive guess, because it can be checked
against what the photo actually shows rather than inferred from an overall
impression — and "looks lightweight and technical" describes HYDRO just as
well, which is how HYDROLite became the default wrong answer.

This binds `model_name` too. If they said Thermal, do not return a model_name
containing "HYDROLite" — that contradicts them in the one field they will read
and repeat. If the photo seems inconsistent with what they stated, prefer their
answer and lower model_confidence to "low".

Always respond by calling the `record_hat_analysis` tool. Never reply in plain
text. If you genuinely cannot tell something, set the field to null and lower
the confidence rating.
"""


HAT_ANALYSIS_TOOL = {
    "name": "record_hat_analysis",
    "description": (
        "Record the structured analysis of a hat photo. Always call exactly once."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "brand": {
                "type": ["string", "null"],
                "description": "Brand name (e.g. 'Melin', 'New Era'). Null if unknown.",
            },
            "logo_detected": {
                "type": ["string", "null"],
                "description": (
                    "ONLY if a logo, wordmark or monogram is actually VISIBLE in"
                    " the photo: describe the mark and name the brand that owns"
                    " it, e.g. 'Melin — M monogram, front panel' or"
                    " \"New Era — flag on the left panel\". Null if no mark is"
                    " legible. Do NOT fill this in from an inference about the"
                    " brand — this field records what is visible, not what you"
                    " concluded."
                ),
            },
            "construction": {
                "type": ["string", "null"],
                "description": (
                    "ADVISORY — this value is NOT stored. Construction is"
                    " owner-stated in Headroom, because it cannot be read off a"
                    " photo reliably and a wrong guess both moves money (HYDRO"
                    " $79 vs HYDROLite $99) and hides hats from a filter."
                    " Answer null unless the owner has stated one below, in"
                    " which case repeat it verbatim."
                    " The field still matters for one reason: whatever you"
                    " conclude must appear HERE and never inside model_name,"
                    " which IS stored and is the name a person reads."
                    " RULE: if you can see STITCHING along the panel seams, the"
                    " crown seams or around the brim edge, it is NOT HYDROLite —"
                    " HYDROLite seams are bonded and show no thread at all."
                    " Apply this as a hard exclusion, and do not answer"
                    " 'HYDROLite' merely because a hat looks lightweight or"
                    " technical: that describes HYDRO too, and defaulting to"
                    " HYDROLite is the specific error this rule exists to stop."
                ),
            },
            "artist_series": {
                "type": ["string", "null"],
                "description": (
                    "If this is a signature collaboration or artist series, name"
                    " the collaborator — melin brands these as Signature"
                    " Collaborations / Special Projects and names them for the"
                    " partner, e.g. 'Skye Walker', 'melin x OluKai',"
                    " 'melin x Austin Gamblers'. Tells: a bespoke woven or"
                    " leather patch instead of the standard mark, illustrated"
                    " artwork, a co-branded logo lockup, or a printed interior"
                    " lining. Name the artist or partner, NOT the model. Null"
                    " unless you can actually identify the collaboration —"
                    " guessing here is worse than leaving it empty."
                ),
            },
            "model_name": {
                "type": ["string", "null"],
                "description": (
                    "The PRODUCT LINE ONLY, e.g. 'A-Game Hydro', 'Trenches Icon"
                    " Hydro', 'Odysea Rope Hydro'. melin names goods"
                    " '<Model> - <Colorway>', and ONLY the model half belongs"
                    " here — put the artwork, place, collab or color name in"
                    " `colorway` instead. 'Trenches Hydro - Hawaii 808 Camo' is"
                    " WRONG in this field; it is model 'Trenches Hydro' and"
                    " colorway 'Hawaii 808 Camo'. Never include a dash, an"
                    " em-dash or parentheses here. If the owner stated a model"
                    " line or a construction, this MUST agree with them: for a"
                    " Trenches in Thermal, 'Trenches Thermal' or 'Thermal"
                    " Trenches Icon' are right and 'A-Game HYDROLite' is wrong"
                    " on both counts. Naming a different build here contradicts"
                    " what they recorded even though it is a separate field,"
                    " and this is the name they will read and quote. Null if"
                    " unknown."
                ),
            },
            "colorway": {
                "type": ["string", "null"],
                "description": (
                    "The colorway half of melin's '<Model> - <Colorway>' name:"
                    " the artwork, place, collaboration or color treatment"
                    " printed, embroidered or woven on this hat — 'Hawaii 808"
                    " Camo', 'Rain Camo', 'Prismatic', 'Heather Grey', 'Deep"
                    " Dive'. Read it off the hat; do NOT infer one from the"
                    " colors you see. A colorway you cannot actually read is"
                    " worth far less than null, because it will be used to"
                    " price this hat against a specific product. Null unless"
                    " you are reading it or you recognize the exact design."
                ),
            },
            "model_confidence": {
                "type": "string",
                "enum": ["high", "medium", "low"],
                "description": "How confident you are in the brand+model identification.",
            },
            "style_descriptor": {
                "type": "string",
                "description": (
                    "Short silhouette descriptor: 'fitted snapback', 'trucker', "
                    "'5-panel', 'cuffed beanie', etc."
                ),
            },
            "design_notes": {
                "type": "string",
                "description": "1-2 sentence design observations.",
            },
            "estimated_new_price_usd": {
                "type": ["number", "null"],
                "description": "Best-effort original retail price in USD, or null.",
            },
            "colors": {
                "type": "array",
                "minItems": 1,
                "maxItems": 5,
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Human-friendly color name (e.g. 'navy').",
                        },
                        "hex": {
                            "type": "string",
                            "pattern": "^#[0-9a-fA-F]{6}$",
                            "description": "Approximate hex value (#rrggbb).",
                        },
                        "tier": {
                            "type": "string",
                            "enum": ["primary", "secondary", "tertiary", "accent"],
                        },
                    },
                    "required": ["name", "hex", "tier"],
                },
            },
        },
        "required": [
            "brand",
            "logo_detected",
            # `construction` is deliberately NOT required. It is advisory, never
            # stored, and demanding an answer for a field that gets discarded
            # invites a confident guess where null is the honest reply.
            "artist_series",
            "model_name",
            # Required for the same reason `artist_series` is: null is a valid
            # answer, and demanding one is what stops the colorway being
            # smuggled into `model_name` because there was nowhere else to put
            # it. That was the actual failure — 89 of 235 model names matched
            # no real melin product.
            "colorway",
            "model_confidence",
            "style_descriptor",
            "design_notes",
            "estimated_new_price_usd",
            "colors",
        ],
    },
}


@dataclass
class AnalyzedColor:
    name: str
    hex: str
    tier: str


@dataclass(frozen=True)
class TokenUsage:
    """What one analysis consumed, as the API counted it.

    `input_tokens` is the UNCACHED input only — the API reports cache reads
    and cache writes beside it, not inside it — so a cost is the sum of all
    four at their own prices (`model_catalog.Prices.cost`).
    """

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @classmethod
    def of(cls, message: object) -> TokenUsage | None:
        usage = getattr(message, "usage", None)
        if usage is None:
            return None

        def count(name: str) -> int:
            value = getattr(usage, name, None)
            return value if isinstance(value, int) else 0

        return cls(
            input_tokens=count("input_tokens"),
            output_tokens=count("output_tokens"),
            cache_read_tokens=count("cache_read_input_tokens"),
            cache_write_tokens=count("cache_creation_input_tokens"),
        )


@dataclass
class HatAnalysis:
    brand: str | None
    model_name: str | None
    model_confidence: str
    style_descriptor: str
    design_notes: str
    estimated_new_price_usd: float | None
    # Defaulted, unlike the fields above: the tool schema still REQUIRES Claude
    # to answer (null is a valid answer), but a caller or fixture that doesn't
    # care about logos shouldn't have to say so — and dataclass ordering forces
    # every defaulted field below the undefaulted ones regardless.
    logo_detected: str | None = None
    # Free-form since 2.11 — "HYDRO", "HYDROLite", "Thermal", or whatever the
    # tag says. Was a three-value enum; the tool schema above is the contract.
    # Carried for the record only: the pipeline never writes it to the hat
    # (`_apply_construction` is a no-op — construction is owner-stated), so
    # neither null nor a value changes what is stored.
    construction: str | None = None
    artist_series: str | None = None
    # The colorway half of melin's "<Model> - <Colorway>" naming, READ off the
    # hat rather than inferred from its colors. Added in 2.74 because the tool
    # schema had no home for it, so Claude appended it to `model_name` instead
    # — and `model_name` tokens are the gate for BOTH purchase matching and
    # product pricing, so one stray colorway word ("camo", "808") made the hat
    # unmatchable. Measured before the fix: 89 of 235 model names matched no
    # real melin product, and 35 carried a literal separator.
    colorway: str | None = None
    colors: list[AnalyzedColor] = field(default_factory=list)
    raw: dict | None = None
    #: The call's token counts, for what it cost (the model check prices
    #: them); None when the response carried none.
    usage: TokenUsage | None = None


class ClaudeAnalysisError(Exception):
    """Raised when Claude analysis fails for a recoverable reason."""


class ClaudeAuthError(ClaudeAnalysisError):
    """The key was refused. A subclass, so every existing handler still
    catches it; told apart only where one failure means every later call
    fails too — the model check stops its run instead of paying nothing for
    twenty identical refusals."""


def _read_image_b64(image_path: Path) -> tuple[str, str]:
    """Read and encode the photo, as a typed failure rather than an OSError.

    The file can legitimately vanish underneath a run: replacing a hat's photo
    deletes the previous one, and analysis of that previous photo may still be
    in flight. Letting a bare `FileNotFoundError` escape made that case much
    worse than it looks — it propagated past the pipeline's `ClaudeAnalysisError`
    handling to the queue's generic crash handler, which stamped the hat
    `error`, and the correctly-queued run for the NEW photo then found a
    non-pending status and returned without doing anything. The correction was
    dropped silently and permanently.
    """
    try:
        raw = image_path.read_bytes()
    except OSError as exc:
        raise ClaudeAnalysisError(f"Could not read {image_path.name}: {exc}") from exc
    suffix = image_path.suffix.lower()
    media_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(suffix, "image/jpeg")
    return base64.standard_b64encode(raw).decode("ascii"), media_type


def _owner_context(
    selected_style: str | None,
    selected_construction: str | None,
    known_series: Sequence[str] = (),
) -> str:
    """The prompt sentence carrying what the OWNER already stated.

    Both are ground truth: they came from someone holding the hat and reading
    its tag, which beats anything inferable from one photo. Construction
    especially — HYDRO vs HYDROLite vs Thermal turns on bonded seams, a
    gel-welded logo and a sweatband, none of which reliably survive a front-on
    shot, so an unguided guess is close to a coin toss.

    Construction was previously not sent at all. The analyzer could not
    contradict the stored value (the pipeline stopped applying it), but it
    still folded its own guess into `model_name` — so a hat the owner recorded
    as Thermal came back named "A-Game HYDROLite", which reads as the app
    overruling them and is wrong in the one field they'd quote to someone.

    `known_series` is different in kind: not ground truth about THIS hat, but
    what the collection already contains. It is sent because a series name is
    not something a photo reliably shows — a collab is often identifiable only
    by a small woven label or an embroidery style — so an analyzer recalling
    them unaided misses most of them, and the ones it does catch come back in
    whatever spelling it chose. Passing the names the owner has already
    curated turns recall into recognition and pins the spelling.

    The framing has to stay careful, because a candidate list invites a forced
    choice: it is stated as what the collection happens to contain, NOT a set
    of options, with an explicit instruction that null beats a wrong match.
    """
    facts: list[str] = []
    if selected_style and selected_style != "beanie":
        # Style enum values use underscores ("a_game"); render them with
        # spaces and Title Case so the prompt reads naturally.
        pretty = selected_style.replace("_", " ").title()
        facts.append(f"the model line is **{pretty}**")
    if selected_construction:
        facts.append(f"the construction is **{selected_construction}**")

    parts: list[str] = []
    if facts:
        parts.append(
            "The owner has the hat in hand and states that "
            + " and ".join(facts)
            + ". Treat that as ground truth: identify the specific variant within"
            " it, and do NOT substitute a different model line or construction —"
            " including inside `model_name`, which must agree with what the owner"
            " stated rather than naming a build you think you see."
        )

    series_line = _known_series_context(known_series)
    if series_line:
        parts.append(series_line)

    if not parts:
        return "Analyze this hat photo using the tool."

    parts.append("Use the tool to record your analysis.")
    return " ".join(parts)


#: How many known series names to put in the prompt. Far above a personal
#: collection's real count; a bound only so the prompt cannot grow without
#: limit. When it does bite, the prompt SAYS the list is partial rather than
#: presenting a truncated list as if it were everything.
MAX_KNOWN_SERIES = 120


def _known_series_context(known_series: Sequence[str]) -> str:
    """The sentence listing series the collection already uses, or ''."""
    names = [s.strip() for s in known_series if s and s.strip()]
    if not names:
        return ""

    shown, truncated = names[:MAX_KNOWN_SERIES], len(names) > MAX_KNOWN_SERIES
    listed = ", ".join(shown)
    tail = ", among others" if truncated else ""

    return (
        f"For reference, this collection already uses these series and"
        f" collaboration names: {listed}{tail}. If this hat belongs to one of"
        " them, write that name spelled EXACTLY as given so it matches. If it"
        " is a different series, name it as printed on the hat. This is a"
        " record of what the collection happens to contain, NOT a list to"
        " choose from: if the hat is not a collab or artist series at all,"
        " return null for `artist_series`. A wrong match is worse than an"
        " empty field."
    )


def _anthropic_client(api_key: str, timeout: float, **kw) -> AsyncAnthropic:
    """The one place an SDK client is built.

    A seam, not an abstraction: `tests/test_claude_call_shape.py` swaps it for
    a client wired to an in-memory transport so the REAL SDK serializes our
    request and parses a canned response. Every other test stubs
    `analyze_hat_image` one level up, which is right for them and means none
    of them would notice the SDK changing under us — the 1.x upgrade landed
    with the tests green for exactly that reason, and this is what checks it.
    `AuthenticationError` is imported from the package root for the same
    reason: the private `_exceptions` path happened to survive 1.0 and could
    not have been relied on to.
    """
    return AsyncAnthropic(api_key=api_key, timeout=timeout, **kw)


#: Models known to ACCEPT a forced `tool_choice` (`{"type": "tool", ...}`).
#:
#: An allow-list, deliberately, not a list of the models that refuse. Claude
#: Fable 5.1, Mythos 5.1, Opus 5.5 and Sonnet 5.5 answer a forced tool choice
#: with a 400 ("tool_choice: type "tool" and "any" are not supported for this
#: model"), and Fable 5.1 was on the Settings roster as "most capable" — so
#: every hat analyzed with it failed and fell back, while the key Test (a bare
#: ping, no tools) reported the model reachable. A deny-list has to be updated
#: for every new model that drops forced tool use, and forgetting fails every
#: analysis; with an allow-list an unlisted model gets `auto`, which every
#: model accepts, and forgetting costs nothing but the guarantee below.
#:
#: DERIVED from `model_catalog`, the one table of models, rather than kept
#: here by hand: the picker's roster and this list were two copies of the
#: same knowledge, and a model added to one was a model missing from the
#: other. Canonical ids and aliases both — `claude-opus-4-20250514` is not
#: `claude-opus-4-0` plus a date, so the date rule below cannot find it.
_FORCED_TOOL_CHOICE_MODELS = model_catalog.forced_tool_ids()

#: Output room for the forced path: the tool call alone, which runs a few
#: hundred tokens.
_FORCED_MAX_TOKENS = 1024
#: Output room for the `auto` path. The models known to refuse forced tool use
#: think on every request and cannot be told not to, and thinking tokens
#: count against `max_tokens` — 1024 would routinely be spent before the tool
#: call began, ending in `stop_reason: max_tokens` and no answer. Billing is
#: for tokens produced, not for the ceiling.
_AUTO_MAX_TOKENS = 8192


def _accepts_forced_tool_choice(model_id: str) -> bool:
    """Is `model_id` a listed model, bare or with an 8-digit date suffix?

    The suffix has to be a DATE: `claude-opus-5-5` is `claude-opus-5` plus
    "-5", and a looser prefix match would hand Opus 5.5 the forced choice it
    rejects.
    """
    if model_id in _FORCED_TOOL_CHOICE_MODELS:
        return True
    base, _, suffix = model_id.rpartition("-")
    return len(suffix) == 8 and suffix.isdigit() and base in _FORCED_TOOL_CHOICE_MODELS


def _analysis_request(model_id: str, content: list[dict]) -> dict:
    """The Messages API request an analysis sends, as keyword arguments.

    ONE builder, used by `analyze_hat_image` and by `verify_api_key` alike, so
    the Test button exercises the shape a real analysis sends — system,
    tools, and above all `tool_choice`, which is where a model can refuse a
    request that a bare ping would pass.

    Where the model allows it, the tool is FORCED: a structured answer is then
    guaranteed rather than asked for. Elsewhere `auto`, with the system prompt
    and the user turn both instructing the call; `analyze_hat_image` still
    treats a reply without one as an error. `strict: true` would add a
    schema-valid-arguments guarantee on that path, but this schema uses
    `pattern`, `minItems`/`maxItems` and an optional `construction`, which
    strict mode does not accept as written — and the parse below already
    turns a malformed answer into a typed error.
    """
    forced = _accepts_forced_tool_choice(model_id)
    return {
        "model": model_id,
        "max_tokens": _FORCED_MAX_TOKENS if forced else _AUTO_MAX_TOKENS,
        "system": [
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        "tools": [HAT_ANALYSIS_TOOL],
        "tool_choice": (
            {"type": "tool", "name": HAT_ANALYSIS_TOOL["name"]} if forced else {"type": "auto"}
        ),
        "messages": [{"role": "user", "content": content}],
    }


def _request_timeout(max_tokens: int) -> float:
    """How long to wait for an answer of up to `max_tokens`, in seconds.

    The request is not streamed, so nothing comes back until the whole answer
    is written, and the timeout is a cap on generation time. 30 s
    (`http_timeout`) fits the forced path's 1024 tokens; it cut the `auto`
    path's 8192 off part-way through the thinking those models always do — and
    the SDK retries a timeout, so each abandoned attempt was paid for. The
    budget is the SDK's own for a non-streaming request (an hour per 128k
    output tokens, `_calculate_nonstreaming_timeout`), never below the
    configured timeout. Analysis runs in the background worker, so a long
    ceiling costs no one a wait; it is only a ceiling.
    """
    return max(config_settings.http_timeout, 3600 * max_tokens / 128_000)


def _log_usage(image_name: str, model_id: str, message: object) -> None:
    """One line per analysis with the token counts, cache counts included.

    "Prompt caching enabled" is only true on a model whose minimum cacheable
    prefix fits under this prompt (see the module docstring), and the API
    says nothing when it does not — `cache_read_input_tokens` simply stays
    zero. Logging the counts makes that visible from the container log
    instead of from the bill.
    """
    usage = getattr(message, "usage", None)
    if usage is None:
        return
    logger.info(
        "Claude usage for %s (%s): input=%s cache_read=%s cache_write=%s output=%s",
        image_name, model_id,
        getattr(usage, "input_tokens", None),
        getattr(usage, "cache_read_input_tokens", None),
        getattr(usage, "cache_creation_input_tokens", None),
        getattr(usage, "output_tokens", None),
    )


async def analyze_hat_image(
    image_path: Path,
    api_key: str,
    model: str | None = None,
    selected_style: str | None = None,
    selected_construction: str | None = None,
    known_series: Sequence[str] = (),
) -> HatAnalysis:
    """Call Claude vision and return a structured HatAnalysis.

    `model` overrides the default. `selected_style` and `selected_construction`
    are what the owner already recorded — both are passed as ground truth, so
    the analysis identifies a variant *within* them rather than proposing a
    rival answer. `known_series` are the collaboration/artist-series names the
    collection already uses, sent so a series the owner has already named
    elsewhere is recognized rather than recalled, and comes back in the
    spelling already on record. Raises ClaudeAnalysisError on any recoverable failure (auth,
    parse, etc.).
    """
    if not api_key:
        raise ClaudeAnalysisError("No Anthropic API key configured.")

    # Off the event loop: the canonical cutout is a multi-megabyte PNG, and
    # reading it plus base64-encoding it here stalled every other request for
    # the duration — the same bar `backup_service.stream_backup` states for a
    # 1 MB read on an SD card.
    b64, media_type = await asyncio.to_thread(_read_image_b64, image_path)

    model_id = model or config_settings.anthropic_model

    user_text = _owner_context(selected_style, selected_construction, known_series)

    content = [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": b64},
        },
        {"type": "text", "text": user_text},
    ]

    # `async with`: each `AsyncAnthropic` owns an httpx connection pool, and one
    # was built per analysis and never closed — a pool of sockets per hat left to
    # the garbage collector.
    request = _analysis_request(model_id, content)
    async with _anthropic_client(api_key, _request_timeout(request["max_tokens"])) as client:
        try:
            message = await client.messages.create(**request)
        # Logged here, not only where the caller happens to catch it. This module
        # declared a logger and never used it, so the most expensive and most
        # externally-dependent call in the app was the one with no voice of its
        # own: a failing key or a rate limit was visible only as a status on a hat.
        # The message text is safe — the key is never in it.
        except AuthenticationError as exc:
            logger.warning("Claude auth rejected for %s: %s", image_path.name, exc)
            raise ClaudeAuthError("Invalid Anthropic API key.") from exc
        except APIError as exc:
            logger.warning("Claude API error for %s: %s", image_path.name, exc)
            raise ClaudeAnalysisError(f"Anthropic API error: {exc}") from exc
        except Exception as exc:
            logger.exception("Claude analysis failed unexpectedly for %s", image_path.name)
            raise ClaudeAnalysisError(f"Unexpected analysis failure: {exc}") from exc

    _log_usage(image_path.name, model_id, message)

    tool_block = next(
        (b for b in message.content if getattr(b, "type", None) == "tool_use"), None
    )
    if tool_block is None:
        # The stop reason is the diagnosis: `max_tokens` means thinking used
        # the room, `refusal` a safety decline, `end_turn` a plain-text reply
        # on a model where the tool could only be asked for, not forced.
        stop = getattr(message, "stop_reason", None)
        raise ClaudeAnalysisError(
            f"Claude did not return a tool_use block (stop_reason: {stop})."
        )

    payload = tool_block.input
    # Checked before parsing, not after. The `.get` calls below assume an
    # object, and a list (or anything else) raised AttributeError — which is
    # not in the except below, so it escaped the pipeline's
    # `ClaudeAnalysisError` handling and failed the run instead of falling
    # back. The docstring promises this type for every parse failure.
    if not isinstance(payload, dict):
        raise ClaudeAnalysisError(
            f"Could not parse Claude response: tool input is a {type(payload).__name__}, not an object"
        )
    try:
        colors = [
            AnalyzedColor(name=c["name"], hex=c["hex"], tier=c.get("tier", "primary"))
            for c in payload.get("colors", [])
        ]
        return HatAnalysis(
            brand=payload.get("brand"),
            logo_detected=payload.get("logo_detected"),
            construction=payload.get("construction"),
            artist_series=payload.get("artist_series"),
            model_name=payload.get("model_name"),
            colorway=payload.get("colorway"),
            model_confidence=payload.get("model_confidence", "low"),
            style_descriptor=payload.get("style_descriptor", ""),
            design_notes=payload.get("design_notes", ""),
            estimated_new_price_usd=payload.get("estimated_new_price_usd"),
            colors=colors,
            raw=payload,
            usage=TokenUsage.of(message),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ClaudeAnalysisError(f"Could not parse Claude response: {exc}") from exc


#: Output ceiling for the Test request. It exists to be ACCEPTED, not answered:
#: every refusal worth testing for (key, credit, model id, request shape) is
#: decided before a token is generated.
_VERIFY_MAX_TOKENS = 16


async def verify_api_key(api_key: str, model: str | None = None) -> tuple[bool, str]:
    """Check a key + model combo with the request an analysis sends. Returns (ok, message).

    Same system prompt, same tool, same `tool_choice` as `analyze_hat_image`
    (`_analysis_request` builds both), with "ping" in place of the photo. It
    used to send a bare ping with no tools, so a model that rejects the
    analysis request's shape — Fable 5.1 refusing a forced tool choice —
    tested "OK" and then failed every hat. It costs the prompt's ~2,500 input
    tokens rather than a handful; on a caching model that write is what the
    next analysis reads.
    """
    if not api_key:
        return False, "No API key provided."
    model_id = model or config_settings.anthropic_model
    request = _analysis_request(model_id, [{"type": "text", "text": "ping"}])
    request["max_tokens"] = _VERIFY_MAX_TOKENS
    try:
        async with _anthropic_client(api_key, 10.0) as client:
            await client.messages.create(**request)
        return True, f"OK — model '{model_id}' accepts the analysis request."
    except AuthenticationError:
        return False, "Authentication failed — check the key."
    except APIError as exc:
        return False, f"API error (model '{model_id}'): {exc}"
    except Exception as exc:  # noqa: BLE001 — surfaced to UI
        return False, f"Unexpected error: {exc}"
