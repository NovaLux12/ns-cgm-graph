# User guide

This guide is for people who want to **use** `ns-cgm-graph` to turn their
recent Nightscout CGM history into a picture they can open in a browser,
attach to a clinic appointment, or drop into a message. It assumes you
can type a command into a terminal; it does not assume you are a
programmer. To **read or modify** the code, start with
[README.md](./README.md).

> **Not a medical device.** Research and educational tooling only. It
> does not diagnose, recommend insulin doses, or substitute for clinical
> judgement. See [SECURITY.md](./SECURITY.md).

## What this does

`ns-cgm-graph` is a single Python script. Given the URL of a Nightscout
instance it downloads your recent CGM readings, converts them from mg/dL
to mmol/L, sorts them by time, and draws them as one continuous line on a
900×320 dark chart with a shaded band marking the 3.9–10.0 mmol/L target
range. The result is written to an SVG file — `cgm.svg` by default — and
one confirmation line is printed.

It runs once and exits, and nothing to configure beyond one URL, one
window, one output path, and the path to your Nightscout `.env` file. It
does not need to run on the same machine as Nightscout; any computer that
can reach the URL works. Where
[`ns-reports`](https://github.com/NovaLux12/ns-reports) gives you the
numbers, this gives you the shape.

## Is this for me?

You need all of these:

- **A Nightscout instance** with recent history in it — self-hosted,
  hosted by a provider, or a friend's instance you have read access to. If
  you don't have one, [nightscout.info](https://www.nightscout.info/) has
  setup instructions.
- **That instance's API secret** — the long random string set when the
  site was created. You need the value itself, not just browser access.
- **Python 3.9 or newer** (`python3 --version` to check), **`git`**, and
  read access to the data — the script only ever reads.

The packaging metadata declares `requires-python = ">=3.9"`, and the
automated test suite runs on **3.9, 3.10, 3.11, 3.12 and 3.13** (see
`.github/workflows/ci.yml`), so the declared floor is the floor actually
exercised on every commit. Standard library only: nothing else to install, no
build step.

## Install

There is no package on PyPI: `pip install ns-cgm-graph` does not work,
because nothing is published there. The supported path is clone and run:

```bash
git clone https://github.com/NovaLux12/ns-cgm-graph.git
cd ns-cgm-graph
python3 ns-cgm-graph.py --help
```

The repo does carry a `pyproject.toml`, so if you would rather have an
`ns-cgm-graph` command on your `PATH` you can install from the clone you
already have — the README shows `pipx install git+…` and `pip install .`
as the two options. Both build from the source you downloaded; neither
contacts PyPI.

## Pointing it at your Nightscout

Pass the instance address with `--url`, or export `NS_URL`. If you give
neither it defaults to `http://127.0.0.1:1337`, the address a Nightscout
running on the same machine listens on. A trailing slash is stripped for
you.

The API secret comes from a `.env`-style file whose path you put in
`NS_ENV`. The script looks for a line starting with `API_SECRET=`, strips
whitespace, and sends the **SHA-1 hash** of the value in the `API-SECRET`
header — which is what the Nightscout API expects. It reads that one line
and nothing else from the file. Create it outside the repo so you can't
commit it by accident:

```bash
echo 'API_SECRET=your-nightscout-api-secret' > "$HOME/.nightscout.env"
chmod 600 "$HOME/.nightscout.env"
export NS_ENV="$HOME/.nightscout.env"
```

`NS_ENV` is not optional. The script has no unauthenticated mode: if the
variable is unset it stops with `NS_ENV must point to your Nightscout
.env file`.

## Running it

```bash
python3 ns-cgm-graph.py                                # last 24h → cgm.svg
python3 ns-cgm-graph.py --hours 72 --out cgm-72h.svg   # longer window
python3 ns-cgm-graph.py --hours 168 --out week.svg     # a week
python3 ns-cgm-graph.py --url https://ns.example.com   # remote instance
python3 ns-cgm-graph.py --tz Europe/London             # force day boundaries
```

| Flag | Default | What it does |
|---|---|---|
| `--url` | `NS_URL`, else `http://127.0.0.1:1337` | Base URL of the instance |
| `--hours` | `24` | Lookback window, in hours |
| `--out` | `cgm.svg` | Where to write the SVG |
| `--tz` | the profile's timezone, else UTC | IANA name for day boundaries |
| `--timeout` | `30` | Per-request timeout, in seconds |
| `--version` | — | Print the version and exit |

On success it prints one line and exits:

```
Wrote cgm.svg (287 points, 24h)
```

and, when the newest reading is not current, says so:

```
Wrote cgm.svg (287 points, 24h; last reading 1 h ago — sensor may have stopped)
```

Each run makes three requests — entries, profile and devicestatus — with a
30-second timeout each. The profile and devicestatus requests are optional: if
either fails, the chart uses the consensus target range and omits the pump
footer rather than failing. A failure on entries ends the run with the URL in
the message. A reading older than the requested window is dropped, and if that
leaves nothing the tool says so instead of writing an empty frame.

## Reading the chart

The chart is deliberately minimal, so knowing what is *not* there is as
useful as knowing what is.

- **The line** is your glucose over time, drawn left to right, oldest reading
  on the left. Values are converted from mg/dL to mmol/L (÷18). It is coloured
  by state — **orange** below the target range, **slate grey** inside it, **sky
  blue** above — so a low is visible without reading a number off the axis, and
  a dot marks the newest reading. The palette was chosen by measuring how it
  survives colour blindness, not by taste; see the README's
  [colour section](./README.md#colour-and-colour-blindness).
- **The shaded green band** is the target range, bounded by dashed lines in the
  low and high colours and labelled with their values on the right. The range
  comes from your active Nightscout profile (`target_low`/`target_high`) when
  the instance has one, else the consensus 3.9–10.0 mmol/L. **Which range was
  used is printed in the header**, next to the TIR percentage, so a chart drawn
  against a different range cannot be misread.
- **Overnight hours are shaded** and each midnight is marked with its date, in
  your local timezone. A dawn rise and a 03:00 low are the two things a plain
  grid hides, and both are common.
- **The y-axis is fixed**, not fitted to your data. It sits at 2–20 mmol/L and
  only widens when a reading would otherwise be clipped. A fitted axis makes
  two very different weeks look identical, which is the opposite of what a
  chart is for. Horizontal gridlines are labelled at whole mmol/L.
- **Gaps are gaps.** Readings more than 15 minutes apart start a new line
  segment, so a sensor outage is a break rather than a straight line across
  data nobody measured.
- **The x-axis is anchored to now**, not to your newest reading. If the CGM
  stopped an hour ago, the chart ends with an hour of empty space and the
  footer says `last reading 1 h ago — sensor may have stopped`. Anchoring to
  the last reading instead would stretch an hour-old trace across the whole
  frame and hide that it had stopped.
- **The header**, top right, is `avg · min-max · TIR (range)` in mmol/L.
- **The footer** carries the pump state when devicestatus exists — IOB,
  reservoir, battery, sensor hours, SmartGuard mode — plus the timezone and the
  reading count.
- **What is not on the chart:** no basal, no boluses, no carbs. This is a
  glucose trace. `ns-reports` is the tool for the numbers around it.

### The SVG file

The output is plain, self-contained SVG: 900×340 pixels with a matching
`viewBox`, a near-black background, and no external fonts, scripts or
images. Open it in any browser or image viewer (`xdg-open cgm.svg` on
Linux, `open cgm.svg` on macOS), attach it to an email, or keep it in a
folder of appointment notes. To get a PNG, convert it:

```bash
rsvg-convert cgm.svg -o cgm.png     # if rsvg-convert is installed
```

One caveat: many Markdown renderers, GitHub included, strip or block
inline SVG. To put the chart in a document, link to the file or convert
it to PNG first.

## Troubleshooting

Work down this tree before changing anything. Each branch names the answer and
where the evidence for it sits.

```mermaid
flowchart TD
    S{"What is wrong?"} --> T1["The right-hand side<br/>of the chart is empty"]
    S --> T2["It says<br/>'No readings in<br/>the last N h'"]
    S --> T3["The line looks<br/>flat or squashed"]
    S --> T4["There is a break<br/>in the trace"]
    S --> T5["It says<br/>'cannot reach'"]

    T1 --> A1["Expected when the newest<br/>reading is stale: the axis is<br/>anchored to now, so silence<br/>at the end is silence in<br/>the chart. Check the footer<br/>for the age."]

    T2 --> A2["Every reading returned was<br/>older than the window.<br/>Widen --hours; the footer<br/>will say how stale it is."]

    T3 --> A3["The y-axis is fixed at<br/>2-20 mmol/L and widens only<br/>for data that needs it.<br/>A window holding a 1.5 and a<br/>25 compresses everything<br/>between them. Narrow --hours."]

    T4 --> A4["Readings more than 15 minutes<br/>apart start a new segment.<br/>A break is a real sensor gap,<br/>not a rendering fault —<br/>compare with the web UI."]

    T5 --> A5["Refused connection, DNS or<br/>timeout. The message names<br/>the URL. Exit code 2, which is<br/>different from exit 0 with<br/>no data. Raise --timeout."]
```

### What the chart will never tell you

```mermaid
flowchart LR
    C["The chart"] --> Y["Glucose over time,<br/>coloured by state,<br/>with its target band"]
    C --> N1["NOT basal or boluses"]
    C --> N2["NOT whether a reading<br/>was caused by food,<br/>stress or a missed dose"]
    C --> N3["NOT whether the data<br/>is complete — check<br/>the reading count<br/>in the footer"]
```

If you need the numbers around the trace — insulin, carbs, time in range, how
many hypos — that is
[`ns-reports`](https://github.com/NovaLux12/ns-reports), which reads the same
data and reports totals rather than drawing them.

## Troubleshooting details

- **`NS_ENV must point to your Nightscout .env file`** — the variable is
  unset or empty.
- **`API_SECRET not found in <path>`** — the check is
  `line.startswith("API_SECRET=")`, so `export API_SECRET=…`,
  `API_SECRET = …` with spaces, or an indented or commented line will not
  match. The line must start at column zero with exactly `API_SECRET=`.
- **`HTTP 401`** — the secret is wrong, or doesn't match what Nightscout
  was configured with. The script sends the SHA-1 hash of the value in
  the file, not the value itself.
- **`HTTP 404`, or `No entries found.`** — almost always a wrong base URL: a
  missing path segment, or the site root when your instance lives under a
  sub-path. `No entries found.` specifically means the request succeeded but
  returned nothing — an empty window or the wrong instance. Open
  `/api/v1/entries.json?count=1` in a browser and confirm it returns JSON,
  then try `--hours 72`.
- **`No SGV values found.`** — entries came back but none had an `sgv`
  field, so there is nothing to plot. That usually means you are pointed
  at an instance that stores something other than CGM readings.
- **The chart is empty on the right** — expected when your most recent reading
  is stale: the x-axis is anchored to now, so silence at the end is silence in
  the chart. The footer gives the age. If it says the reading is current but
  the right-hand side is empty, the fetch is truncating; the `points` count in
  the confirmation line is the check.
- **`No readings in the last N h`** — every reading returned was older than the
  window, so there was nothing to draw. The newest data is further back than
  `--hours` allows; widen it (`--hours 72`), and the footer will tell you how
  stale it is.
- **`cannot reach <url>: …`** — a transport failure: refused connection, DNS
  failure or timeout. The message names the URL that failed. Retry, check the
  address, or raise `--timeout` on a slow link. Exit status is 2, which is
  different from exit 0 with no data.
- **The line looks flat or clipped** — the y-axis is fixed at 2–20 mmol/L and
  only widens for data that needs it, so a trace inside that band fills the
  frame differently from one outside it. A window containing a 1.5 and a 25
  mmol/L reading compresses everything between them; narrow `--hours` for
  detail.

## FAQ

**Does it change anything in my Nightscout?** No — three GET requests,
nothing else. There is no code path that writes.

**Can I run it on a schedule?** A cron job or systemd timer works. Set
`NS_ENV` in the job's environment; it is not read from any config file:

```cron
0 */6 * * * NS_ENV=$HOME/.nightscout.env NS_URL=https://ns.example.com \
  python3 /home/you/ns-cgm-graph/ns-cgm-graph.py --hours 24 --out /home/you/cgm/cgm.svg
```

**Why is the chart in mmol/L?** Nightscout stores mg/dL; the script
divides by 18 for plotting and for the average label. There is no unit
flag.

**Why those colours?** They were selected by simulating protanopia,
deuteranopia and tritanopia and maximising the worst-case perceptual distance
between the three states. The obvious red/gold/blue pairing failed that test:
under deuteranopia the red and gold both simulate to olive. The trace is also
positioned, so height against the band carries the meaning without colour.

**Can I change the target band or the colours?** Not in this version — the
band comes from your Nightscout profile (3.9–10.0 as a fallback) and the
scaling and colours are
constants in the source. Changing them means editing `ns_cgm_graph.py`.

**How far back can I go?** `--hours` takes any integer; `--hours 168` is a
week. The request asks for up to 10 000 records, which at five-minute
intervals is around 34 days.

## Disclaimer

Research and educational purposes only. **Not a medical device**, **not
FDA approved**, does not recommend insulin doses. **Not affiliated with or
endorsed by Medtronic**, and no relationship with your Nightscout
instance beyond the read request you ask it to make. Every treatment
decision stays with you and your diabetes team.

## License

MIT — see [LICENSE](./LICENSE). Part of
[Loopwise Health](https://loopwise.uk) — research and educational tooling
only.
