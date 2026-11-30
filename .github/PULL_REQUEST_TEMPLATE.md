## What this changes

<!-- One or two sentences. What did the chart show, and what does it show now? -->

## Why

Closes #

## Does the chart still tell the truth?

<!--
  The chart's failure mode is *looking* right. Every change here has to answer
  the same question: can this now draw something that did not happen, or hide
  something that did?
-->

- [ ] A gap in the data still renders as a gap
- [ ] A stale trace still says it is stale
- [ ] No coordinate can fall outside the canvas
- [ ] Nothing implies a reading, a dose or a trend that is not in the data

## Checklist

- [ ] `python -m pytest -q` passes
- [ ] `python3 -m py_compile ns_cgm_graph.py ns-cgm-graph.py` is clean
- [ ] The output parses as XML (`ET.fromstring`)
- [ ] Every fixture is **synthetic** — no real readings, doses or timestamps
- [ ] No new runtime dependency (`CONTRIBUTING.md`: stdlib only, always)
- [ ] No clinical interpretation, no dose annotation, no advice
- [ ] Behaviour change? A regression test proves it

## Version-sensitive?

<!-- CI runs 3.9-3.13. This repo has already been caught by that once: an
     f-string with nested quotes (`f"{d["k"]}"`) is 3.12+ only, accepted by a
     local 3.14 and rejected by 3.9-3.11. Say which versions you ran. -->
