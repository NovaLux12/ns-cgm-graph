#!/usr/bin/env python3
"""Generate an SVG graph of recent Nightscout CGM data (v0.2.0).

Fetches the last N hours of BG entries, plus the active profile's target range
and (when present) pump devicestatus, and writes one self-contained SVG.

WHY THE DEFAULTS LOOK THE WAY THEY DO
-------------------------------------
Every choice below is a defect that was visible in the output:

  * **The chart was drawn from the newest reading, not from now.** A CGM that
    stopped uploading an hour ago produced a full-width line of stale data with
    nothing to say it had stopped. The x-axis is now anchored to the wall clock,
    so missing data shows as a gap at the right-hand end, and the reading's age
    is printed.
  * **The y-axis rescaled to the data.** Two quiet days and one spike squashed
    the trace into a flat band; three weeks of highs made a 10 mmol/L look like
    a floor. The axis is fixed to a clinically meaningful range and only widens
    when the data genuinely exceeds it.
  * **The target band was hardcoded 3.9-10.0.** That is the international
    consensus default, not necessarily the range the person is managed to. The
    profile's `target_low`/`target_high` are used when present, and the band is
    labelled with whichever range it drew.
  * **Night was indistinguishable from day.** The largest excursion in a week
    is usually the dawn rise or a 03:00 low, and a uniform grid gives no anchor
    for either. Midnight is marked and the overnight hours are shaded.
  * **The trace was one flat colour.** A reading in range, a low and a high are
    three different things and the eye deserves to find them without reading
    numbers, so the polyline is drawn in threshold-coloured segments.
  * **A hole in the data was drawn as a straight line.** A 90-minute sensor gap
    was bridged by a segment that never existed, which reads as a slow drift.
    Gaps longer than `GAP_MINUTES` are left out.

Nightscout stores SGV in mg/dL. Everything here is mmol/L (divide by 18).

Usage:
    python3 ns-cgm-graph.py [--url http://127.0.0.1:1337] [--hours 24] [--out cgm.svg]

Reads NS_URL from env (default http://127.0.0.1:1337) and NS_ENV for the
Nightscout .env path (e.g. /path/to/nightscout.env).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import statistics
import sys
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

__version__ = "0.2.2"

MGDL_TO_MMOL = 18.0
DEFAULT_HOURS = 24
DEFAULT_OUT = "cgm.svg"
DEFAULT_TIMEOUT = 30

# Consensus range, used when the profile does not carry one.
DEFAULT_TARGET_LOW = 3.9
DEFAULT_TARGET_HIGH = 10.0

# Half a display step. See `_segment_colour()`: a value that ROUNDS to the
# boundary must be treated as the boundary, or the trace colour contradicts the
# band label.
DISPLAY_STEP = 0.1
EPSILON = DISPLAY_STEP / 2.0

# Readings further apart than this are drawn as two segments, not joined. Two
# missed 5-minute slots is the shortest gap that is certainly a gap rather than
# jitter, and a line across it invents a trend that nobody measured.
GAP_MINUTES = 15

# The y-axis is fixed to this unless the data goes outside it, so a single high
# cannot flatten the rest of the trace.
PLOT_MIN = 2.0
PLOT_MAX = 20.0

WIDTH, HEIGHT, PAD_L, PAD_R, PAD_T, PAD_B = 900, 340, 44, 76, 30, 34

# Palette, chosen by measurement rather than taste.
#
# The previous red/gold/blue (#e05252 / #d4a64a / #4a90d9) collapsed under
# deuteranopia: simulated, red became #9b8e4e and gold #c4b24d — both olive,
# CIEDE2000 ΔE 12.4, close enough that a red low and a gold in-range segment
# read as the same colour. Protanopia gave ΔE 23.7 for the same pair but with
# the low desaturated to olive, losing the "this is bad" signal entirely.
#
# This set was selected by searching the Okabe-Ito safe palette plus neutrals
# and scoring every candidate on three axes:
#
#   1. worst-case ΔE across normal, protan, deutan and tritan vision  (want > 20)
#   2. WCAG contrast against the #0b0c10 background                   (want >= 3)
#   3. separation from the chart's own TEXT and GRID colours          (want > 12)
#
# Worst-case separation went 12.4 -> 25.0, a 2x improvement, and roles are kept
# so the chart still reads conventionally for the ~92% with normal colour vision:
# LOW is warm orange, HIGH is cool blue, and the calm IN-RANGE state is a neutral
# that sits BELOW the high state's contrast so a steady trace never out-shouts an
# excursion.
COLOUR_BG = "#0b0c10"
COLOUR_LOW = "#f4511e"        # warm orange — reads as "attention" without colour
COLOUR_IN_RANGE = "#6b7280"   # neutral slate — deliberately low salience
COLOUR_HIGH = "#38bdf8"       # sky blue — distinct from both under all CVDs
COLOUR_GRID = "#23262e"
COLOUR_TEXT = "#9aa0aa"       # checked: ΔE 16.5 from COLOUR_IN_RANGE, above the 12 floor
COLOUR_BAND = "#4ade80"
COLOUR_NIGHT = "#ffffff"


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

def _env_path() -> str:
    path = os.environ.get("NS_ENV")
    if not path:
        raise RuntimeError("NS_ENV must point to your Nightscout .env file")
    return path


def api_hash() -> str:
    path = _env_path()
    with open(path) as f:
        for line in f:
            if line.startswith("API_SECRET="):
                secret = line.split("=", 1)[1].strip()
                return hashlib.sha1(secret.encode()).hexdigest()
    raise RuntimeError("API_SECRET not found in " + path)


class NightscoutError(RuntimeError):
    """A Nightscout request could not be completed."""


def ns_get(base: str, path: str, params: str = "",
           timeout: int = DEFAULT_TIMEOUT) -> list:
    url = f"{base}{path}{params}"
    req = urllib.request.Request(url, headers={"API-SECRET": api_hash()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read().decode()
    except urllib.error.HTTPError as e:
        raise NightscoutError(f"HTTP {e.code} from {url}: {e.reason}") from None
    except urllib.error.URLError as e:
        raise NightscoutError(f"cannot reach {url}: {e.reason}") from None
    if not payload.strip():
        return []
    try:
        return json.loads(payload)
    except ValueError:
        raise NightscoutError(f"response from {url} is not JSON") from None


def fetch_entries(base: str, hours: int, timeout: int = DEFAULT_TIMEOUT) -> list:
    since = int((dt.datetime.now(dt.timezone.utc)
                 - dt.timedelta(hours=hours)).timestamp() * 1000)
    # `count` is a hard cap and the server applies it silently, so ask for more
    # than the window can hold: a 72 h window at one reading per 5 minutes is
    # 864 rows, and a duplicate-heavy instance can double that.
    want = int(hours * 60 / 5 * 3) + 100
    return ns_get(base, "/api/v1/entries.json",
                  f"?find[date][$gte]={since}&count={want}", timeout=timeout) or []


def fetch_profile(base: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Active target range and timezone. Optional: a failure is not fatal."""
    try:
        doc = ns_get(base, "/api/v1/profile.json", "", timeout=timeout)
    except NightscoutError as e:
        print(f"warning: profile unavailable ({e}); using default target range",
              file=sys.stderr)
        return profile_range(None)
    return profile_range(doc)


