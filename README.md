# ns-cgm-graph

[![CI](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/ci.yml/badge.svg)](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/ci.yml) [![Release](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/release.yml/badge.svg)](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/release.yml) [![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/) [![Python 3.9-3.13](https://img.shields.io/badge/tested-3.9%E2%80%933.13-green)](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/ci.yml) [![Runtime deps](https://img.shields.io/badge/runtime%20deps-none-success)](pyproject.toml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **Part of [Loopwise Health](https://loopwise.uk)** — open diabetes infrastructure (CareLink bridge, Nightscout MCP, reporting toolkit) plus a Claude-powered layer for briefs, reports, and triage.

Draw your last *N* hours of Nightscout CGM data as **one self-contained SVG**.
**One file. No dependencies. Python standard library only.**

```bash
python3 ns-cgm-graph.py --hours 24 --out cgm.svg
```

> [!IMPORTANT]
> **Not a medical device.** No regulatory body has approved this tool. It draws
> what your Nightscout holds; it does not interpret a reading, annotate a dose,
> or recommend anything.
>
> **Do not rely on it as your only way of knowing your glucose.** It renders
> data written by other software, and a chart that looks calm can be an hour
> stale. Read the footer.
>
> Provided without warranty or support of any kind. Not affiliated with or
> endorsed by Medtronic, Dexcom, Abbott or Nightscout.

---

## The one rule

**A chart is read at a glance, so looking right while being wrong is the failure
mode.** Every design decision here follows from that.

v0.1.0 broke the rule four ways at once, and none were caught by its tests:

```mermaid
flowchart TB
    subgraph wrong["What v0.1.0 drew"]
        W1["A trace that ended at the newest<br/>READING, not at now — so a sensor<br/>that died an hour ago filled<br/>the frame and looked live"]
        W2["A 90-minute gap bridged by a<br/>straight line nobody measured"]
        W3["Points outside the window at a<br/>negative x — invisible, but in the file"]
        W4["A y-axis rescaled to the data, so<br/>a quiet day and a spiky one<br/>looked identical"]
    end

    subgraph right["What it draws now"]
        R1["Axis anchored to the wall clock.<br/>Silence at the end is silence<br/>in the frame, and the footer<br/>says how old the last reading is"]
        R2["Gaps longer than 15 min break<br/>the line"]
        R3["Points filtered to the window;<br/>a test asserts every coordinate<br/>is inside 900x340"]
        R4["Axis fixed at 2-20 mmol/L, widened<br/>only when a reading would be clipped"]
    end

    W1 --> R1
    W2 --> R2
    W3 --> R3
    W4 --> R4
```

---

## Install

```bash
# clone and run directly — no install
git clone https://github.com/NovaLux12/ns-cgm-graph.git
cd ns-cgm-graph
python3 ns-cgm-graph.py --help

# isolated CLI via pipx
pipx install git+https://github.com/NovaLux12/ns-cgm-graph.git
ns-cgm-graph --help

# pip in a venv
pip install .
```

Python **3.9+**, tested on **3.9 through 3.13** on every commit. No runtime
dependencies, ever — [CONTRIBUTING.md](CONTRIBUTING.md) explains why.

---

## Usage

```bash
python3 ns-cgm-graph.py                            # last 24h -> cgm.svg
python3 ns-cgm-graph.py --hours 72 --out 72h.svg   # three days
python3 ns-cgm-graph.py --hours 168 --out week.svg # a week
python3 ns-cgm-graph.py --tz Europe/London         # force day boundaries
```

| Flag | Default | What it does |
|---|---|---|
| `--url` | `NS_URL`, else `http://127.0.0.1:1337` | Nightscout base URL |
| `--hours` | `24` | Lookback window |
| `--out` | `cgm.svg` | Output path |
| `--tz` | profile timezone, else UTC | IANA name for day boundaries |
| `--timeout` | `30` | Per-request timeout, seconds |
| `--version` | — | Print the version and exit |

`NS_ENV` points at a file containing `API_SECRET=`. The run prints one line:

```text
Wrote cgm.svg (287 points, 24h; last reading 6 min ago)
```

### How a run works

```mermaid
sequenceDiagram
    autonumber
    participant CLI as ns-cgm-graph
    participant NS as Nightscout /api/v1
    participant SVG as build_svg

    CLI->>NS: entries.json (find date gte, count sized to window)
    NS-->>CLI: SGV readings
    CLI->>NS: profile.json
    NS-->>CLI: target range, timezone
    Note over CLI,NS: optional — falls back<br/>to 3.9–10.0 and UTC
    CLI->>NS: devicestatus.json (count=1)
    NS-->>CLI: reservoir, IOB, SmartGuard
    Note over CLI,NS: optional — a CGM-only<br/>instance has none

    CLI->>CLI: clean_points: drop bad rows,<br/>collapse duplicate timestamps,<br/>filter to window
    CLI->>SVG: points + range + tz + pump + now
    SVG->>SVG: split_segments on gaps,<br/>plot_bounds, colour by state
    SVG-->>CLI: SVG document
    CLI-->>CLI: write file
```

`build_svg()` is **pure** — everything it needs is an argument, including the
clock. That is deliberate: it is what lets the tests assert on layout without a
server, which is how the `x=-81464` bug was found.

---

## What is on the chart

```mermaid
flowchart LR
    subgraph frame["One SVG, 900x340"]
        direction TB
        H["Header: avg · min-max · TIR (range)"]
        B["Target band from<br/>profile target_low / target_high"]
        T["Trace, coloured by state"]
        N["Overnight shading<br/>+ dated midnight markers"]
        F["Footer: freshness · pump state ·<br/>timezone · reading count"]
    end
    H --> B --> T --> N --> F
```

| Element | Why it is there |
|---|---|
| **Threshold-coloured trace** | Red below range, gold inside, blue above. A low is visible without reading a number off the axis. |
| **Target band** | From the active profile when present, else 3.9–10.0. **The range used is printed in the header**, so a chart from a differently-tuned profile cannot be mistaken for this one. |
| **Fixed y-axis** | 2–20 mmol/L, widened only when a reading would be clipped. A rescaled axis makes two very different weeks look identical. |
| **Overnight shading** | Local 00:00–06:00, with a date at each midnight. The dawn rise and the 03:00 low are the two things a plain grid hides. |
| **Segments, not a line** | Readings over 15 minutes apart start a new segment. Two missed 5-minute slots is the shortest gap that is certainly a gap. |
| **Freshness in the footer** | `last reading 1 h ago — sensor may have stopped`, once the newest reading is over ~5 minutes old. |
| **Pump state** | IOB, reservoir, battery, sensor hours, SmartGuard mode — when devicestatus exists. |

### Colour and colour blindness

The palette was **chosen by measurement, not taste**. The first one — red, gold,
blue — looked fine and was not: under deuteranopia, the most common form of
colour-vision deficiency, the red low and the gold in-range both simulate to
olive, **ΔE 12.4**, which on a 2px stroke is not a distinction.

```mermaid
flowchart LR
    V["A reading"] --> Q{"Where is it?"}
    Q -->|"below target_low"| L["ORANGE<br/>#f4511e"]
    Q -->|"inside the band"| I["SLATE<br/>#6b7280"]
    Q -->|"above target_high"| H["SKY BLUE<br/>#38bdf8"]
```

Candidates were scored on three axes — worst-case CIEDE2000 separation across
normal, protan, deutan and tritan vision; WCAG contrast on the `#0b0c10`
background; and separation from the chart's own label text — with the in-range
state required to be *quieter* than the high state so a steady trace never
out-shouts an excursion.

```mermaid
flowchart TB
    subgraph old["shipped in v0.2.1"]
        O1["low #e05252"] --> O2["deutan: #9b8e4e"]
        O3["in-range #d4a64a"] --> O4["deutan: #c4b24d"]
        O2 -.->|"ΔE 12.4<br/>both olive"| O4
    end
    subgraph new["from v0.2.2"]
        N1["low #f4511e"] --> N2["deutan: #aa9711"]
        N3["in-range #6b7280"] --> N4["deutan: #6c7180"]
        N2 -->|"ΔE 25.0<br/>clearly apart"| N4
    end
```

| | worst-case ΔE |
|---|---|
| old palette | 12.4 |
| **new palette** | **25.0** |

The trace is *also* positioned — height against the band carries the meaning on
its own — so nothing here depends on colour alone. A test asserts the measured
worst case, with a companion test proving the old palette fails it.

To produce a PNG, convert the SVG (`rsvg-convert cgm.svg -o cgm.png`, or open it
in a browser and export):

```bash
xdg-open cgm.svg   # linux
open cgm.svg       # macOS
```

The chart does **not** draw basal, boluses or carbs. It is a glucose trace;
[`ns-reports`](https://github.com/NovaLux12/ns-reports) is the tool for the
numbers around it.

---

## Documentation

| | |
|---|---|
| [USER-GUIDE.md](USER-GUIDE.md) | Every element explained, troubleshooting, FAQ |
| [CHANGELOG.md](CHANGELOG.md) | What changed, and the measurements behind it |
| [CONTRIBUTING.md](CONTRIBUTING.md) | The two rules that are not negotiable |
| [SECURITY.md](SECURITY.md) | The private channel — never a public issue |
| [.github/REPO-SETTINGS.md](.github/REPO-SETTINGS.md) | The settings that are not in git |

---

## Development

```bash
python -m pytest -q                            # what CI runs
python3 -m unittest test_ns_cgm_graph.py -v    # same, stdlib runner
python -m py_compile ns_cgm_graph.py ns-cgm-graph.py
pip install build && python -m build
```

Stdlib only — `pytest` and `build` are the only dev extras.

CI runs **3.9, 3.10, 3.11, 3.12 and 3.13**. It has already earned its keep: it
caught an f-string with nested quotes (PEP 701) that is legal on 3.12+ and a
*parse error* on 3.9–3.11, which a local Python 3.14 accepted without complaint.
A nightly [live smoke test](.github/workflows/live-smoke.yml) renders against a
real Nightscout and asserts renderer invariants only.

---

## License

MIT — see [LICENSE](LICENSE).

---

*Part of [Loopwise Health](https://loopwise.uk) — research and educational tooling only. See the disclaimer at the top of this file.*
