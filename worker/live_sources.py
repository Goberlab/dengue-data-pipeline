"""Choose the live district source. Sala Diaria is recorded as daily advance only."""

from __future__ import annotations

import os
from pathlib import Path

from .archive import latest_capture
from .daily_archive import latest_accepted
from .quality import failures
from .weather import event


def daily_root() -> Path | None:
    raw = os.environ.get("DENGUE_DAILY_CAPTURES")
    return Path(raw) if raw else None


def _usable(capture: dict | None, previous: dict | None) -> tuple[dict | None, list[str]]:
    if capture is None:
        return None, ["unavailable"]
    problems = list(capture.get("defects") or [])
    problems.extend(failures(capture, previous=previous))
    if problems:
        return None, problems
    return capture, []


def select_live_capture(archive, before, *, previous=None, root: Path | None = None):
    """Return a quality-passing capture. Record every rejected source and its cause."""
    root = daily_root() if root is None else root
    reasons = []
    chosen = None
    # Sala Diaria is the daily advance layer. It does not replace Observatorio
    # in the district panel used for training.
    daily_observatorio = latest_accepted(root, "observatorio") if root else None
    usable, problems = _usable(daily_observatorio, previous)
    if usable is not None:
        chosen = usable
    else:
        if daily_observatorio is not None or root:
            reasons.append({"source": "observatorio", "problems": problems})
            event("live-source-rejected", source="observatorio", problems=problems)
        for source in ("sala_diaria", "metaxenicas"):
            capture = latest_accepted(root, source) if root else None
            reasons.append(
                {
                    "source": source,
                    "problems": ["daily advance layer; not a panel district source"],
                    "quality_ok": bool(capture and capture.get("quality_ok")),
                }
            )
            event(
                "daily-advance-recorded",
                source=source,
                available=capture is not None,
                quality_ok=bool(capture and capture.get("quality_ok")),
            )
    if chosen is None:
        observatorio = latest_capture(archive, before) if archive else None
        if observatorio is None:
            event("live-source-rejected", source="observatorio", problems=["unavailable"])
            return None
        observatorio = dict(observatorio)
        observatorio.setdefault("source", "observatorio")
        observatorio.setdefault("has_case_class", True)
        observatorio.setdefault("cut_at", observatorio.get("fecha_corte"))
        usable, problems = _usable(observatorio, previous)
        if usable is None:
            reasons.append({"source": "observatorio", "problems": problems})
            event("live-source-rejected", source="observatorio", problems=problems)
            raise ValueError("Observatorio capture failed quality: " + "; ".join(problems))
        chosen = usable
    chosen = dict(chosen)
    chosen["fallback_reasons"] = reasons
    if reasons:
        event(
            "live-source-fallback",
            source=chosen["source"],
            reasons=reasons,
            cut=chosen["cut"],
        )
    else:
        event("live-source-selected", source=chosen["source"], cut=chosen["cut"])
    return chosen
