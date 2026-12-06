# HEADROOM

> _The Outrun-grade vault for your hat collection._

![logo](seed/branding/logo.png)

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-ff2eb6.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-00f0ff.svg)](pyproject.toml)
[![React 19](https://img.shields.io/badge/React-19-00f0ff.svg)](frontend/package.json)
[![FastAPI](https://img.shields.io/badge/FastAPI-async-ff2eb6.svg)](src/headroom/app.py)
[![Self‑hosted](https://img.shields.io/badge/self--hosted-Pi--friendly-b14eff.svg)](docs/OPERATIONS.md)

Headroom is a self-hosted inventory for serious hat collections. Snap a photo
and Claude Vision identifies the brand, model, and colors, estimates retail
price, and pulls live resale comps. The background is stripped automatically so
every hat floats on a synthwave canvas. Built mobile-first, runs on a Raspberry
Pi, secured for the open internet, looks like 1986.

**Docs:** [Usage guide](docs/USAGE.md) — the app end-to-end ·
[Operations guide](docs/OPERATIONS.md) — deploy, configure, back up,
upgrade, troubleshoot · [CHANGELOG](CHANGELOG.md)

---

## Why it exists

Hundreds of hats in identical cases means two daily problems: *"where is my
light-blue one?"* and *"what is all of this actually worth?"* Headroom answers
both — perceptual color search over every photo, a location breadcrumb on every
result, and three independent price signals per hat.

## What it does

**🧠 Identify**
- **Claude Vision analysis** — brand, specific model, colorway, tiered colors
  with hex, design notes. One tool-use call per photo; the ~4k-token prompt
  is cached on models whose minimum cacheable prefix is below that (Sonnet 5.5,
  Opus 5.5, Haiku 5.5, Fable, Sonnet 5, Opus 5, Opus 4.8, Opus 4.7) — not on
  Haiku 4.5 or Opus 4.6.
  Each analysis logs
  `cache_read=`/`cache_write=` token counts. A **model check** tries any
  Claude model on hats whose receipts you confirmed and reports how often it
  names them right, the seconds per hat and the cost.
  Retail price is **looked up**, not guessed: a table of melin's real list
  prices by construction (cross-checked against order history) answers first,
  and Claude's estimate fills in where the table has no row. The table never
  pulls a *higher* estimate down (collabs and premium colorways cost more than
  the base), and a price you typed is never replaced.
- **Works without any keys** — background removal and dominant-color detection
  run locally (colors are read *only* from the hat's cutout mask, so the
  background can never contaminate them). Add a Google Vision key for
  logo-based brand detection as a fallback when Claude is unavailable.
- **Automatic background removal** — `rembg` (ONNX, runs on a Pi) turns every
  photo into a transparent PNG.
- **Colorway catalog** — harvests every "Model – Colorway" name circulating on
  the melinrecap resale market (including years of sold-out drops) to power
  autocomplete and purchase matching.

**🔎 Find**
- **Search by color** — tap a swatch (or pick any color) and hats rank by
  *perceptual* closeness (CIEDE2000) over their stored hex values, weighted by
  how much of the hat wears that color. A hat whose secondary color matches
  still surfaces, but never above a hat that *is* that color. Gray hats stay
  out of a purple search: the hue question is settled before distance is
  measured, because a distance metric alone will happily call charcoal
  "nearly purple". "Light blue" works no matter what the analyzer called it.
- **Text search** — multi-term AND over brand, model, colorway, style,
  construction, condition, size, collection, colors, and room. Color words
  match a hat's main colors by default (a black cap with a pink logo is not
  "pink"); switch to accents or any swatch when that is the question.
- **Find-it cards** — every result shows the photo, the name, and where it
  physically lives: `Case A-012 · Office`.
- **QR & NFC tags** — print label sheets for cases *and* hats, or write the
  same URL to an NFC sticker. Scanning a hat opens a one-tap "wore it today"
  screen; scanning a case opens its contents.

**💰 Value**
- **Three price signals per hat** — the retail price (table first, Claude's
  estimate second), eBay live asking prices for comparable listings (Browse
  API — eBay publishes no sold history there), and a **live median resale
  price** from melinrecap's marketplace API (no scraping, no headless browser)
  matched to *this* product, condition and size — re-checked nightly without
  spending a Claude call.
- **Real cost basis** — import order line items from your purchase emails;
  they match to hats and record what you *actually paid*, and when. A new
  hat's page offers the receipt it most likely came from — one tap links it.
- **Valuation dashboard** — totals, retention %, top hats by value, realized
  value from sales, and a wear-rotation nudge.
- **Insurance-grade inventory report** — print-friendly HTML → Save as PDF.

**🧢 Live with it**
- **Rooms → Cases → Hats**, or a hat straight in a room with no case —
  Caddies and Aviators don't fit a travel case. Per-case capacity (3 hats, or
  6 beanies),
  type-exclusive cases, auto-sequenced display IDs.
- **3D-printable case rack** — a modular, stackable, supports-free rack that
  gives each Melin travel case its own slide-in bay. OpenSCAD source + STLs in
  [`hardware/melin-rack-v3.zip`](hardware/melin-rack-v3.zip) (OpenSCAD + STLs
  + ready-to-slice `.3mf` projects); print notes in
  [`hardware/`](hardware/README.md).
- **Wear tracking** — one tap logs a wear; get wear counts, cost-per-wear, and
  a list of hats that haven't seen the sun.
- **Three import paths** — single photo with crop/rotate, bulk import (100
  photos through a restart-surviving queue), or straight from the system share
  sheet (Android PWA share target; iOS Shortcut recipe included in-app).
- **Disposition tracking** — sold / gifted / traded / lost / trashed, soft
  delete with undo; sale prices feed realized value.
- **Append-only activity log** — every significant change, auto-pruned.

**🔐 Ship it to the internet**
- **Accounts** — first-run owner setup, argon2id passwords, revocable
  sessions, login rate limiting.
- **Passkeys** — sign in with Face ID / Touch ID (WebAuthn).
- **Everything gated** — the API *and* the photo files require login; the API
  never returns a raw API key (masked reads only). Backups are the exception by
  design: an archive holds the whole database, stored keys included, so treat
  every backup as a secret ([OPERATIONS §4](docs/OPERATIONS.md#off-site--remote-backups)).
- **Read-only share links** — show off the collection without handing out a
  login; revocable, expiring after 30 days unless you say otherwise.
- **Guest browsing** — optionally let anyone who can reach the app browse
  read-only (no prices, no notes) without a link at all — your LAN, or the
  whole internet on the Let's Encrypt overlay. Off by default.
- **Download the collection as a zip** — `index.html` plus an images folder.
  Opens in any browser, works offline, nothing to host, no login. For when the
  person you're showing it to can't reach the app: a share link only resolves
  where the app does, which on a LAN install means your own network. Prices
  are opt-in and off by default.
- **One-command HTTPS** — a Caddy overlay with automatic Let's Encrypt certs.
- **Backups** — scheduled rolling tarballs, written only when the collection
  actually changed (not when market prices drift), + one-click download, and
  an in-app import that puts any of them (or a file from your phone) back,
  after saving the collection it replaces.

---

## How a hat gets added

Taking a photo is the only step you do. Everything below happens on its own,
and every enrichment step is allowed to fail without costing you the hat.

The upload returns **immediately** — it does not wait for any of this. The
photo goes on a queue and a single in-process worker drains it, because
`rembg` plus a full-resolution decode is the largest allocation this app
makes and a Pi will not survive several at once. The hat shows up in the grid
straight away wearing `analysis_status = pending`.

```mermaid
flowchart TD
    U["POST /api/hats/:id/photo<br/>streamed · size-capped"] --> N["Pillow · HEIC→JPEG · resize<br/>kept as original_path"]
    N --> Q{"queue accepted it?"}
    Q -->|yes| RET["return now · pending"]
    Q -->|"no worker"| INL["run inline<br/>work is never dropped"]
    RET --> W[["analysis worker · one at a time"]]
    W --> BG
    INL --> BG

    BG["rembg ONNX · transparent PNG<br/>now the canonical photo"] --> TH["320px WebP thumb<br/>what grids render"]
    TH --> K{"Anthropic key set?"}

    K -->|no| FB
    K -->|yes| CL["Claude Vision · 1 tool-use call<br/>brand · model · colorway<br/>colors · construction · retail"]
    CL -->|"API error"| FB["Fallback · mask colors<br/>+ Google Vision logo brand"]
    CL -->|ok| AP["apply to the hat record"]

    subgraph LOOKUPS ["price lookups · best-effort · Claude-gated"]
        EB["eBay Browse API<br/>comparable listing stats"]
        ME["melinrecap · Sharetribe<br/>median matched to this hat's<br/>model + condition + size"]
    end

    AP --> EB --> ME --> DONE[("commit · ok")]
    FB --> SKIP[("commit · fallback<br/>skipped or error")]
```

Things worth knowing from that picture:

- **The original photo is never thrown away.** `rembg` output becomes the
  canonical image, but the flattened JPEG is retained as `original_path` — it
  is the only thing a re-cut can work from. If the cut fails, the JPEG stays
  the hat's photo, and the hat page offers **✂ Cut out background** to try
  again from it.
- **On upload, the price lookups are gated on Claude succeeding** — both
  fallback branches return early, because without a model name there is
  nothing to look up comparables *for*, and guessing from the style alone
  would price every hat in a shape identically. After that, re-pricing is
  independent of analysis: a nightly sweep (and the *Re-price* buttons in
  Settings → Data) re-checks every hat that already has a model name against
  live asks, with no Claude call at all.
- **Failure is recorded, not hidden.** `analysis_status` ends up `ok`,
  `fallback`, `skipped` or `error`, with the reason in `analysis_error`, and
  Settings surfaces the recent ones.
- **eBay and Melin failures are logged and ignored.** A resale API being down
  is not a reason to lose a hat you just photographed.

---

## Run it

Pick how you want to reach it — every Docker mode is the base compose file plus
**one** front-door overlay (don't stack two). Below, `C` is shorthand for
`docker compose -f docker-compose.yml`:

| How you want to run it | Command | Reach it at | Face ID / passkeys |
|---|---|---|---|
| **Default** (one host) | `docker compose up -d --build` | `http://localhost:8000` · `http://<ip>:8000` | ✅ on `localhost` only |
| **LAN name** | `C -f docker-compose.mdns.yml up -d --build` | `http://headroom.local:8000` | ❌ (plain HTTP) |
| **LAN, port 80** | `C -f docker-compose.http80.yml up -d --build` | `http://headroom.local` | ❌ (plain HTTP) |
| **LAN, HTTPS** | `C -f docker-compose.https-lan.yml up -d --build` | `https://headroom.local` | ✅ (trust Caddy's cert once) |
| **Internet** | `HEADROOM_DOMAIN=… C -f docker-compose.https.yml up -d --build` | `https://your-domain` | ✅ (Let's Encrypt) |
| **Bare metal** (no Docker) | `./scripts/setup.sh --no-docker` → uvicorn | `http://localhost:8000` | ✅ on `localhost` |
| **Dev** (hot reload) | uvicorn `--reload` + `npm run dev` | `http://localhost:5173` | — |

> Whichever front door you pick, **upgrade with the same `-f` flags**. Compose
> applies only the files you name, so a bare `docker compose up -d --build` on
> an overlay host is a switch back to the base config, not an upgrade — the
> sidecar stops and the app returns to `:8000`.
>
> Run `./scripts/stamp-build.sh --install-hooks` once and the footer will show
> the running commit (`v2.18.0 · build a1b2c3d`) after every pull. Details in
> [OPERATIONS.md §5](docs/OPERATIONS.md#5-upgrades).


Passkeys/Face ID need a **secure context** — HTTPS or `localhost` — so the
plain-HTTP LAN modes are password-login only. The LAN overlays use host
networking (Linux/Pi only); details for each mode follow.

### Docker (recommended — works on Mac, Linux, Pi)

```bash
# 1. Clone
git clone https://github.com/59psi/headroom.git && cd headroom

# 2. Install + start a Docker engine (skips itself if one is already running)
./scripts/setup.sh --docker-only

# 3. Build + run, attached so you can watch the first boot
docker compose up --build
```

Step 2 installs a complete, open-source engine — no Docker Desktop, nothing
from Docker Inc.'s own repository:
[colima](https://github.com/abiosoft/colima) + docker CLI + compose/buildx
via Homebrew on macOS, your distribution's Docker (Moby) packages via apt or
dnf on Linux. The compose files need Compose 2.24.4 or newer (Debian 13 and
Ubuntu 24.04 ship one), and the script warns when yours is older. If
`docker info` already works on your machine it changes nothing. It only
reports the engine ready once `docker info` answers; if it still can't reach
the engine when it finishes, it says why and exits non-zero. **Linux:**
the script adds you to the `docker` group — log out/in (or `newgrp docker`)
before step 3.

When uvicorn reports it's listening, open http://localhost:8000 — the first
visit creates your **owner account**, then head to **Settings** to paste your
Anthropic API key. Once it works, Ctrl-C and relaunch in the background:

```bash
docker compose up --build -d    # detached; follow logs with: docker compose logs -f
```

> **The first build takes a few minutes** (it pre-downloads the rembg model
> so your Pi doesn't have to); later builds are cached. With `-d` your
> terminal returns immediately while the container is still building and
> booting — give it a minute before declaring it broken.

> Errors like **`unknown shorthand flag: 'd' in -d`**, **`docker: 'compose'
> is not a docker command`**, or **`Cannot connect to the Docker daemon`**
> all mean your Docker install is incomplete. Step 2 fixes all of them.

**Putting it on the internet?** Use the HTTPS overlay — Caddy sidecar with
automatic Let's Encrypt certs, passkey identity configured from your domain:

```bash
HEADROOM_DOMAIN=hats.example.com \
  docker compose -f docker-compose.yml -f docker-compose.https.yml up -d --build
```

See the [Operations guide](docs/OPERATIONS.md) for the full security posture.

### Find it on your LAN — `headroom.local`

The app advertises itself over mDNS, so devices on your network can reach it
at **http://headroom.local:8000** — no IP address to remember. macOS, iOS,
and Windows 10+ resolve `.local` names natively; on Linux install
`avahi-daemon` + `libnss-mdns`. Rename it with `HEADROOM_MDNS_HOSTNAME`
(disable with `HEADROOM_MDNS_ENABLED=false`).

**Docker needs one extra flag**: multicast can't cross Docker's bridge
network, so stack the mDNS overlay (host networking — Linux/Pi only):

```bash
docker compose -f docker-compose.yml -f docker-compose.mdns.yml up -d --build
```

Host networking only claims the ports the app actually binds (8000 here, plus UDP 5353 for the mDNS responder) —
the rest of the Pi is unaffected, and other services can keep running on
their own ports.

> **If `headroom.local` won't resolve but the raw IP works:** inside a Docker
> host-net container the responder binds the **detected LAN interface only**, so
> it can't leak onto `docker0`/`veth` and lose multicast (that leak is the usual
> cause). On a multi-homed host where auto-detection picks the wrong NIC, pin it
> with `HEADROOM_MDNS_INTERFACE=<lan-ipv4>` (an IPv4 address, which is then the
> one address advertised); set `HEADROOM_MDNS_INTERFACE=all` to fall back to
> advertising on every interface. Anything else is refused rather than guessed
> at. `GET /api/settings/mdns` (and the *LAN discovery* card) reports the
> advertised IP and any error.

**Prefer a clean port 80, no HTTPS?** Stack the plain-HTTP overlay instead — a
Caddy sidecar serves **http://headroom.local** (and `http://<host-ip>`) on
port 80 with no certificate to trust:

```bash
docker compose -f docker-compose.yml -f docker-compose.http80.yml up -d --build
```

Trade-off: `http://` isn't a secure context, so passkeys / Face ID aren't
offered — password login only. Use one front-door overlay at a time
(`mdns` → `:8000`, `http80` → `:80`, or `https-lan` → `:443`).

### HTTPS on the LAN — Face ID / passkeys at `https://headroom.local`

Browsers only offer passkeys in a **secure context**, and Let's Encrypt can't
issue certificates for `.local` names — so the LAN HTTPS overlay fronts the
app with Caddy using its **built-in local CA**. You trust that CA once per
device; after that the LAN name gets a real padlock and Face ID sign-in
works. Password login never needed any of this.

**Prerequisites:** a Linux/Pi Docker host (the overlay uses host networking
for mDNS), with ports **80, 443, and 8000** free on that host.

**1. Start it** — use this overlay *instead of* `docker-compose.mdns.yml`
(mDNS + host networking are built in):

```bash
docker compose -f docker-compose.yml -f docker-compose.https-lan.yml up -d --build
```

On first boot Caddy mints a root CA and a `headroom.local` certificate, the
app advertises `https://headroom.local` over mDNS, and the passkey identity
(`HEADROOM_RP_ID` / `HEADROOM_ORIGIN`) is set to the LAN name automatically.

**2. Get Caddy's root certificate onto the device.** Easiest way — on the
device itself, open the Pi's address on port 8000 followed by
`/api/public/ca-certificate`. By IP address, which always works:

```
http://10.0.111.4:8000/api/public/ca-certificate
```

(Use your Pi's own IP. Port 8000 is the app itself, past Caddy, so there is
no certificate to warn about.) Or by name, where `.local` resolves:

```
http://headroom.local:8000/api/public/ca-certificate
```

`https://10.0.111.4/api/public/ca-certificate` works too, but only once the
IP is in `HEADROOM_SITE_ADDRESSES` (see *Reaching it from off the LAN*,
below) — by default Caddy answers only to `headroom.local`, and a connection
by IP fails the handshake. There, Safari warns once, because the device
doesn't trust the certificate yet; that is what you are installing.

Each serves the **root** certificate with the right content type, so iOS
offers to install it directly. It's also linked from **Settings → Device
→ Trust this device**, which only appears when a local CA exists.

> **`headroom.local` spins forever or stays blank, or shows a certificate
> error, while the IP address works?** That device doesn't trust the root yet —
> even if the profile is installed. On iPhone and iPad an installed profile is
> NOT a trusted root: the **Certificate Trust Settings** switch in step 3 has
> to be on too, and until it is, Safari just spins on the name. The IP working
> proves nothing: a "Visit Website Anyway" you once tapped is an exception for
> that one address's certificate only, and never covers `headroom.local`.
> Install the root (this step), switch it on (step 3), then open the page in a
> new tab — a tab already stuck on it does not retry.

> Upgrading from an overlay older than 2.45? Recreate the stack
> (`up -d` again) before using that URL. It is served from a certificate the
> `caddy-ca-export` service copies out of Caddy's PKI, and without that
> service the endpoint returns 404 — Caddy's PKI is `0700 root`, and the app
> container runs as a non-root user, so it cannot read the file in place.

Or copy it off the host manually:

```bash
# The `caddy` service only exists under the https-lan overlay, so it has to be
# named here too — without the -f flags this fails with "no such service".
docker compose -f docker-compose.yml -f docker-compose.https-lan.yml \
  cp caddy:/data/caddy/pki/authorities/local/root.crt headroom-ca.crt
```

> **Install `root.crt`, not `intermediate.crt`.** They sit side by side in
> that directory and only the root is a trust anchor. An intermediate is
> presented by the server during the handshake and means nothing until its
> issuer is already trusted — so installing it appears to succeed and changes
> nothing, which is exactly what "the certificate won't install" looks like.
> The two `.key` files in there are private and never leave the Pi.

**3. Trust it on each device** (passkeys require a *trusted* certificate,
not just any TLS):

- **iPhone / iPad** — four steps, and the third is the one that gets missed:
  1. Open the certificate on the device: the link in step 2 (tap **Allow**),
     **Settings → Device → Trust this device → Install the certificate**, or
     AirDrop/email `headroom-ca.crt` and tap it.
  2. Open **Settings**, tap **Profile Downloaded** at the top, then
     **Install** (passcode, **Install** again).
  3. **Settings → General → About → Certificate Trust Settings**: under
     *Enable full trust for root certificates*, switch on **Caddy Local
     Authority - 2026 ECC Root** (the year is when your install made its
     root; the Trust this device card shows the exact name). Installing the
     profile does not do this — without the switch the phone still refuses
     every `headroom.local` connection.
  4. Close any Safari tab stuck on `headroom.local` and open it in a new one.

  To check it is the right root: **Settings → General → VPN & Device
  Management** → the profile → **More Details**; the SHA-256 fingerprint must
  match the one at the foot of the Trust this device card.
- **Mac**: one command does the whole thing, import and trust together —
  `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain headroom-ca.crt`.
  Double-clicking works too, but it lands in whichever keychain Keychain
  Access last had selected, and it must be **login** or **System** — the
  **iCloud** keychain cannot hold certificates and refuses the import with
  `Error: -26276`, which reads like a bad file rather than a wrong
  destination. Then open it and set *When using this certificate* to
  **Always Trust**.
- **Android**: Settings → Security → More → Encryption & credentials →
  **Install a certificate → CA certificate**.
- **Windows**: right-click → Install Certificate → Local Machine → place in
  **Trusted Root Certification Authorities**.

**4. Verify**: open **https://headroom.local** — you should see a padlock
and no warning. The Settings page's **LAN discovery (mDNS)** card shows the exact
URL being advertised. Then add a passkey under **Settings → Device →
Account** and sign in with Face ID.

**Reaching it from off the LAN** (Teleport, Tailscale, WireGuard, another
subnet): `headroom.local` will not resolve out there. `.local` is mDNS, which
is link-local multicast — no server holds that record, so there is no DNS to
point at it. Give Caddy the address you *will* connect on:

```bash
HEADROOM_SITE_ADDRESSES="headroom.local, 10.0.111.4" \
  docker compose -f docker-compose.yml -f docker-compose.https-lan.yml up -d
```

Caddy then serves that address **and** puts it in the certificate (an IP SAN,
signed by the same root), so devices that already trust the CA need no
reinstall. Without it, connecting by IP fails the handshake before the
certificate is even considered — Caddy rejects an SNI matching no site here.

Two caveats. **Passkeys still only work on the origin in `HEADROOM_ORIGIN`** —
WebAuthn credentials are bound to an origin, so one registered at
`https://headroom.local` isn't offered at `https://10.0.111.4`. That's WebAuthn
working correctly; password login works on both. And if you just want in from a
VPN with no configuration at all, **`http://<ip>:8000` already works** — that's
uvicorn directly, bypassing Caddy. Plain HTTP, so no padlock and no passkeys.

**If something's off:**

- *Works on the LAN, dead over the VPN* — `headroom.local` is mDNS and mDNS
  cannot cross a VPN, a tunnel or a routed subnet, so the name doesn't resolve
  and nothing is wrong with the server. The IP isn't a fallback either: Caddy
  rejects a TLS connection whose SNI matches no site, and the certificate has
  no IP SAN. Worse, `http://<ip>/` gets a **308 redirect to `https://<ip>/`** —
  the one address that can't work — which is what makes this look like an
  outage. Add the address to `HEADROOM_SITE_ADDRESSES` (above), or use
  `http://<ip>:8000` to bypass Caddy entirely.
- *Name doesn't resolve* — Linux clients need `avahi-daemon` + `libnss-mdns`;
  everything else resolves `.local` natively. Check the LAN discovery (mDNS) card
  (or `docker compose logs | grep -i mdns`) to confirm the app is advertising.
- *Profile installed, `headroom.local` still blank or spinning (iPhone)* —
  the profile install alone isn't trust; the Certificate Trust Settings switch
  in step 3 must be on, then open the page in a new tab. If the IP loads, that
  is a one-certificate "Visit Website Anyway" exception, not trust in the
  root. Seen from the Pi, every handshake for the name ends with the phone's
  own alert — `docker logs headroom-caddy` at DEBUG shows
  `remote error: tls: unknown certificate` (how to turn DEBUG on:
  [OPERATIONS.md](docs/OPERATIONS.md)).
- *The certificate "installs" but nothing changes* — you almost certainly
  installed `intermediate.crt`. Only `root.crt` is a trust anchor; see the
  note in step 2. A browser's "export certificate" button hands you the leaf
  or the intermediate, never the root — a root is self-signed and never sent
  during a handshake, so it can only come off the Pi.
- *macOS says `Error: -26276`* — the import is aimed at the **iCloud**
  keychain, which cannot store certificates. Pick **login** or **System** in
  the Keychain Access sidebar, or use the `security add-trusted-cert` command
  in step 3, which never has to guess.
- *Trusted the root and it is still "Not Secure"* — check **Settings → Device
  → Trust this device**, which now reports the certificate actually
  being **served**. Leaf certificates are issued for 820 days (`./Caddyfile`)
  and Caddy renews them well before that; if renewal stops (a missing stored
  key will do it) Caddy keeps serving the old one and re-queues the renewal
  forever, and trusting the issuer cannot help. `docker restart headroom-caddy`
  makes it reissue against the same root, so devices that already trust the CA
  stay trusting.
- *`/api/public/ca-certificate` returns 404 while Caddy is plainly serving
  HTTPS* — the `caddy-ca-export` service isn't running. Recreate the stack;
  see the note in step 2.
- *No Face ID prompt* — passkeys are bound to the domain they were created
  on. One registered at `localhost` or a public domain won't be offered at
  `headroom.local`; add a new passkey while on the LAN name.
- *Port conflict on 80/443* — something else on the host owns them; stop it
  or fall back to the plain mDNS overlay (password login, no padlock).

Renaming the host (`HEADROOM_MDNS_HOSTNAME=hats` — a bare label, never
`hats.local`) carries through everything — cert, mDNS name, and passkey
identity become `hats.local` on the next `up --build`.

### Local (no Docker)

Prereqs: git + curl. The setup script installs everything else it needs —
uv, Python, Node, backend and frontend deps — via Homebrew on macOS and
apt/dnf on Linux. It pulls the same versions the Docker image runs
(**Python 3.14** via the `.python-version` pin, **Node 26** on a fresh
Linux install; Homebrew installs its current `node`, which the range below
accepts), so bare metal doesn't drift from production. The package itself
still supports Python 3.12+ if you bring your own interpreter.

An existing Node is kept only if `npm ci` will actually run on it:
**22.22.2+ on the 22 line, 24.15+ on the 24 line, or 26+**. That is the
range every locked frontend package accepts at once (jsdom 30's `engines`
is the narrowest), and `frontend/.npmrc` makes a mismatch a hard error — so
Node 23, Node 25 and 24.0–24.14 are replaced with 26 rather than accepted
and left to fail at `npm ci`. A test derives the range from
`package-lock.json` and holds the script and `package.json` to it.

npm is upgraded to 12, the version the image builds the SPA with — except on
macOS with Homebrew's node, whose formula owns the `npm` binary, so an
upgrade would not stick. There the script says so and carries on with the
formula's npm. That only matters if you build the SPA on that machine; the
Docker image always builds it with its own pinned npm.

In a git checkout, setup also writes the build stamp into `.env` and
installs three git hooks (post-merge, post-checkout, post-rewrite) that
refresh it after every pull — see
[OPERATIONS.md §5](docs/OPERATIONS.md#the-build-stamp-in-the-footer).

```bash
git clone https://github.com/59psi/headroom.git && cd headroom
./scripts/setup.sh --no-docker   # drop the flag to also install a Docker engine; add --no-dev where it only runs
uv run uvicorn headroom.app:app --host 0.0.0.0 --port 8000
```

That's it — setup builds the SPA, and the backend serves it at
http://localhost:8000.

### Dev mode (hot reload)

```bash
# terminal 1 — backend (port 8000)
uv run uvicorn headroom.app:app --reload

# terminal 2 — frontend dev server (port 5173, proxies /api + /uploads to :8000)
cd frontend && npm run dev
```

---

## Updating

```bash
./scripts/upgrade.sh --tz America/Los_Angeles   # Docker; --tz once, it is remembered
# — or, bare metal —
git pull --ff-only && ./scripts/setup.sh --no-docker --no-dev   # then restart uvicorn
```

Bare metal leaves the database to the app: on its first start after an
upgrade it saves a copy of the old database, then migrates it.

### Moving to a new machine

Take a full backup on the old one (Settings → Upkeep → Backups), then on the
new one:

```bash
./scripts/import-database.sh headroom-backup-<time>.tar.gz   # Docker, once it is running
./scripts/setup.sh --no-docker --no-dev --import headroom-backup-<time>.tar.gz   # bare metal
```

Or sign in on the new install and use Settings → Upkeep → Import a database.
Every route shows what the file holds and asks before replacing anything.

`upgrade.sh` does the whole checklist: it remembers your compose overlays in
`.env` (so neither it nor a bare `docker compose` ever drops them), sets the
time zone, pulls the code and the current Caddy and other sidecar images,
rebuilds, waits until the app reports healthy, and restarts Caddy if its config
changed. Details in
[OPERATIONS.md §5](docs/OPERATIONS.md#5-upgrades).

Upgrading by hand, use the SAME `-f` flags you deploy with. On any overlay
host a bare `docker compose up --build -d` is a switch back to the base
config, not an upgrade (see the note under [Run it](#run-it)): the app is
recreated without the overlay's settings — back on Docker's bridge network at
`:8000`, and on the HTTPS overlays with the passkey identity reverted to
`localhost`, so Face ID stops offering your passkey until you run the full
command again.

**Schema changes are handled automatically, and backed up first.** The first
boot of a new version copies the database to
`/data/backups/pre-upgrade-<from>-to-<to>-<time>.db`, then `init_db()` applies
inline SQLite migrations. There's no separate migrate step and no downgrade
path — the snapshot is how you go back: Settings → Upkeep → Import a database
lists it with a **Use** button. Your data always survives a rebuild:
the database and photos live in the `headroom-data` volume, not the image.

The footer shows the running version — compare against the
[CHANGELOG](CHANGELOG.md). Details in
[OPERATIONS.md §5](docs/OPERATIONS.md#5-upgrades).

### Start fresh — reset the database

To wipe everything and set up as a brand-new install (fresh database, no
hats/cases/photos, first-run "create owner" screen returns), remove the
`headroom-data` volume — it holds the database, photos, **and** the rolling
backups, so **download a backup first if you want to keep anything**. Use the
same `-f` flags you deploy with:

```bash
docker compose -f docker-compose.yml -f docker-compose.http80.yml down -v
docker compose -f docker-compose.yml -f docker-compose.http80.yml up -d --build
```

On the `https-lan` overlay, `-v` also clears Caddy's local CA (re-trust the
cert once per device). To keep the cert, or to reset only the database while
keeping photos, see the variants in
[OPERATIONS.md §4](docs/OPERATIONS.md#4-backups--restore).

---

## Configuring the AI features

The AI features need an Anthropic API key. **The DB-stored key always wins**
over the environment variable, so you can ship a docker-compose default and
let users override it from the UI.

| Source | When | Set via |
|---|---|---|
| **Database** (preferred) | Set from the Settings page; persists across restarts | UI: Settings → Analysis → Claude API key |
| **Environment** (fallback) | Useful as a default for fresh installs | `HEADROOM_ANTHROPIC_API_KEY` |

### No Claude key? The fallback

Uploads never depend on Claude. Without a key (or when a Claude call fails),
a basic fallback runs instead and the hat gets `analysis_status = "fallback"`:

- **Colors — always available, no key needed.** Dominant colors are extracted
  locally from the background-removed cutout's alpha mask, so only actual hat
  pixels count.
- **Brand — optional, via Google Cloud Vision logo detection.** Create an API
  key at [console.cloud.google.com](https://console.cloud.google.com/apis/library/vision.googleapis.com)
  (enable the *Cloud Vision API*, then *Credentials → Create API key*) and
  paste it in **Settings → Analysis → Google Vision key**. Free tier is 1,000
  requests/month — plenty.

Model name, price estimate, and design notes stay empty in fallback mode, and
so does the resale price: a brand read off a logo is not enough to price a
hat, so a Melin logo gets only the link to browse Melin Recap (a price already
on the hat is left alone). Colors you edited by hand are never replaced. Drop
a Claude key in later and hit **Reanalyze** on any hat to upgrade.

### Resale prices (Melin)

Melin hats get a **live median asking price** from melinrecap.com's public
marketplace API (it's a Treet marketplace on Sharetribe Flex — we use the
same anonymous API its own frontend uses), matched to your exact product —
model *and* colorway — in your hat's condition and size, widening to the line
only when nothing that specific is listed; plus a deep link to browse the
comps. Degrades to link-only if the API is unreachable. Prices are
**re-checked nightly** (`HEADROOM_REPRICING_*`) and on demand from Settings →
Data → Re-pricing; neither spends a Claude call.

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `HEADROOM_DATABASE_URL` | `sqlite+aiosqlite:///./headroom.db` | DB connection string |
| `HEADROOM_UPLOAD_DIR` | `uploads` | Where photos live on disk |
| `HEADROOM_CORS_ORIGINS` | `[]` (off) | Origins allowed credentialed cross-origin access (JSON list or comma-separated). Off by default — the SPA is same-origin, including behind the Vite dev proxy; set only if a page on another origin must call the API |
| `TZ` | _(unset = UTC)_ | The host's time zone (`America/Los_Angeles`) — the calendar day a date-less *Wearing this today* tap (the iOS Shortcut, a script) lands on. `docker-compose.yml` forwards it |
| `HEADROOM_ANTHROPIC_API_KEY` | _(unset)_ | Default API key (overridden by DB value) |
| `HEADROOM_ANTHROPIC_MODEL` | `claude-sonnet-5-5` | Claude model for vision analysis |
| `HEADROOM_GOOGLE_VISION_API_KEY` | _(unset)_ | Fallback brand (logo) detection. DB value wins |
| `HEADROOM_MELIN_CLIENT_ID` | _(baked in)_ | Public Sharetribe client id for live Melin resale stats |
| `HEADROOM_EBAY_APP_ID` / `HEADROOM_EBAY_CERT_ID` | _(unset)_ | eBay Browse API comps (Production keyset) |
| `HEADROOM_SETUP_TOKEN` | _(unset)_ | When set, first-run setup also requires this token (the setup form's *Setup token* field). Closes the window where whoever reaches the host first can claim the owner account — worth setting on an internet-facing deployment, unnecessary on a LAN. See [security posture](docs/OPERATIONS.md#6-security-posture-v10) |
| `HEADROOM_RP_ID` | `localhost` | Passkey relying-party id — must equal the serving domain (HTTPS overlay sets it) |
| `HEADROOM_ORIGIN` | `http://localhost:8000` | Full origin for passkey verification (HTTPS overlay sets it) |
| `HEADROOM_REMBG_MODEL` | `isnet-general-use` | rembg model (~179MB; keeps hat bills. `u2netp` is 4.7MB and far faster but trims thin brims) (Docker: the `REMBG_MODEL` build arg) |
| `HEADROOM_HTTP_TIMEOUT` | `30.0` | Outbound HTTP timeout in seconds (Claude, Google Vision, Melin Recap; eBay has its own fixed timeouts) |
| `HEADROOM_REMBG_CONCURRENCY` | `1` | Concurrent background-removal inferences — the app's largest allocation, so one at a time in a 1 GB container |
| `HEADROOM_LOG_LEVEL` | `INFO` | Log level when running uvicorn directly |
| `HEADROOM_BACKUP_ENABLED` | `true` | Scheduled backups on/off |
| `HEADROOM_BACKUP_INTERVAL_HOURS` | `24` | Scheduled backup cadence |
| `HEADROOM_BACKUP_INCLUDE_CA` | `true` | Fold Caddy's local CA — **including its private keys** — into each backup, under `data/caddy-pki/`. On by default because the root is installed by hand on every device and nothing can vouch for a replacement, so losing it means visiting them all. Set `false` if you would rather not have a key that can sign for *any* host sitting in an archive you upload off-box. See [backups](docs/OPERATIONS.md#4-backups--restore) |
| `HEADROOM_BACKUP_KEEP` | `5` | How many rolling local backups to keep (a **count**, not days). `HEADROOM_BACKUP_RETENTION_DAYS` is still read, as a count, for older `.env` files |
| `HEADROOM_SQLITE_SYNCHRONOUS` | `FULL` | SQLite durability — `FULL` fsyncs every commit, so committed means committed through a power cut. `NORMAL`/`EXTRA`/`OFF` accepted; anything else falls back to `FULL` |
| `HEADROOM_MAX_BODY_BYTES` | `2097152` | Cap on the request body of every endpoint that does not take a file upload, chosen by endpoint, not by Content-Type (a multipart-labeled body sent to a JSON route gets this cap). Upload endpoints use the bulk-import ceiling instead, which this does not change. Values below 1024, or unparseable ones, are ignored and the default applies |
| `HEADROOM_DISK_MIN_FREE_MB` | `500` | Below this free space, `/health/ready` fails |
| `HEADROOM_DISK_WARN_PCT` | `15` | Below this share of the volume, log a warning |
| `HEADROOM_BACKUP_UPLOAD_CMD` | _(unset)_ | Ship each scheduled backup off-box; `{path}`/`{dir}`/`{name}` substituted. Overrides the provider chosen in the Settings UI — host access only, on purpose. See [off-site backups](docs/OPERATIONS.md#off-site--remote-backups) + `docker-compose.backup-rclone.yml` / `docker-compose.backup-rsync.yml` |
| `HEADROOM_BACKUP_UPLOAD_TIMEOUT` | `600` | Seconds before the upload command is killed |
| `HEADROOM_BACKUP_RSYNC_PASSWORD` | _(unset)_ | Password for the Synology / rsync-daemon provider; read from the host, never stored |
| `HEADROOM_REPRICING_ENABLED` | `true` | Nightly re-pricing of melin hats against live Melin Recap asks (no Claude call) |
| `HEADROOM_REPRICING_INTERVAL_HOURS` / `_DELAY_SECONDS` / `_BATCH_LIMIT` | `24` / `1.0` / `0` | Sweep cadence, pause between hats, cap per sweep (`0` = all) |
| `HEADROOM_MDNS_INTERFACE` | _(detected LAN IP)_ | Interface the mDNS responder binds; an IPv4 address pins one NIC and is the address advertised (no AAAA then); `all` restores all-interfaces |
| `HEADROOM_IMPORT_WORKER_ENABLED` | `true` | Bulk-import background worker |
| `HEADROOM_ANALYSIS_WORKER_ENABLED` | `true` | Photo-analysis background worker (off ⇒ the upload route runs the pipeline inline, and the cutout library is not compiled at boot — the first upload waits for it, about two minutes on a Pi) |
| `HEADROOM_ACTIVITY_LOG_RETENTION_DAYS` | `90` | Audit rows kept (pruned daily) |
| `HEADROOM_MDNS_ENABLED` | `true` | Advertise `headroom.local` on the LAN (Docker: stack `docker-compose.mdns.yml`, or `docker-compose.https-lan.yml` for passkey-grade HTTPS) |
| `HEADROOM_MDNS_HOSTNAME` | `headroom` | A bare host label (`hats`, never `hats.local`) — resolves as `<label>.local`; anything else is refused at startup and shown on Settings |
| `HEADROOM_MDNS_PORT` | `8000` | Port the mDNS advertisement points at |
| `HEADROOM_SITE_ADDRESSES` | `<HEADROOM_MDNS_HOSTNAME>.local` | LAN HTTPS overlay only. Every name/address Caddy answers on **and** puts in the certificate, space-separated (Caddy refuses a bare comma). Add the LAN IP to reach it where `.local` can't resolve — a VPN, a tunnel, another subnet |
| `HEADROOM_MEM_LIMIT` | `1g` | Container memory ceiling (compose `mem_limit`) |
| `HEADROOM_BUILD_SHA` | _(local git SHA)_ | Build stamp shown in the footer; `scripts/stamp-build.sh` writes it into `.env` |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Which peers uvicorn trusts for `X-Forwarded-*`; the Let's Encrypt overlay pins the compose subnet |

Under Docker, `docker-compose.yml` forwards every operator knob above into the
container — a `.env` beside the compose file is interpolation for Compose, not
the container's environment, and a variable Compose does not forward reaches
nothing. The exceptions are deliberate: `HEADROOM_DATABASE_URL` and
`HEADROOM_UPLOAD_DIR` are fixed by the image (the `/data` volume);
`HEADROOM_REMBG_MODEL` is baked in at build time — choose it with the
`REMBG_MODEL` build arg (`REMBG_MODEL=u2netp docker compose up -d --build`),
since the image cannot download a different model at runtime;
`HEADROOM_SITE_ADDRESSES` goes to Caddy, not the app; `HEADROOM_MEM_LIMIT` and
`HEADROOM_BUILD_SHA` are read by Compose itself; and `FORWARDED_ALLOW_IPS` is
set only by the overlays that put a proxy in front of the app, each pinned to
where that proxy connects from, and never from `.env`. `HEADROOM_CORS_ORIGINS` is off
under Docker too: the app's own origin is never cross-origin, so nothing needs
it unless a page on another origin calls the API.

**A bad value never stops the boot.** Boolean knobs accept `1`/`true`/`yes`/`on`
and `0`/`false`/`no`/`off`; any other value — like an unparseable number or
setting — falls back to that knob's default with a logged warning.

The full table, with the operational reasoning, is in
[OPERATIONS §2](docs/OPERATIONS.md#2-configuration).

---

## Running on a Raspberry Pi

The Docker image is multi-arch (amd64 + arm64). On a Pi 4/5 running 64-bit
Raspberry Pi OS or Ubuntu Server:

```bash
# Build on the Pi (slow first build, fine after) — add your front-door
# overlay's -f flags, as in "Run it"; a bare command is the default mode only
docker compose up --build -d

# Or build on a beefier machine and push:
docker buildx build --platform linux/arm64,linux/amd64 \
  -t your-registry/headroom:latest --push .
```

The default `isnet-general-use` rembg model is ~179MB and takes appreciably
longer per photo on a Pi 4 than the old 4.7MB `u2netp` — a trade made once
analysis moved off the request path, since nothing waits on it and `u2netp`
cut the bills off hats. Build with `REMBG_MODEL=u2netp docker compose up -d
--build` to go back. Photos, database, and backups live in the `headroom-data`
volume —
see [OPERATIONS.md §4](docs/OPERATIONS.md#4-backups--restore) for the backup
and restore procedure.

---

## Development

```bash
./scripts/setup.sh                           # One-shot setup (--help for flags)
uv run uvicorn headroom.app:app --reload     # Backend (port 8000)
cd frontend && npm run dev                   # Frontend (port 5173)
cd frontend && npm run build                 # Type-check + production SPA build
cd frontend && npm run typecheck             # Type-check only
cd frontend && npm run lint                  # Rules of Hooks / exhaustive-deps / no-explicit-any (oxlint)
uv run ruff check .                          # Backend lint
uv run pytest                                # Backend tests
uv run pytest tests/test_search.py -k color  # Single backend test
cd frontend && npm test                      # Frontend tests
cd frontend && npm run test:watch            # Frontend tests, watch mode
```

**Backend** tests use in-memory SQLite, stub out `rembg`, authenticate through a
seeded test session, and never call the Anthropic, Google, eBay, or Sharetribe
APIs — every external boundary has a test seam.

**Frontend** tests run under Vitest + Testing Library in jsdom, with the API
modules mocked at the module boundary. Test files live beside the components
inside `src/`, so `npm run typecheck` covers them too. CI runs lint →
typecheck → tests → production build on every PR, beside the backend's
ruff → pytest → lockfile check and a Docker build that must run as non-root
and, on the same read-only filesystem `docker-compose.yml` uses, cut out a
real image with the baked rembg model and no network.

## Architecture

**Backend** — Python 3.12+ (3.14 in the image), FastAPI, async SQLAlchemy + aiosqlite:

```
src/headroom/
├── app.py                       # factory, lifespan, SPA serving, auth gate
├── auth.py                      # session/token guards + gate middleware
├── config.py                    # pydantic-settings (HEADROOM_*)
├── database.py                  # async engine + inline DDL migrations
├── models/                      # User, Case, Hat, HatColor, WearLog, Purchase,
│                                #  ColorwayEntry, ShareLink, ImportJob, …
├── routes/                      # health, public, auth, hats, cases, rooms,
│   │                            #  search, meta, settings, import_jobs, share,
│   │                            #  share_links, guest, ca_cert — plus _api
│   │                            #  (domain error → HTTP), _uploads (spooling),
│   │                            #  _shared, _background helpers
│   └── admin/                   # errors, backups, activity, reports, ebay,
│                                #  catalog, analysis, construction, prices,
│                                #  repricing, config, model_check — prefix +
│                                #  auth once
├── schemas/                     # Pydantic I/O, one module per route area
└── services/                    # the domain logic — 51 modules, among them:
    ├── hat_service.py           # every hat write (and its audit row)
    ├── errors.py                # NotFound / Conflict / Invalid, not HTTP codes
    ├── claude_analysis.py       # Claude Vision tool-use → structured result
    ├── model_check.py           # a model scored against confirmed receipts
    ├── background_removal.py    # rembg (ONNX) → transparent PNG
    ├── color_extraction.py      # mask-only colors + CIEDE2000 + palette
    ├── google_vision.py         # fallback brand via logo detection
    ├── melin_recap.py           # live resale median (Sharetribe public API)
    ├── repricing.py             # nightly re-price sweep, no Claude call
    ├── catalog_service.py       # colorway harvest, picker + validator
    ├── purchase_service.py      # receipt import, matching + linking
    ├── search_service.py        # text search + color-family search
    ├── auth_service.py          # argon2, sessions, rate limiting
    ├── passkey_service.py       # WebAuthn ceremonies
    ├── label_service.py         # QR label sheets, cases + hats (inline SVG)
    ├── tag_service.py           # What a QR/NFC tag points at, and the host in it
    ├── analysis_queue.py        # the one worker that drains photo analysis
    ├── hat_analysis_pipeline.py # upload → bg-removal → analyze → price
    ├── import_service.py        # restart-surviving bulk-import worker
    └── backup_service.py        # scheduled + on-demand tar.gz
```

**Frontend** — React 19, Vite, TypeScript, TanStack Query, react-router 8,
Vitest + Testing Library, oxlint, zero UI framework: a hand-rolled synthwave
design system (tokens, base styles, shared primitives, then one stylesheet
per area of the app), PWA-installable, a custom touch-friendly Combobox for
autocomplete, hand-rolled WebAuthn plumbing. No component library, no CSS
framework, no state-management dependency.

```
frontend/src/
├── pages/                       # one per route (SettingsPage is a composition
│                                #  root over components/settings/)
├── components/
│   ├── ui/                      # primitives: PageHeader, Panel, Switch,
│   │                            #  Segmented, StatusPill, Toast, Dialogs, …
│   ├── layout/                  # AppShell, TopNav, BottomNav, Footer
│   ├── common/                  # badges, swatches, modals, Combobox, errors
│   ├── cases/                   # case tile, collage, case form fields
│   ├── hats/                    # filter bar, hat rows, hat-form fields
│   ├── photos/                  # capture + cropper
│   ├── charts/                  # bar lists, donuts, time series, stat tiles
│   ├── share/                   # the signed-out share + guest views
│   └── settings/                # one card per Settings concern
├── lib/                         # query keys, cache invalidation, labels,
│                                #  formatting, hooks shared across pages
├── styles/                      # tokens.css, app.css, ui.css + areas/*.css
├── api/                         # typed fetch clients
├── types/                       # interfaces mirroring the Pydantic schemas
└── test/                        # Vitest setup + renderWithProviders
```

**Data model**: Rooms → Cases → Hats, plus Rooms → Hats for anything kept
out of a case. Cases are type-exclusive (regular or
beanie) with per-case capacity. Exactly one room is the **default** — new cases
go there and orphaned cases land there — so it's the only one that can't be
deleted; designate another room as default to free it up. Disposed hats keep
their history but free their slot.

---

## License

[GNU AGPL v3.0](LICENSE).
