"""Background removal for hat photos using rembg (ONNX-based).

The default model is `isnet-general-use`. It used to be `u2netp` (4.7MB), chosen
for Pi-friendliness, but that model's low capacity loses *thin protruding
structures* — and a hat is mostly one blob (the crown) with exactly one thin
protrusion (the bill). u2netp reliably kept the crown and trimmed the bill,
producing cutouts of hats with no brim.

The cost is size and time: ~179MB and a slower inference. That became an
acceptable trade once analysis moved off the request path into
`analysis_queue` — nothing is waiting on it, so accuracy beats latency here.
Set `HEADROOM_REMBG_MODEL` to go back ('u2netp', 'silueta') or heavier
('birefnet-general'); the Docker image pre-caches whatever `REMBG_MODEL` names.

Concurrency: rembg sessions wrap an `onnxruntime.InferenceSession`, which is
thread-safe for `Run()` calls when invoked through `asyncio.to_thread`. Calls
are nonetheless bounded by a semaphore, default ONE at a time.

An earlier version held an `asyncio.Lock` here; it was removed on the grounds
that serializing "defeats the entire reason to offload to a thread". That
argument weighed throughput and omitted memory, and it also mis-stated the
topology: the callers are the two single-consumer workers (`analysis_queue`
and `import_service`) plus the photo routes' inline fallback in
`routes/hats.py`, which runs the same pipeline when no worker is draining the
queue — so dropping the lock bought a few-fold throughput at most, on work
nothing is waiting for. What it cost was a multiple of peak memory, on
a Raspberry Pi, for the largest allocation the process makes (a ~179 MB model
plus a full-resolution decode). Nothing waits on this work — it moved off the
request path precisely so latency stopped mattering — so trading that
throughput back for a bounded footprint is the right way round.

`HEADROOM_REMBG_CONCURRENCY` raises the bound for anyone running this on real
hardware.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
from pathlib import Path

from PIL import Image

from headroom.config import env_int, env_str
from headroom.services import locks

logger = logging.getLogger(__name__)

# onnxruntime's Linux build carries Microsoft's telemetry, on by default (in
# 1.30, which Headroom shipped from 2.79.1, and 1.32): every rembg session
# reports to Microsoft. Headroom talks only
# to services its owner configured. The image sets this too (Dockerfile, `base`
# stage); this is the bare-metal copy, set at import so it precedes both rembg
# imports below (`_import_rembg`, `_get_session`) — onnxruntime reads it when
# its first session's environment is created. `setdefault`, so an operator who
# exports it otherwise is left alone.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

# Read at import: the model is baked into the image at build time (the
# REMBG_MODEL build arg), so it cannot usefully change under a running process.
_MODEL_NAME = env_str("HEADROOM_REMBG_MODEL", "isnet-general-use")
_session = None


def _init_lock() -> asyncio.Lock:
    """Held ONLY around lazy session creation, not around inference.

    The session itself is reentrant once initialized. Per event loop
    (`locks.loop_lock`): this was a module-level `asyncio.Lock()`, which binds
    to the first loop that makes it wait, so a second loop contending it — the
    next test, or an `asyncio.run` on a worker thread — raised "bound to a
    different event loop" instead of loading the model.
    """
    return locks.loop_lock("rembg-init")


def _concurrency() -> int:
    """Bound on concurrent inferences.

    Read when the running loop's semaphore is first created (see
    `_get_inference_sem`); every later caller on that loop must agree, which
    in production — one loop, an environment that does not change — it does.
    """
    return max(1, env_int("HEADROOM_REMBG_CONCURRENCY", 1))


def _get_inference_sem() -> asyncio.Semaphore:
    """How many inferences may be in flight at once, across ALL callers.

    From `locks.loop_semaphore`, one per event loop. A lazily created
    module-level semaphore only moved the moment it bound to a loop — the
    first one to contend it — and every other loop then raised on it.
    """
    return locks.loop_semaphore("rembg-inference", _concurrency())


def _get_session():
    """Lazy import + lazy session creation. rembg pulls onnxruntime on import."""
    global _session
    if _session is None:
        from rembg import new_session  # noqa: PLC0415 — defer heavy import
        _session = new_session(_MODEL_NAME)
    return _session


# Alpha below the floor is background; at or above the ceiling the model was
# confident. Everything between is stretched up to opaque rather than judged.
# The ceiling is 128 on purpose — that is where rembg's own `post_process_mask`
# put its cutoff, so this is the same boundary used to *keep* pixels instead of
# to delete them.
_ALPHA_FLOOR = 25
_ALPHA_CEIL = 128


def _harden_alpha(cut):
    """Make a soft mask opaque without throwing away what it was unsure about.

    A saliency model returns confidence per pixel, and the hat's thin bill is
    exactly where it is least sure. Two ways to read that mask, and the obvious
    one is a trap:

    * Use it raw and mid-confidence regions render semi-transparent, so the hat
      looks washed out — "ghosted" — against the near-black canvas.
    * Binarize it (rembg's `post_process_mask`: blur, then threshold at 127) and
      the ghosting goes, but every pixel the model was less than ~50% sure about
      is *deleted*. Measured on a synthetic brim: at confidence 128 about 76% of
      it survives, at 120 that collapses to 6%, and by 40 the brim is gone
      entirely. That turns "faint bill" into "no bill" — worse than the problem
      it fixes, and indistinguishable from the low-capacity-model bug we changed
      the default model to avoid.

    So ramp instead of threshold: clearly-background pixels go to zero, and
    anything above that is scaled up to opaque. A brim the model saw at 39%
    opacity comes out at 73% — present and solid rather than ghosted or gone.
    """
    if cut.mode != "RGBA":
        return cut

    import numpy as np  # noqa: PLC0415 — heavy, and only this path needs it: kept off the boot path like rembg

    alpha = np.asarray(cut.getchannel("A"), dtype=np.float32)
    ramped = np.clip((alpha - _ALPHA_FLOOR) / (_ALPHA_CEIL - _ALPHA_FLOOR), 0.0, 1.0)
    cut.putalpha(Image.fromarray((ramped * 255.0).astype(np.uint8), mode="L"))
    return cut


def _remove_sync(input_path: Path, output_path: Path) -> Path:
    from rembg import remove  # noqa: PLC0415 — deferred heavy import, same reason as `new_session` above

    session = _get_session()
    with Image.open(input_path) as src:
        # rembg works best from RGBA / RGB Pillow images
        if src.mode not in ("RGB", "RGBA"):
            src = src.convert("RGBA")
        cut = _harden_alpha(remove(src, session=session))

    final_path = output_path.with_suffix(".png")
    cut.save(final_path, "PNG", optimize=True)
    return final_path


async def remove_background(input_path: Path, output_path: Path) -> Path | None:
    """Run rembg in a worker thread; return new path or None on failure.

    First call serializes briefly while the ONNX session loads (under
    `_init_lock()`). Inference then runs under `_get_inference_sem()`, which
    bounds how many of these can be resident at once across every caller —
    both background workers and the routes' inline fallback reach this
    function, and nothing else stops them arriving together.
    """
    try:
        # Init the session under a lock to avoid two concurrent first-callers
        # creating two sessions and racing on the model file.
        if _session is None:
            async with _init_lock():
                if _session is None:
                    await asyncio.to_thread(_get_session)
        async with _get_inference_sem():
            return await asyncio.to_thread(_remove_sync, input_path, output_path)
    except Exception as exc:  # noqa: BLE001 — surface to caller, never crash upload
        # ERROR, not WARNING: the hat keeps its photo, background and all, and
        # the analysis that follows still reports `ok` — this line is the only
        # place the failure is written down. At WARNING it was easy to read as
        # noise, and every cutout failed for six weeks unnoticed.
        logger.error("Background removal failed for %s: %s", input_path, exc)
        return None


def _import_rembg() -> None:
    """The import IS the work: `rembg.bg` imports pymatting, which compiles."""
    importlib.import_module("rembg.bg")


async def warm_up() -> bool:
    """Import rembg once at boot, in a thread: compile now, and fail loudly now.

    Importing rembg imports pymatting, whose numba kernels carry explicit
    signatures and therefore compile AT IMPORT — about two minutes on a Pi.
    numba must be able to write a cache to do that, which is why the
    Dockerfile sets `NUMBA_CACHE_DIR`: it writes beside the source by default,
    the venv is root-owned on a read-only root filesystem, and with nowhere
    to write numba refuses to compile at all ("cannot cache function ... no
    locator available"). From 2.79.0 to 2.83.1 that made every cutout fail,
    logged at WARNING per photo and nowhere else. The cache is on the tmpfs
    (it is executable code, so it must not persist), so the compile is paid
    once per container start.

    Doing it here moves both halves of that off the owner's uploads: the
    compile no longer stalls the first cutout after a restart, and a broken
    import is an ERROR at boot instead of a quiet degrade per photo.
    The ONNX session is NOT created — that is the 179 MB model, which stays
    lazy (`_get_session`) so an install that never uploads never holds it.

    Returns whether cutouts can run. Never raises.
    """
    try:
        await asyncio.to_thread(_import_rembg)
    except Exception as exc:  # noqa: BLE001 — boot must not fail on it; the log is the alarm
        logger.error("Background removal is unavailable — cutouts will fail: %s", exc)
        return False
    logger.info("Background removal ready (rembg model %s)", _MODEL_NAME)
    return True
