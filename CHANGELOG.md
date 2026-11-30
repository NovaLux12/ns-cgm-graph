# Changelog

All notable changes to `ns-cgm-graph` are documented here. The project follows
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) for the **package**
version. The `version` string inside the module docstring tracks it.

## v0.2.2 — 2026-11-30

### Fixed

- **The trace palette collapsed under deuteranopia.** Simulated at severity 1.0
  (Machado et al. 2009), the shipped red (#e05252) and gold (#d4a64a) both
  became **olive** — CIEDE2000 difference 12.4, which on a 2px stroke is not a
  distinction. Red-green colour blindness affects roughly 6% of men, and the
  colour was presented as the fast signal.

  The replacement was selected by search, not taste: candidates scored on
  worst-case separation across normal/protan/deutan/tritan vision, WCAG contrast
  on the #0b0c10 background, and separation from the chart's own label text,
  with the in-range state required to be *quieter* than the high state so a
  steady trace never out-shouts an excursion.

  | role | was | now | contrast |
  |---|---|---|---|
  | low | `#e05252` | `#f4511e` | 5.62 |
  | in range | `#d4a64a` | `#6b7280` | 3.76 |
  | high | `#4a90d9` | `#38bdf8` | 9.12 |

  **Worst-case separation 12.4 -> 25.0**, a 2x improvement. Roles are preserved
  (low warm, high cool) so the chart still reads conventionally for the ~92%
  with normal colour vision, and height against the band carries the meaning
  without colour at all.

  A test asserts the measured worst case, with a companion test proving the old
  palette fails it — so a future "nicer colours" change cannot silently regress
  accessibility.

## v0.2.1 — 2026-11-30

### Fixed

- **The 70 mg/dL low boundary was off by one, so the trace colour contradicted
  the band label.** A reading of 70 mg/dL is 3.8889 mmol/L and *displays* as
  `3.9`, but a plain comparison against 3.9 painted it **red** on a band whose
  edge is labelled `3.9`. 180 divides exactly, so only the bottom edge was
  wrong. Now a reading that rounds to the boundary IS the boundary, and
  `stats()` uses the same tolerance as the colour helper, so the counts and the
  colours cannot disagree.

## v0.2.0 — 2026-11-30

The chart was 125 lines that drew a polyline and an average. This release makes
it say what it knows and stop implying what it does not.

### Fixed

- **The chart was drawn from the newest reading, not from now.** The x-axis
  ended at the last reading, so a CGM that stopped uploading an hour ago
  produced a full-width trace with no indication it had stopped. The axis is
  anchored to the wall clock: stale data leaves empty space at the right-hand
  edge, the footer gives the age, and the console line repeats it.
- **Readings outside the window were drawn at a negative x.** Server, bridge
  and client clocks differ, so a reading could arrive marginally before
  `now - hours` and be plotted off the left of the frame — invisible, but
  present in the file. Points are now filtered to the window, and a window with
  nothing in it is reported (`No readings in the last N h`) instead of written
  as an empty frame.
- **The y-axis rescaled to whatever data arrived.** Two quiet days plus one
  spike squashed the trace; a week of highs made 10 mmol/L look like a floor.
  The axis is fixed at 2–20 mmol/L and widens only when a reading would
  otherwise be clipped, so two charts can be compared.
- **A hole in the data was drawn as a straight line.** A 90-minute sensor gap
  was bridged by a segment nobody measured, reading as a slow drift. Readings
  more than 15 minutes apart now start a new segment.
- **The target band was hardcoded 3.9–10.0.** That is the international
  consensus default, not necessarily the range someone is managed to. The
  active profile's `target_low`/`target_high` are used when present, and the
  header states which range was drawn.
- **A `URLError` surfaced as a bare traceback.** Transport failures now report
  `cannot reach <url>: <reason>` and exit 2, distinguishable from exit 0 with
  no data. A non-JSON body is reported as such.
- **`count` was requested as a flat 10 000.** The server applies `count` as a
  silent hard cap; the request is now sized to the window with headroom.
- **The average label was correct but the axis had no unit.** The y-axis is
  labelled `mmol/L`, so the numbers cannot be read as mg/dL.

### Added

- **Threshold-coloured trace** — red below the target range, gold inside it,
  blue above — so the state of a reading is visible without reading a number,
  plus a dot on the newest reading.
- **Overnight shading** for local 00:00–06:00 and a dated marker at each
  midnight, in the profile's timezone. A dawn rise and a 03:00 low are the two
  features a uniform grid hides.
- **Labelled gridlines** at whole mmol/L and dashed threshold lines at the
  target edges.
- **A header summary** — `avg · min-max · TIR (range)` — and a footer carrying
  freshness, pump state and the reading count.
- **Pump state** from devicestatus when it exists: IOB, reservoir, battery,
  sensor hours remaining, SmartGuard mode. Absent on a CGM-only instance.
- **Duplicate timestamps collapsed** before plotting (two uploaders, or a
  device handover, would otherwise draw the same minute twice) and counted.
- **`--tz`** for explicit day boundaries, **`--timeout`**, and **`--version`**.
- **40 tests**, up from 11: window filtering, segment splitting, axis bounds,
  profile parsing, pump extraction, staleness wording, XML well-formedness,
  coordinate containment, and the empty/stale paths.

### Changed

- **807 lines → a pure `build_svg()`** taking everything it needs as arguments,
  with the network and the clock outside it. The tests can therefore assert on
  layout without a server, which is how the off-canvas coordinates were found.
- **`ns_get` raises `NightscoutError`** rather than calling `sys.exit`, so the
  module can be tested and embedded.
- **Output is 900×340**, up from 900×320, for the footer.

### Fixed (found by CI, after the above)

- **A 3.12-only f-string.** `f'{escape(f"{n["n"]} readings")}'` is PEP 701
  syntax, legal on 3.12+ and a **parse error** on 3.9–3.11 — so the whole suite
  failed to collect and never ran on those versions. A local Python 3.14 accepts
  it without complaint, which is exactly what the 3.9–3.13 matrix exists to
  catch. Replaced with `.format()`; both files now also pass
  `ast.parse(..., feature_version=(3, 9))`.

### Documentation

- README restructured around the project's one rule — **a chart is read at a
  glance, so looking right while being wrong is the failure mode** — with the
  four ways v0.1.0 broke it shown against what replaced them.
- **The disclaimer moved above the fold** with the clauses the T1D projects
  actually use: regulatory status, a **named failure mode and fallback** ("a
  chart that looks calm can be an hour stale"), no warranty, no affiliation.
- USER-GUIDE gained a troubleshooting tree and an explicit statement of what the
  chart will never tell you.
- Corrected the badge and the dev section, which both still claimed CI ran
  3.11–3.13 after the floor was added to the matrix.

## v0.1.0 — 2026-08-12

First release. Fetches recent Nightscout SGV entries and writes a 900×320 SVG:
one polyline, a green target band at 3.9–10.0 mmol/L, and an average label.
Python 3.9+, standard library only.
