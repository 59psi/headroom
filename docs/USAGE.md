# Headroom Usage Guide

How to actually use Headroom day-to-day. For installing and running the
server, see [OPERATIONS.md](OPERATIONS.md).

---

## 1. First run

Open the app (`http://<host>:8000`). The first visit asks you to **create
the owner account** (username + password, 8+ characters) — everything in
the app requires signing in from then on. Once you're in, two things worth
doing immediately from **Settings → Device → Account**:

- **Add a passkey** so future sign-ins are Face ID / Touch ID (works over
  HTTPS or on localhost).
- Note your **API token** — you'll need it if you set up the iOS Shortcut
  import (step: add an `Authorization: Bearer <token>` header).

Then configure the integrations in **Settings**:

1. **Claude API key** — paste an Anthropic key
   ([console.anthropic.com](https://console.anthropic.com/)) and save; the
   connection is tested as it saves, and the card's status reads
   *Connected* once it passes (*Test connection* re-runs it later). The test
   sends the same request a real analysis does, only tiny — so a model that
   cannot do an analysis fails it, and each test costs about 2,500 input
   tokens rather than a handful. This
   powers full hat identification: brand, specific model, colorway, colors
   and design notes. (Retail price comes from a lookup table of melin's real
   list prices first, except that a higher Claude estimate is kept — the
   table never pulls a higher price down; Claude's estimate fills in where
   the table has no row.)
2. **Google Vision key** — fallback brand detection for whenever Claude is
   unavailable. Colors fall back automatically without any key.
3. **eBay comparable listings (optional)** — a Production App ID + Cert ID enables
   the *eBay ask* tile: the median of live asking prices for comparable
   listings (eBay publishes no sold history to this API).
4. **Site logo** (Device tab) — upload your own; it replaces the default in
   the header and home page.

Settings is five tabs, grouped by errand rather than by subsystem —
**Analysis** (the two keys above, the Claude model picker, the model check,
the analysis queue, recent errors), **Data** (construction audit, re-pricing, frozen
prices, shared prices, colorway catalog, purchase history, eBay),
**Sharing** (guest browsing, share links, collection export, inventory
report, tags, share-to-Headroom), **Device** (trust this device, account,
LAN discovery, logo) and **Upkeep** (backups, database import, off-site
copy, activity log).
The tab is in the URL (`/settings?tab=data`), so a section can be linked to.
**Search settings** (above the tabs) finds a card in any section by its name
or by a word you might use for it — "restore" finds Backups and Import a
database, "anthropic" finds the Claude key.

Every card leads with a one-word status (*Connected*, *Not set*, *Running*,
*Nothing to do*) so the thing that needs attention stands out; the long
explanation of each is folded under **How this works**. Switches and
pickers apply the moment you change them — there is no separate Save — and
each change is confirmed, either by a *Saving… / Saved* note beside the
control or by a short notice in the corner. Anything destructive asks first,
in the app, and says what it will do.

Nothing is mandatory: with zero keys, photos still upload, backgrounds are
still removed, and fallback color swatches still appear.

## 2. How things are organized

**Rooms → Cases → Hats** — and Rooms → Hats directly, for anything you keep out of a case.

- **Rooms** are physical locations. Exactly one is the **default**: new cases
  go there when you don't pick a room, and deleting a room moves its cases
  there. That makes it the only room you can't delete — hit **Make default**
  on another room first, then the original is deletable like any other.
- **Cases** hold hats and are type-exclusive (regular hats or beanies,
  never mixed). A case is **full at 3 hats** (or 6 beanies) — that's what the
  physical case is built for. A 4th still fits, so Headroom accepts it and
  marks the case **overfull** rather than refusing something that works or
  pretending it's normal. One over is the whole allowance; the 5th is
  refused. **Beanies get no latitude at all** — 6 is the number you want in a
  case, so a 7th is simply refused, the same way a capacity you set is exact. Each case can override the number (e.g. 2 for one you don't want
  to cram) — **a capacity you set is exact and gets no overfill latitude**,
  since avoiding the cram is the reason to set it.
  Cases get display IDs like `A-001` (archive) or `D-001` (daily wear),
  auto-sequenced.
- **Hats** can also live unassigned (no case). Sizes: Small / Classic /
  X Large.

## 3. Adding hats

Three ways, fastest first:

1. **One at a time** — *Hats → Add hat*. Pick or shoot a photo; a crop/rotate
   modal pops before saving. ~10 seconds per hat.
2. **Bulk import** — *Hats → ⇪* (or `/hats/import`). Select up to 100
   photos; a background worker processes them one at a time through the
   full pipeline. Progress is live; tap a finished row to jump to that hat.
   The queue survives restarts.
3. **Share sheet** —
   - **Android (Chrome)**: install Headroom as a PWA (browser menu →
     *Install app*); "Share to Headroom" then appears in the system share
     sheet. Multi-select works and drops straight into a bulk-import job.
   - **iOS**: Apple doesn't support web share targets, so open *Settings →
     Sharing → Share photos to Headroom* for a one-time Shortcut recipe. Afterwards,
     Photos → Share → *Add to Headroom*.

## 4. What happens to a photo

Upload → resized/HEIC-converted → **the request returns straight away**. The
slow part — background removal (the hat becomes a transparent PNG floating on
the synthwave canvas), Claude identification, then pricing — is handed to a
background worker, so you can keep adding hats while earlier ones are still
analyzing. The hat page polls until the analysis reaches a final state.

The status pill on the hat page tells you where a hat is:

| Pill | Meaning |
|---|---|
| **2/4 · Identifying** | Queued or in progress — the number is which of the four pipeline steps is running. Nothing to do; the page updates itself when it finishes |
| **Analyzed** (green) | Full Claude identification: brand, model, colors, notes, estimated retail price |
| **Basic ID** (orange) | No Claude (or Claude errored). Colors were read from the hat cutout itself — background colors are excluded by design — and, with a Google key, the brand from its logo. Model/price stay empty |
| **No API key** (purple) | No keys and no usable cutout; fill fields manually or add keys later |
| **Failed** (red) | Claude errored and no fallback data was available; the error text is shown |

**Reanalyze** (on the hat page) re-runs the best available analysis against
the existing photo — use it after adding/fixing a key. It upgrades fallback
hats to full identification when a Claude key exists. **✂ Redo cutout**
re-runs only the background removal from the original photo, for a bill the
model clipped, without spending a Claude call. A photo whose background
removal did not finish keeps the photo as taken and offers **✂ Cut out
background** instead, which runs the same cut. For the whole collection,
Settings → Analysis → *Analysis queue* has **Re-analyze every hat**, a
per-cause **Retry** for hats a transient error knocked over (an overload is
worth retrying; a photo that has gone is not, and neither is a missing-key
failure while no key is set — the card says which, and its Retry count only
includes hats a retry can actually fix), and
a *Recent runs* list where each run expands into its own hat-by-hat log.

Photos are capped at 20 MB each; a bulk import batch at 750 MB and 100
files.

## 4½. Names & colorways

Melin retires colorways constantly, so **Settings → Data → Colorway catalog → Refresh from Melin
Recap** harvests every model + colorway name currently circulating on the
melinrecap resale market (hundreds of entries, including long-sold-out
drops). After that, the Edit Hat form autocompletes both the model name and
the colorway ("Heather Ocean", "Sand Camo", …).

**Purchase history** (Settings → Data → Purchase history) stores order line
items from your melin order emails — melin.com, other shops, eBay, melin
reCap; matched purchases automatically set a hat's colorway and its **cost
basis** — the price on the receipt line, plus the order date. Nothing in the
app can read your mailbox, so the card ships a prompt: **Copy prompt**, paste
it into an AI assistant with access to your email, and it hands back the JSON
the importer reads — one entry per order line, each order read once from its
confirmation (shipping notices repeat it), with fees like shipping
protection and cancelled or refunded items left out. **Import JSON…** then
shows a preview — how many lines are new, how many would match a hat, and
how many of the *already-imported* backlog would match too — before **Import
N and match** writes anything. Matching links a purchase to a hat when the
model names agree, nothing on record contradicts the receipt (a different
size or colorway, a series the receipt never mentions, or a receipt dated
after the hat was added — that one is a later purchase still waiting to be
photographed), and the choice is
not a coin toss, on a best-overall assignment rather than first-come. When a
receipt fits two hats that read differently on record, it is left for you
rather than guessed. Re-run it any time after editing hats, and the *Prices
shared by many hats* card offers to when it can see colorways sitting
unclaimed in orders you already imported.

The card lists purchases in tabs:

- **Needs a hat** — hat purchases with no hat yet. **Link to hat…** shows
  every hat, best fit first, each with its photo and what agrees (model,
  series, colorway, size, price); hats already holding a purchase are marked,
  and choosing one replaces it. When the receipt's colorway differs from the
  hat's, you choose which to keep.
- **To check** — links made by earlier matching that the current rules
  reject, shown beside the hat's photo. **Keep** one you know is right (it is
  never flagged again); **Unlink** clears the colorway, price and date it
  copied onto the hat. **Unlink all** does every one at once, after asking.
- **Linked** — **Change…** to move one to a different hat, or **Unlink**.
- **Cases & accessories** — travel cases and the like, which never link.

The same choice is on each hat's page: the **Purchase** panel shows the order
the hat came from, and **Link a purchase…** picks one from your history, best
fit first — including one linked to another hat, which moves it. A link you
make or keep yourself is never flagged for checking.

When a hat has no purchase yet, the panel may offer one: *This may be the hat
from:* a receipt, with **Link it** and **Not this one**. It is offered only
when one unlinked receipt fits the hat and there is more to go on than the
model name — its colorway matches the hat's, or it was ordered in the 90 days
before you added the hat (the box that just arrived). When several different
receipts fit equally, nothing is offered and **Link a purchase…** lets you
choose. On a new hat the offer appears once its analysis finishes. Nothing is
linked until you tap.

**Checking a model against your receipts.** Settings → Analysis → Model check
tries a Claude model on hats whose purchase you linked or kept, and scores its
answers against those receipts: how often it names the model (by the rule
purchase matching uses) and the colorway, how many seconds a hat takes, and
what a hat costs at Anthropic's list prices. Pick a model and 5, 10 or 20
hats; every model is tried on the same hats, so runs compare side by side.
Each hat is a paid analysis on your key, so it asks first. Nothing on any hat
changes. **Hats** on a run lists each one: the receipt, what the model said,
and which half it got wrong.

For anything the import can't cover — bought secondhand, in person, or from a
shop that doesn't email line items — enter **Price paid** and **Bought on**
directly on the Add Hat or Edit Hat form. Valuation lists the hats still
missing a price so the gap is visible rather than assumed.

**Import order matters.** Matching sets a hat's price *and* fills its
colorway, and a hat that hasn't been analyzed yet will accept any colorway
of the right model and size. So add and analyze your hats *first*, then
import once — otherwise a purchase can attach to a stand-in hat and stamp the
wrong colorway on it. The preview step shows every proposed match before
anything is written (`?dry_run=true` on the API does the same).

If a run does go wrong, it's reversible: **unmatch** a single purchase, or
unmatch every one at once, which returns them all to the pool and clears
exactly the values each match wrote. A value you typed yourself stays even if
it happens to agree with the receipt, and so does anything you've edited
since. Each link records what it wrote; a link made before Headroom kept that
record clears nothing when unmatched — the purchase just goes back to the
pool. The purchase records survive — only the links are broken — so you can
re-run matching once the collection is in better shape. Every import and
every match is written to the activity log.

## 5. Colors & style

- Detected colors come as tiered swatches (primary / secondary / tertiary /
  accent) and are searchable.
- **Tap a swatch to edit** — your correction sticks, re-analysis included.
  Remove every swatch to hand colors back to analysis.
- The style you picked at creation (A-Game, Odysea, …) is **ground truth**:
  analysis never overwrites it.

## 6. Prices & valuation

### What each hat records

- **Paid** — what it actually cost you. The only figure here that's a fact
  rather than an estimate. Set it when adding a hat, on the edit page, or in
  bulk by importing order history (§4½).
- **New retail** — melin's list price for the construction, from a lookup
  table cross-checked against real order lines (HYDRO $79, HYDROLite $99,
  …); Claude's estimate only where the table has no row, and the table never
  pulls a *higher* estimate down (collabs and Mill straw legitimately exceed
  it).
- **eBay ask** — median of *currently listed* comparable items, when eBay
  creds are set (*Test connection* on the Settings card verifies the keyset;
  sandbox keys are flagged). Per-hat refresh button available.
- **Resale ask (Melin hats)** — median **asking** price across live
  melinrecap.com listings for *this product* — model and colorway — in your
  hat's condition and size ("median of 11 live classic worn Odysea Rope Hydro
  listings"), widening to the line and then the style category only when
  nothing that specific is listed, plus a deep link to browse them. Refreshed
  **nightly** by a sweep that needs no Claude call, and on demand from
  Settings → Data → *Re-pricing* (**Re-price now** for the stalest fifty,
  **Re-price all** for the shelf, with a progress bar). A hat with no colorway
  can only be priced against its line, which is why the *Prices shared by
  many hats* card lists the hats whose price is really a line's — filling in
  the colorway is what makes the number its own.
- **Est. sale value** — the single number the collection totals use, derived
  from the above.

### Keeping the numbers honest (Settings → Data)

- **Frozen prices** — a price the app marked "yours" by mistake. An old bug
  stamped a scraped median as hand-entered whenever a hat was edited, which
  froze it against every future refresh; this card finds those and releases
  them, with a preview first.
- **Prices shared by many hats** — resale prices that describe a *line*
  rather than the hat beside them, grouped by price. The fixable half is the
  hats with no colorway; the card links each to its edit form, and offers
  to fill colorways from purchase history when it can.
- **Construction audit** — analysis used to guess HYDRO vs HYDROLite off a
  photo, and the guess moves both the price and the filters. This lists
  what is recorded per construction and lets you clear or rename a value
  across every hat, preview first, leaving anything you typed yourself alone.

### How "est. sale value" is worked out

**On melinrecap the listed price is the sale price.** It's a fixed-price
marketplace with automatic 10% drops — a buyer clicks buy at the number shown
— so nothing is discounted off it. What makes a median meaningful is
*filtering*, and each hat is priced against listings matching its own model,
**condition** and **size**, widening only when the market has too few of the
exact thing. The source line under the price tells you which: *"median of 11
live classic worn model listings"*.

Each hat uses the best signal it has:

1. **Your price** — a resale price you typed is used exactly as given, and
   analysis will never overwrite it; the re-pricing sweep skips the hat
   without even asking the marketplace. Clear the field to hand the hat back
   to the live feed.
2. **Model comps** — the median of live listings for that model in your hat's
   condition and size.
3. **From retail** — no comparable listings, so a share of estimated new
   retail: new with tags 65% · new 45% · worn 30%.
4. **Category average** — the weak one. No listings matched the model, so it
   borrows the median across the whole style category: the going rate for a
   hat of that shape, not a valuation of yours.
5. **Not valued** — nothing supports a number. Counted and shown, never
   quietly totalled as $0.

### What you'd actually get

Market value is what a *buyer* pays. melinrecap pays a **seller** 80% in cash
or 110% in brand credit, so a $77 hat means $61.60 in your pocket or $84.70 to
spend at melin. The Valuation page shows all three.

The Valuation page shows how many hats sit on each basis, so you can see how
much of the total rests on the weaker ones.

> **If your totals dropped in 2.19.0:** they were overstated before. Asking
> prices were being summed at face value, and condition was ignored entirely
> whenever a market price existed — every copy of a model got the same number
> whether it was tagged or beaten.

The **Valuation** page rolls the whole collection up: what you've paid, retail
value, estimated sale value, unrealized gain against cost, and realized
proceeds from hats you've sold. **Stats** (`/stats`) is the full picture —
charts for condition, style, size, brand, construction, colorway, color,
room, case fill, acquisitions and spend over time, plus leaderboards for most
valuable, most expensive, most worn and best cost-per-wear.

## 7. Search — finding *the* hat

Three ways in. Search results are cards with the photo, the hat's name
(brand + model when known), and **where it lives** ("Case A-012 · Office"):

- **Text search** — multi-term AND: every word must match something — brand,
  model, colorway, style, construction, condition, size, room, colors, or
  artist/collab (`navy classic melin` finds navy, classic-size Melins;
  construction is matched as text, so `hydro` finds every HYDRO — and
  HYDROLite, which is a HYDRO-family build — while `hydrolite` stays precise
  and returns only those, and `canvas` finds a hat you recorded as Waxed
  Canvas; `skye walker` finds that signature series). Color words match a
  hat's **main colors** by default — its first two swatches — so a black cap
  with a pink logo is not a "pink" hat; *Color terms match* switches to
  **Accents only** (logos, piping, underbrims — how you find a collab mark)
  or **Any** swatch. Color terms match the normalized palette vocabulary by
  default; toggle *Match exact color names* to match the analyzer's original
  phrasing. At most 50 results are listed; if a search reaches 50, add a word
  to narrow it. Disposed hats never appear — they're not findable on a shelf.
- **Find duplicates** — the button beside the Search heading (or `/duplicates`).
  Bulk-importing a camera roll can turn two photos of one hat into two hats,
  and past a hundred or so you stop noticing; the collection then reports more
  than you own and the valuation follows it. Grouped on what's *recorded* —
  model, colorway, size — never on the photos, since two shots of one hat look
  different and two different hats in one colorway look the same. Names that
  differ only by punctuation, accents or capitals count as the same
  (`Skye-Walker` and `Skye Walker`). **exact**
  means everything matches; **likely** means same model and size with a
  colorway missing on one side, which is what an unanalyzed twin looks like.
  Two hats naming *different* colorways are never grouped. Nothing is deleted
  — open a hat and dispose of it, or leave it if you really do own two.
- **Search by color** — tap a palette swatch (or pick any color with the
  color-wheel input) and you get the hats of that **color family**, nearest
  first by *perceptual closeness* to it, using the actual stored hex values
  rather than names — up to 30. The family is decided first, so a gray hat
  never turns up in a purple search however close the numbers look. A hat
  whose secondary color matches still surfaces, but below hats that *are*
  that color, and an accent only counts when it is a close match; the card
  shows the matched swatch, a Δ distance, and "secondary" or "accent" when
  the match wasn't the main color. This is the "show me light blue options"
  flow — it works no matter what the color was called.

## 8. Selling / disposing

*Dispose* on a hat page records sold / gifted / traded / lost / trashed,
with price + buyer note for sales. Disposal is a **soft delete**: the hat
keeps its history, frees its case slot, and disappears from default lists
(disposed hats are reachable through a hat's own page, a tag, or the
`?status=disposed`/`all` API parameter — there is no disposed-hats list in
the UI). Sold prices feed the Valuation page's realized totals. The hat page's
**Undo — restore to active** puts it back — into its case if there's still
room; if the case is full, the hat comes back loose in that case's room
rather than nowhere. (If the case itself has been deleted since, the hat
comes back unassigned.)

## 9. Reports & backups

- **Inventory report** — Settings → Sharing → *Inventory report* renders a
  printer-friendly HTML report (thumbnails, totals, best-available value
  per hat). Use the browser's Print → *Save as PDF* for an insurance rider.
- **Backup** — Settings → Upkeep → *Backups* downloads a `tar.gz` of the
  database + photos on demand (**Download full backup**, or **Database only**
  — the database alone, without photos or the HTTPS certificate authority);
  scheduled backups run server-side, and the *Off-site backup* card beside it
  ships each one to a NAS or cloud remote (see
  [OPERATIONS.md §4](OPERATIONS.md#4-backups--restore)).
- **Import a database** — Settings → Upkeep → *Import a database* puts a
  backup's collection in place of this one: tap **Use** beside any backup
  on the server, or **Choose a file…** for a `.tar.gz` archive or `.db`
  file from your phone or computer. Nothing changes until you have read what
  the file holds (hats, cases, purchases, photos, and how many hats would
  have no picture) and tapped **Replace my collection**. The collection it
  replaces is saved first as `pre-import-<time>.db`, which shows up in the
  same list — importing it is the undo. Your sign-in, passkeys, share links,
  API keys, model and off-site backup stay exactly as they are; photos
  already on the server are never replaced; hat and case numbers never go
  backwards, so printed tags keep working. A backup from an older version is upgraded on
  the way in. It waits while photos are being analyzed or imported.

## 10. Install it like an app

Headroom is a PWA designed mobile-first:

- **iOS**: Safari → Share → *Add to Home Screen* → fullscreen app with
  proper icons.
- **Android**: Chrome → menu → *Install app* — this also unlocks the
  share-sheet import (§3).

## 10½. Wear tracking & QR labels

Tap **Wearing this today** on a hat's page — that's the whole workflow.
Wear count, last-worn date, and **cost-per-wear** (what you paid ÷ wears)
show under the photo; the Valuation page's *Wear rotation* card lists the
five hats that have gone longest without sun. Mis-taps: hit *undo*.

The app sends the day it is **on your phone**, so a tap at 11 pm counts for
today wherever you are. A client that sends no date — the iOS Shortcut, a
script — gets the **server's** calendar day instead, which follows the host's
time zone: under Docker set `TZ` in `.env` (`TZ=America/Los_Angeles`; the
compose file forwards it). Unset, the server's day is UTC's, so on the US
west coast a date-less tap after 5 pm lands on tomorrow.

### Tags: QR stickers and NFC

A tag carries one URL and nothing else, so a printed QR and an NFC sticker
are the same thing in two formats. **Settings → Sharing → Tags & labels**
has both sheets:

- **Hat labels** — one per hat, sized for the sweatband. Scanning opens a
  one-tap **"Wore it today"** screen: photo, name, one big button. That's
  the point — wear logging only ever happens with the hat in one hand and
  the phone in the other. A case's detail page has *Print labels for these
  hats*, which is the realistic way to do it: a case's worth at a time.
- **Case labels** — one per case with its ID, room and fill count.
  Scanning opens that case's contents. A case number is never reused, so
  the label of a deleted or retyped case finds nothing rather than opening
  a different case.

**For NFC**, use any tag writer (NFC Tools on iOS, NXP TagWriter on
Android) and write the URL as a **URI record** — iOS reads those from the
lock screen with nothing installed. Each printed label shows its URL as
text underneath, and each hat and case page has a **Copy** button.

> **Set the tag host first.** By default tags use whatever address you're
> browsing on, so if you happen to be on `http://192.168.1.50:8000` every
> tag you write names a DHCP lease that will eventually move. Pin
> `http://headroom.local:8000` in **Settings → Sharing → Tags & labels**
> before you write a batch. It must include `http://` (or `https://`) — an NFC URI record
> needs a scheme, and a QR without one is read as plain text rather than a
> link — and it is the scheme, host and optional port **only**: no path,
> `?` or `#`, because the tag's own path is appended to it (a trailing `/`
> is dropped for you).

Stickers can't be rewritten, so hat tags are keyed on the hat's internal id
rather than its `A-012-03` display id: moving a hat to another case changes
the display id, and a label printed with one would keep scanning and
silently open a *different* hat. An internal id is never reused, either —
delete a hat and its sticker stays dead rather than one day opening the next
hat you add.

## 11. Showing off: share links

**Settings → Sharing → Share links** creates read-only links
(`/share/<token>`) you can send to anyone — they see the gallery (photos,
names, colors, where each hat lives) without logging in, and can't change
anything. Links **expire after 30 days** unless you pick a different span
(or *Never*) when creating — a link shows where every hat lives, so a
forgotten one shouldn't. Revoke a link any time. Great for the group chat.

**Guest browsing** (same tab) is the link-free version: switch it on and
the login page grows a *Browse the collection as a guest* link that shows
the same read-only gallery to anyone who can reach the app — your network on
a LAN install, the whole internet on the Let's Encrypt overlay. Off by
default, and invisible while off.

## 11½. Handing someone a copy

A share link is the better answer when the person can reach the app — it stays
current and you can revoke it. But a share link only resolves where the app
does: on a LAN install that is your own network, so the link works for nobody
outside the house.

**Settings → Sharing → Share the collection** downloads a **`.zip`**. Unpack it and open
`index.html` in any browser: every hat with its photo, colors, where it lives,
and your notes. It works offline forever and needs no login, no server and no
internet.

- **Title** — whatever you want on the front of it.
- **Include estimated values** — **off by default.** This is the version you
  send a friend; the Inventory report above it is the one with the money in it.
- **Include hats you no longer own** — off by default.

Images are re-encoded to 800px for the export, so it looks right on a laptop
rather than a phone-sized thumbnail. The first download does that encoding and
takes a moment on a Pi; later ones reuse it and are quick.

It's a **snapshot** — it does not update after you send it. Re-download when
the collection has moved on.

---

## 11¾. Your own notes

Every hat has a **Notes** box on its page: where you got it, who you wore
it with, why you kept it. It saves as you type (a small *Saving… / Saved*
beside it says when), and ⌘/Ctrl + Enter saves at once.

It is the one free-text field on a hat that **nothing automatic ever writes**.
Re-analyzing a hat rewrites its model name and design notes (and its colors,
unless you edited them); it never touches this. Notes travel with the hat into
the zip export above.

---

## 12. Audit trail

Every significant change (creates, edits, dispositions, imports, setting
changes) lands in an append-only activity log — **Settings → Upkeep →
Recent activity** shows recent entries. Old entries are pruned automatically
after the retention window (90 days by default).