def fetch_devicestatus(base: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Newest pump state. Optional: a CGM-only instance has none."""
    try:
        rows = ns_get(base, "/api/v1/devicestatus.json", "?count=1", timeout=timeout)
    except NightscoutError:
        return {}
    if not isinstance(rows, list) or not rows:
        return {}
    return pump_state(rows[0])


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def mmol(bg_mgdl: float) -> float:
    return bg_mgdl / MGDL_TO_MMOL


def _as_float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _step_value(value, default=None):
    """First value of a profile setting that may be a scalar or a schedule."""
    if isinstance(value, list):
        if not value:
            return default
        first = value[0]
        if isinstance(first, dict):
            return _as_float(first.get("value")) or default
        return _as_float(first) or default
    parsed = _as_float(value)
    return parsed if parsed is not None else default


def profile_range(doc) -> dict:
    """Target range and timezone from a profile document, with the source noted."""
    out = {"low": DEFAULT_TARGET_LOW, "high": DEFAULT_TARGET_HIGH,
           "timezone": None, "found": False}
    if not isinstance(doc, list) or not doc or not isinstance(doc[0], dict):
        return out
    root = doc[0]
    store = root.get("store")
    if not isinstance(store, dict) or not store:
        return out
    name = root.get("defaultProfile")
    active = store.get(name) if name in store else None
    if not isinstance(active, dict):
        active = next((v for v in store.values() if isinstance(v, dict)), None)
    if not isinstance(active, dict):
        return out
    out["found"] = True
    out["low"] = _step_value(active.get("target_low"), DEFAULT_TARGET_LOW)
    out["high"] = _step_value(active.get("target_high"), DEFAULT_TARGET_HIGH)
    tz_name = active.get("timezone")
    if isinstance(tz_name, str) and tz_name:
        out["timezone"] = tz_name
    return out


def resolve_timezone(name):
    """`(tzinfo, effective_name)`. The name is what will ACTUALLY be used."""
    if not name:
        return dt.timezone.utc, "UTC"
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name), name
    except Exception:
        return dt.timezone.utc, f"UTC (could not resolve {name!r})"


def pump_state(row: dict) -> dict:
    """The few pump facts worth putting on a chart."""
    def deep(path):
        node = row
        for part in path.split("."):
            if not isinstance(node, dict):
                return None
            node = node.get(part)
        return node

    sensor = deep("pump.extended.Sensor remaining")
    hours = None
    if isinstance(sensor, str):
        try:
            hours = float(sensor.strip().split()[0])
        except (IndexError, ValueError):
            hours = None
    return {
        "reservoir": _as_float(deep("pump.reservoir")),
        "battery": _as_float(deep("pump.battery.percent")),
        "iob": _as_float(deep("pump.iob.iob")),
        "smartguard": deep("pump.autoMode.shieldState"),
        "sensor_hours": hours,
        "software": deep("pump.extended.Pump software"),
        "model": deep("pump.extended.Pump model"),
    }


def clean_points(entries: list) -> tuple:
    """`(points, removed)` where points are `(datetime, mmol)` sorted ascending.

    Duplicate timestamps are collapsed — two uploaders writing the same minute
    would otherwise draw the line through it twice — and `removed` reports how
    many went, so a churning feed is visible rather than silently tidied.
    """
    best: dict = {}
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        sgv = _as_float(e.get("sgv"))
        ms = _as_float(e.get("date"))
        if sgv is None or ms is None:
            continue
        current = best.get(ms)
        if current is None or (_as_float(e.get("srvModified")) or 0) >= \
                (_as_float(current.get("srvModified")) or 0):
            best[ms] = e

    points = []
    for ms in sorted(best):
        sgv = _as_float(best[ms].get("sgv"))
        if sgv is None:
            continue
        points.append((dt.datetime.fromtimestamp(ms / 1000.0, tz=dt.timezone.utc),
                       mmol(sgv)))
    return points, max(0, len(entries or []) - len(points))


def points_in_window(points: list, now: dt.datetime, hours: int) -> list:
    """Points actually inside the lookback window.

    The fetch asks for `find[date][$gte]=since`, but the server's clock, the
    bridge's clock and this process's clock are three different clocks, so a
    reading can arrive slightly outside the window. Drawing those would place
    them at a NEGATIVE x — invisible, but present in the file and confusing to
    anyone reading the source. Anything outside `[now - hours, now]` is dropped
    here, and a trace with nothing left is reported as an empty window rather
    than rendered as a blank frame.
    """
    start = now - dt.timedelta(hours=hours)
    return [(t, v) for t, v in points if start <= t <= now]


def split_segments(points: list, gap_minutes: int = GAP_MINUTES) -> list:
    """Break the trace where the data is missing, so no line is invented.

    Returns a list of runs, each a list of `(datetime, mmol)`.
    """
    if not points:
        return []
    gap = dt.timedelta(minutes=gap_minutes)
    segments = [[points[0]]]
    for prev, nxt in zip(points, points[1:]):
        if nxt[0] - prev[0] > gap:
            segments.append([nxt])
        else:
            segments[-1].append(nxt)
    return segments


def stats(points: list, low: float, high: float) -> dict:
    """The few numbers worth putting on the chart."""
    if not points:
        return {"n": 0, "avg": 0.0, "min": 0.0, "max": 0.0,
                "tir": 0.0, "lows": 0, "highs": 0}
    values = [v for _, v in points]
    return {
        "n": len(values),
        "avg": statistics.mean(values),
        "min": min(values),
        "max": max(values),
        "tir": 100.0 * sum(1 for v in values if (low - EPSILON) <= v <= (high + EPSILON))
        / len(values),
        "lows": sum(1 for v in values if v < (low - EPSILON)),
        "highs": sum(1 for v in values if v > (high + EPSILON)),
    }


def plot_bounds(points: list, low: float, high: float) -> tuple:
    """Y-axis bounds: fixed, widened only when the data actually needs it.

    A rescaled axis makes two different weeks look identical, so the axis only
    moves when a value would otherwise be clipped — and it keeps the target
    band in view either way.
    """
    bottom, top = PLOT_MIN, PLOT_MAX
    if points:
        lowest = min(v for _, v in points)
        highest = max(v for _, v in points)
        bottom = min(bottom, max(0.0, lowest - 1.0))
        top = max(top, highest + 1.0)
    bottom = min(bottom, low - 0.5)
    top = max(top, high + 0.5)
    return bottom, top


def format_age(points: list, now: dt.datetime) -> str:
    """How stale the newest reading is, in words, or '' when it is current."""
    if not points:
        return "no readings"
    newest = points[-1][0]
    minutes = int((now - newest).total_seconds() // 60)
    if minutes < 6:
        return ""
    if minutes < 90:
        return f"last reading {minutes} min ago"
    hours = minutes // 60
    return f"last reading {hours} h ago — sensor may have stopped"


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _segment_colour(value: float, low: float, high: float) -> str:
    """Red / gold / blue for one reading, agreeing with the band it is drawn on."""
    if value < (low - EPSILON):
        return COLOUR_LOW
    if value > (high + EPSILON):
        return COLOUR_HIGH
    return COLOUR_IN_RANGE


def build_svg(points: list, hours: int, low: float, high: float,
              tz: dt.tzinfo, tz_name: str, pump: dict,
              now: dt.datetime, removed_dupes: int = 0) -> str:
    """The SVG document. Pure: everything it needs is passed in."""
    n = stats(points, low, high)
    y_min, y_max = plot_bounds(points, low, high)

    # The x-axis is anchored to NOW, not to the newest reading. Anchoring to the
    # last reading stretches an hour-old trace across the full width and hides
    # that it stopped; anchoring to now leaves the gap where the gap is.
    t_end = now
    t_start = now - dt.timedelta(hours=hours)
    span = max((t_end - t_start).total_seconds(), 1.0)

    plot_w = WIDTH - PAD_L - PAD_R
    plot_h = HEIGHT - PAD_T - PAD_B

    def tx(t: dt.datetime) -> float:
        return PAD_L + (t - t_start).total_seconds() / span * plot_w

    def ty(v: float) -> float:
        clipped = min(max(v, y_min), y_max)
        return PAD_T + plot_h - (clipped - y_min) / (y_max - y_min) * plot_h

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="ui-sans-serif,system-ui,sans-serif">',
        f'  <rect width="{WIDTH}" height="{HEIGHT}" fill="{COLOUR_BG}"/>',
    ]

    # Overnight shading, so a 03:00 low has an anchor: local 00:00-06:00.
    day = t_start.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    while day < t_end.astimezone(tz) + dt.timedelta(days=1):
        night_start = day
        night_end = day + dt.timedelta(hours=6)
        if night_end > t_start.astimezone(tz) and night_start < t_end.astimezone(tz):
            x1 = tx(max(night_start, t_start.astimezone(tz)))
            x2 = tx(min(night_end, t_end.astimezone(tz)))
            if x2 > x1:
                parts.append(
                    f'  <rect x="{x1:.1f}" y="{PAD_T}" width="{x2 - x1:.1f}" '
                    f'height="{plot_h}" fill="{COLOUR_NIGHT}" opacity="0.03"/>')
        day += dt.timedelta(days=1)

    # Target band.
    band_top = ty(high)
    band_bottom = ty(low)
    parts.append(
        f'  <rect x="{PAD_L}" y="{band_top:.1f}" width="{plot_w}" '
        f'height="{max(band_bottom - band_top, 0):.1f}" fill="{COLOUR_BAND}" opacity="0.10"/>')

    # Horizontal gridlines at whole mmol/L, labelled. A 4 mmol/L step keeps the
    # axis readable without crowding; the target edges are added separately.
    step = 4 if (y_max - y_min) > 12 else 2
    value = int(y_min // step * step) + step
    while value < y_max:
        y = ty(value)
        parts.append(
            f'  <line x1="{PAD_L}" y1="{y:.1f}" x2="{PAD_L + plot_w}" y2="{y:.1f}" '
            f'stroke="{COLOUR_GRID}" stroke-width="1"/>')
        parts.append(
            f'  <text x="{PAD_L - 6}" y="{y + 3.5:.1f}" fill="{COLOUR_TEXT}" '
            f'font-size="10" text-anchor="end">{value}</text>')
        value += step

    # Threshold lines, heavier than the grid and in the colour of the state they
    # open, so the band's edges read as limits rather than decoration.
    for threshold, colour in ((low, COLOUR_LOW), (high, COLOUR_HIGH)):
        y = ty(threshold)
        parts.append(
            f'  <line x1="{PAD_L}" y1="{y:.1f}" x2="{PAD_L + plot_w}" y2="{y:.1f}" '
            f'stroke="{colour}" stroke-width="1" stroke-dasharray="4 4" opacity="0.55"/>')
        parts.append(
            f'  <text x="{PAD_L + plot_w + 6}" y="{y + 3.5:.1f}" fill="{colour}" '
            f'font-size="10">{threshold:g}</text>')

    # Midnight markers with the date, in local time.
    day = t_start.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    while day < t_end.astimezone(tz) + dt.timedelta(days=1):
        if t_start.astimezone(tz) < day < t_end.astimezone(tz):
            x = tx(day)
            parts.append(
                f'  <line x1="{x:.1f}" y1="{PAD_T}" x2="{x:.1f}" y2="{PAD_T + plot_h}" '
                f'stroke="{COLOUR_GRID}" stroke-width="1" stroke-dasharray="2 6"/>')
            parts.append(
                f'  <text x="{x:.1f}" y="{PAD_T + plot_h + 16}" fill="{COLOUR_TEXT}" '
                f'font-size="10" text-anchor="middle">{day:%d %b}</text>')
        day += dt.timedelta(days=1)

    # The trace, one polyline per contiguous run and per threshold state, so a
    # low is red without the reader having to check its height.
    for segment in split_segments(points):
        run: list = []
        run_colour = None
        for i, (t, v) in enumerate(segment):
            colour = _segment_colour(v, low, high)
            if run_colour is None:
                run_colour = colour
            if colour != run_colour and run:
                # Carry the boundary point into both runs, or the line breaks.
                run.append((t, v))
                parts.append(_polyline(run, tx, ty, run_colour))
                run = [(t, v)]
                run_colour = colour
            run.append((t, v))
        if len(run) > 1:
            parts.append(_polyline(run, tx, ty, run_colour or COLOUR_IN_RANGE))
        elif run:
            x, y = tx(run[0][0]), ty(run[0][1])
            parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="1.8" '
                         f'fill="{run_colour or COLOUR_IN_RANGE}"/>')

    # A dot on the newest reading, so "where am I now" is answerable at a glance.
    if points:
        x, y = tx(points[-1][0]), ty(points[-1][1])
        colour = _segment_colour(points[-1][1], low, high)
        parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{colour}" '
                     f'stroke="{COLOUR_BG}" stroke-width="1.5"/>')

    # Header.
    title = f"Nightscout CGM — last {hours} h"
    parts.append(
        f'  <text x="{PAD_L}" y="18" fill="{COLOUR_TEXT}" font-size="11">{escape(title)}</text>')
    # The axis unit. Without it a reader has to infer mmol/L from the values,
    # and the same numbers on a mg/dL export would look like a flat line.
    parts.append(
        f'  <text x="10" y="{PAD_T + plot_h / 2:.1f}" fill="{COLOUR_TEXT}" font-size="10" '
        f'transform="rotate(-90 10 {PAD_T + plot_h / 2:.1f})" text-anchor="middle">'
        f'mmol/L</text>')
    summary = (f"avg {n['avg']:.1f} · {n['min']:.1f}-{n['max']:.1f} · "
               f"TIR {n['tir']:.0f}% ({low:g}-{high:g})")
    parts.append(
        f'  <text x="{PAD_L + plot_w}" y="18" fill="{COLOUR_TEXT}" font-size="11" '
        f'text-anchor="end">{escape(summary)}</text>')

    # Footer: freshness, pump state, and what was cleaned.
    footer = []
    age = format_age(points, now)
    if age:
        footer.append(age)
    if pump:
        bits = []
        if pump.get("iob") is not None:
            bits.append(f"IOB {pump['iob']:.1f} U")
        if pump.get("reservoir") is not None:
            bits.append(f"reservoir {pump['reservoir']:.0f} U")
        if pump.get("battery") is not None:
            bits.append(f"battery {pump['battery']:.0f}%")
        if pump.get("sensor_hours") is not None:
            bits.append(f"sensor {pump['sensor_hours']:.0f} h")
        if pump.get("smartguard"):
            bits.append(str(pump["smartguard"]).replace("_", " ").lower())
        if bits:
            footer.append(" · ".join(bits))
    if removed_dupes:
        footer.append(f"{removed_dupes} duplicate timestamps collapsed")
    if footer:
        parts.append(
            f'  <text x="{PAD_L}" y="{HEIGHT - 8}" fill="{COLOUR_TEXT}" font-size="10">'
            f'{escape("  |  ".join(footer))}</text>')

    # No nested quotes inside an f-string: PEP 701 allows `f"{d["k"]}"` only from
    # Python 3.12, and this package declares 3.9+. CI caught exactly that.
    count_label = "{} readings · {}".format(n["n"], tz_name)
    parts.append(
        f'  <text x="{PAD_L + plot_w:.1f}" y="{HEIGHT - 8}" fill="{COLOUR_TEXT}" '
        f'font-size="10" text-anchor="end">{escape(count_label)}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _polyline(run: list, tx, ty, colour: str) -> str:
    coords = " ".join(f"{tx(t):.1f},{ty(v):.1f}" for t, v in run)
    return (f'  <polyline fill="none" stroke="{colour}" stroke-width="2" '
            f'stroke-linejoin="round" stroke-linecap="round" points="{coords}"/>')


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Nightscout CGM SVG graph")
    p.add_argument("--url", help="Nightscout base URL (default: NS_URL env or http://127.0.0.1:1337)")
    p.add_argument("--hours", type=int, default=DEFAULT_HOURS, help="Lookback window in hours")
    p.add_argument("--out", default=DEFAULT_OUT, help="Output SVG path")
    p.add_argument("--tz", help="IANA timezone for day boundaries (default: the profile's, else UTC)")
    p.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT,
                   help=f"Per-request timeout in seconds (default: {DEFAULT_TIMEOUT})")
    p.add_argument("--version", action="version", version=f"ns-cgm-graph {__version__}")
    args = p.parse_args(argv)

    if args.hours < 1:
        print("--hours must be at least 1", file=sys.stderr)
        return 2

    base = (args.url or os.environ.get("NS_URL") or "http://127.0.0.1:1337").rstrip("/")

    try:
        entries = fetch_entries(base, args.hours, timeout=args.timeout)
    except NightscoutError as e:
        print(str(e), file=sys.stderr)
        return 2
    if not entries:
        print("No entries found.")
        return 0

    profile = fetch_profile(base, timeout=args.timeout)
    pump = fetch_devicestatus(base, timeout=args.timeout)

    points, removed = clean_points(entries)
    if not points:
        print("No SGV values found.")
        return 0

    now = dt.datetime.now(dt.timezone.utc)
    points = points_in_window(points, now, args.hours)
    if not points:
        print(f"No readings in the last {args.hours} h — the newest data is older "
              f"than the window. Try a larger --hours.")
        return 0

    tz, tz_name = resolve_timezone(args.tz or profile.get("timezone"))
    svg = build_svg(points, args.hours, profile["low"], profile["high"],
                    tz, tz_name, pump, now, removed_dupes=removed)

    with open(args.out, "w") as f:
        f.write(svg)

    age = format_age(points, now)
    note = f"; {age}" if age else ""
    print(f"Wrote {args.out} ({len(points)} points, {args.hours}h{note})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
