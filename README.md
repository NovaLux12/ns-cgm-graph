# ns-cgm-graph

[![CI](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/ci.yml/badge.svg)](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/ci.yml) [![Release](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/release.yml/badge.svg)](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/release.yml) [![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/) [![Python 3.11-3.13](https://img.shields.io/badge/tested-3.11%E2%80%933.13-green)](https://github.com/NovaLux12/ns-cgm-graph/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **Part of [Loopwise Health](https://loopwise.uk)** — open diabetes infrastructure (CareLink bridge, Nightscout MCP, reporting toolkit) plus a Claude-powered layer for briefs, reports, and triage.

Generate an SVG graph of recent Nightscout CGM data. Zero dependencies — Python stdlib only.

## Install

```bash
# clone and run directly (no install)
git clone https://github.com/NovaLux12/ns-cgm-graph.git
cd ns-cgm-graph
python3 ns-cgm-graph.py --help

# isolated CLI via pipx
pipx install git+https://github.com/NovaLux12/ns-cgm-graph.git
ns-cgm-graph --help

# pip in a venv
pip install .
```

Requires Python 3.9+ (tested on 3.9–3.13). No third-party deps.

## Usage

```bash
python3 ns-cgm-graph.py [--url http://127.0.0.1:1337] [--hours 24] [--out cgm.svg]
python3 ns-cgm-graph.py --hours 72 --out cgm-72h.svg
python3 ns-cgm-graph.py --hours 168 --out week.svg
python3 ns-cgm-graph.py --url https://your-ns.example.com --hours 24 --out cgm.svg
python3 ns-cgm-graph.py --hours 24 --tz Europe/London
ns-cgm-graph --hours 24 --out cgm.svg   # after pipx/pip install
```

Reads `NS_URL` from env (default `http://127.0.0.1:1337`) and `NS_ENV` for the path to your Nightscout `.env` file (e.g. `~/.nightscout.env` containing `API_SECRET`).

```
$ python3 ns-cgm-graph.py --help
usage: ns-cgm-graph.py [-h] [--url URL] [--hours HOURS] [--out OUT] [--tz TZ]
                       [--timeout TIMEOUT] [--version]

Nightscout CGM SVG graph

options:
  -h, --help         show this help message and exit
  --url URL          Nightscout base URL (default: NS_URL env or
                     http://127.0.0.1:1337)
  --hours HOURS      Lookback window in hours
  --out OUT          Output SVG path
  --tz TZ            IANA timezone for day boundaries (default: the profile's,
                     else UTC)
  --timeout TIMEOUT  Per-request timeout in seconds (default: 30)
  --version          Print the version and exit
```

Output is a single SVG (`cgm.svg` by default, 900×340, dark background). Open with any browser or image viewer:

```bash
xdg-open cgm.svg   # linux
open cgm.svg       # macOS
```

To produce PNG, convert the SVG (e.g. `rsvg-convert cgm.svg -o cgm.png` or open in a browser and export).

## What is on the chart

- The trace, drawn in three colours: **red** below the target range, **gold**
  inside it, **blue** above. A reading's state is visible without reading a
  number off the axis.
- The **target band**, taken from your active Nightscout profile when the
  instance has one, else the consensus 3.9–10.0 mmol/L. The range used is
  printed in the header, so a chart from a differently-tuned profile cannot be
  mistaken for one from this one.
- **Overnight shading** for local 00:00–06:00, and a **date at each midnight**.
  The dawn rise and the 03:00 low are the two things a flat grid hides.
- A **fixed y-axis** — it only widens when a reading would otherwise be
  clipped. A rescaled axis makes two very different days look identical.
- **Gaps where the data has gaps.** Readings more than 15 minutes apart start a
  new segment, so a sensor outage is a break rather than a straight line that
  nobody measured.
- An x-axis anchored to **now**, not to the newest reading, so a sensor that
  stopped an hour ago leaves an hour of empty space and a footer saying
  `last reading 1 h ago — sensor may have stopped`.
- Pump state in the footer when devicestatus exists: IOB, reservoir, battery,
  sensor hours, SmartGuard mode. Absent on a CGM-only instance.
- APKD-style header summary: `avg · min-max · TIR (range)`.

The chart does **not** draw basal, boluses or carbs. It is a glucose trace, and
`ns-reports` is the tool for the numbers around it.

## Development

```bash
python -m pytest -q
python3 -m unittest test_ns_cgm_graph.py -v
python -m py_compile ns_cgm_graph.py
pip install build && python -m build
```

Stdlib only — `pytest` and `build` are the only dev extras (CI installs `pytest` and runs on 3.11–3.13).

## License

MIT — see [LICENSE](LICENSE).

---
*Part of [Loopwise Health](https://loopwise.uk) — research and educational tooling only. Not a medical device, not FDA approved, does not recommend insulin doses. Not affiliated with or endorsed by Medtronic.*
