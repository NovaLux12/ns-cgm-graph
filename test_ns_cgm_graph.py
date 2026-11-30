#!/usr/bin/env python3
"""Unit tests for ns-cgm-graph v0.2.0 (stdlib only, no network).

Run with: python -m pytest -q
or:       python3 -m unittest test_ns_cgm_graph.py -v

Every fixture is synthetic. No real readings, timestamps or identifiers
appear in this file.
"""

import datetime as dt
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from ns_cgm_graph import (  # noqa: E402
    COLOUR_HIGH,
    COLOUR_LOW,
    DEFAULT_TARGET_HIGH,
    DEFAULT_TARGET_LOW,
    MGDL_TO_MMOL,
    NightscoutError,
    PLOT_MAX,
    PLOT_MIN,
    _env_path,
    api_hash,
    build_svg,
    clean_points,
    fetch_entries,
    format_age,
    main,
    mmol,
    plot_bounds,
    points_in_window,
    profile_range,
    pump_state,
    split_segments,
    stats,
)


def _utc(y, m, d, h=12, minute=0):
    return dt.datetime(y, m, d, h, minute, tzinfo=dt.timezone.utc)


def _ms(y, m, d, h=12, minute=0):
    return int(_utc(y, m, d, h, minute).timestamp() * 1000)


def _points(n, start=None, step_min=5, value=144):
    start = start or _utc(2026, 8, 17, 0)
    return [(start + dt.timedelta(minutes=step_min * i), mmol(value)) for i in range(n)]


class MmolTest(unittest.TestCase):
    def test_mmol_basic(self):
        self.assertAlmostEqual(mmol(180), 10.0)
        self.assertAlmostEqual(mmol(90), 5.0)
        self.assertAlmostEqual(mmol(0), 0.0)
        self.assertAlmostEqual(mmol(18), 1.0)

    def test_mmol_constant(self):
        self.assertEqual(MGDL_TO_MMOL, 18.0)
        self.assertAlmostEqual(mmol(360), 20.0)

    def test_mmol_roundtrip(self):
        for mgdl in [36, 72, 180, 250]:
            self.assertAlmostEqual(mmol(mgdl) * MGDL_TO_MMOL, mgdl)


class EnvPathTest(unittest.TestCase):
    def test_env_path_missing(self):
        with patch.dict(os.environ, {}, clear=True):
            if "NS_ENV" in os.environ:
                del os.environ["NS_ENV"]
            with self.assertRaises(RuntimeError) as ctx:
                _env_path()
            self.assertIn("NS_ENV", str(ctx.exception))

    def test_env_path_present(self):
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as tf:
            tf.write("API_SECRET=test\n")
            tf.flush()
            path = tf.name
        try:
            with patch.dict(os.environ, {"NS_ENV": path}):
                self.assertEqual(_env_path(), path)
        finally:
            os.unlink(path)


class ApiHashTest(unittest.TestCase):
    def test_api_hash_success(self):
        import hashlib
        secret = "mysecret123"
        expected = hashlib.sha1(secret.encode()).hexdigest()
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as tf:
            tf.write(f"API_SECRET={secret}\n")
            tf.write("OTHER=value\n")
            tf.flush()
            path = tf.name
        try:
            with patch.dict(os.environ, {"NS_ENV": path}):
                self.assertEqual(api_hash(), expected)
        finally:
            os.unlink(path)

    def test_api_hash_missing_secret(self):
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as tf:
            tf.write("OTHER=value\n")
            tf.flush()
            path = tf.name
        try:
            with patch.dict(os.environ, {"NS_ENV": path}):
                with self.assertRaises(RuntimeError) as ctx:
                    api_hash()
                self.assertIn("API_SECRET", str(ctx.exception))
        finally:
            os.unlink(path)


class FetchEntriesTest(unittest.TestCase):
    def test_fetch_entries_calls_ns_get(self):
        fake_entries = [{"date": 1700000000000, "sgv": 120}]
        with patch("ns_cgm_graph.ns_get", return_value=fake_entries) as mock_get:
            result = fetch_entries("http://example.com", 24)
            self.assertEqual(result, fake_entries)
            args, kwargs = mock_get.call_args
            self.assertEqual(args[0], "http://example.com")
            self.assertEqual(args[1], "/api/v1/entries.json")
            self.assertIn("find[date][$gte]=", args[2])
            self.assertIn("count=", args[2])

    def test_fetch_entries_empty(self):
        with patch("ns_cgm_graph.ns_get", return_value=[]):
            self.assertEqual(fetch_entries("http://example.com", 24), [])

    def test_fetch_entries_none_returns_empty(self):
        with patch("ns_cgm_graph.ns_get", return_value=None):
            self.assertEqual(fetch_entries("http://example.com", 24), [])

    def test_count_requested_exceeds_the_window(self):
        """A hard `count` cap silently truncates; ask for more than fits."""
        with patch("ns_cgm_graph.ns_get", return_value=[]) as mock_get:
            fetch_entries("http://example.com", 72)
            params = mock_get.call_args[0][2]
            count = int(params.rsplit("count=", 1)[1])
        self.assertGreater(count, 72 * 60 // 5)   # more than one per 5 minutes


class CleanPointsTest(unittest.TestCase):
    def test_sorted_and_converted(self):
        entries = [
            {"date": _ms(2026, 8, 17, 10), "sgv": 180},
            {"date": _ms(2026, 8, 17, 9), "sgv": 90},
        ]
        points, removed = clean_points(entries)
        self.assertEqual([v for _, v in points], [5.0, 10.0])
        self.assertEqual(removed, 0)

    def test_bad_rows_skipped(self):
        entries = [
            {"date": None, "sgv": 100},
            {"date": _ms(2026, 8, 17, 9), "sgv": None},
            {"date": "x", "sgv": 100},
            "not a dict",
            {"date": _ms(2026, 8, 17, 9), "sgv": 90},
        ]
        points, _ = clean_points(entries)
        self.assertEqual(len(points), 1)

    def test_duplicate_timestamp_collapsed_to_newest(self):
        same = _ms(2026, 8, 17, 9)
        entries = [
            {"date": same, "sgv": 90, "srvModified": 1},
            {"date": same, "sgv": 180, "srvModified": 2},
        ]
        points, removed = clean_points(entries)
        self.assertEqual(len(points), 1)
        self.assertAlmostEqual(points[0][1], 10.0)
        self.assertEqual(removed, 1)

    def test_string_sgv_accepted(self):
        points, _ = clean_points([{"date": _ms(2026, 8, 17, 9), "sgv": "180"}])
        self.assertAlmostEqual(points[0][1], 10.0)


class WindowTest(unittest.TestCase):
    def test_points_outside_the_window_are_dropped(self):
        """A reading before `now - hours` would land at a negative x."""
        now = _utc(2026, 8, 17, 12)
        points = [(_utc(2026, 8, 15, 12), 6.0),    # two days old
                  (_utc(2026, 8, 17, 11), 7.0)]
        kept = points_in_window(points, now, 24)
        self.assertEqual([v for _, v in kept], [7.0])

    def test_future_points_are_dropped(self):
        """A pump clock running fast must not draw past the right-hand edge."""
        now = _utc(2026, 8, 17, 12)
        points = [(_utc(2026, 8, 17, 13), 6.0), (_utc(2026, 8, 17, 11), 7.0)]
        self.assertEqual(len(points_in_window(points, now, 24)), 1)

    def test_boundary_points_are_kept(self):
        now = _utc(2026, 8, 17, 12)
        points = [(_utc(2026, 8, 16, 12), 6.0), (_utc(2026, 8, 17, 12), 7.0)]
        self.assertEqual(len(points_in_window(points, now, 24)), 2)

    def test_all_stale_returns_nothing(self):
        points = [(_utc(2026, 8, 1, 12), 6.0)]
        self.assertEqual(points_in_window(points, _utc(2026, 8, 17, 12), 24), [])


class BoundaryColourTest(unittest.TestCase):
    """A point that DISPLAYS 3.9 must not be painted red on a band labelled 3.9."""

    def test_70_mgdl_is_gold_not_red(self):
        from ns_cgm_graph import COLOUR_IN_RANGE, COLOUR_LOW, _segment_colour, mmol
        self.assertEqual(_segment_colour(mmol(70), 3.9, 10.0), COLOUR_IN_RANGE)
        self.assertNotEqual(_segment_colour(mmol(70), 3.9, 10.0), COLOUR_LOW)

    def test_69_mgdl_is_red(self):
        from ns_cgm_graph import COLOUR_LOW, _segment_colour, mmol
        self.assertEqual(_segment_colour(mmol(69), 3.9, 10.0), COLOUR_LOW)

    def test_180_and_181_high_boundary(self):
        from ns_cgm_graph import COLOUR_HIGH, COLOUR_IN_RANGE, _segment_colour, mmol
        self.assertEqual(_segment_colour(mmol(180), 3.9, 10.0), COLOUR_IN_RANGE)
        self.assertEqual(_segment_colour(mmol(181), 3.9, 10.0), COLOUR_HIGH)

    def test_stats_agrees_with_the_colour(self):
        from ns_cgm_graph import mmol, stats
        s = stats([(None, mmol(70))], 3.9, 10.0)
        self.assertEqual(s["lows"], 0)
        self.assertEqual(s["tir"], 100.0)


class SegmentTest(unittest.TestCase):
    def test_contiguous_data_is_one_segment(self):
        segments = split_segments(_points(10))
        self.assertEqual(len(segments), 1)

    def test_a_long_gap_splits_the_trace(self):
        """A hole must not be drawn as a line: that invents a trend."""
        points = _points(4, start=_utc(2026, 8, 17, 0))
        later = [(t + dt.timedelta(hours=3), v) for t, v in _points(3, _utc(2026, 8, 17, 4))]
        segments = split_segments(points + later)
        self.assertEqual(len(segments), 2)

    def test_gap_exactly_at_the_threshold_does_not_split(self):
        p = [(dt.datetime(2026, 8, 17, 0, 0, tzinfo=dt.timezone.utc), 6.0),
             (dt.datetime(2026, 8, 17, 0, 15, tzinfo=dt.timezone.utc), 6.5)]
        self.assertEqual(len(split_segments(p, gap_minutes=15)), 1)

    def test_empty(self):
        self.assertEqual(split_segments([]), [])


class StatsTest(unittest.TestCase):
    def test_counts_and_range(self):
        points = [(None, 3.0), (None, 5.0), (None, 12.0)]
        s = stats(points, 3.9, 10.0)
        self.assertEqual(s["n"], 3)
        self.assertEqual(s["lows"], 1)
        self.assertEqual(s["highs"], 1)
        self.assertAlmostEqual(s["tir"], 100 / 3)

    def test_empty(self):
        s = stats([], 3.9, 10.0)
        self.assertEqual((s["n"], s["avg"]), (0, 0.0))


class BoundsTest(unittest.TestCase):
    def test_axis_is_fixed_for_ordinary_data(self):
        """A quiet day and a spiky one must share an axis, or they look alike."""
        quiet = [(None, 7.0), (None, 7.5)]
        self.assertEqual(plot_bounds(quiet, 3.9, 10.0), (PLOT_MIN, PLOT_MAX))

    def test_axis_widens_only_when_data_exceeds_it(self):
        spiky = [(None, 4.0), (None, 28.0)]
        bottom, top = plot_bounds(spiky, 3.9, 10.0)
        self.assertGreater(top, 28.0)
        self.assertEqual(bottom, PLOT_MIN)

    def test_axis_keeps_a_low_target_in_view(self):
        bottom, top = plot_bounds([], 3.0, 6.0)
        self.assertLessEqual(bottom, 3.0)
        self.assertGreaterEqual(top, 6.0)

    def test_very_low_reading_widens_the_bottom(self):
        bottom, _ = plot_bounds([(None, 1.5)], 3.9, 10.0)
        self.assertLess(bottom, 2.0)


class ProfileTest(unittest.TestCase):
    def test_scalar_targets(self):
        doc = [{"defaultProfile": "p", "store": {"p": {"target_low": "4.0", "target_high": "10"}}}]
        r = profile_range(doc)
        self.assertTrue(r["found"])
        self.assertEqual((r["low"], r["high"]), (4.0, 10.0))

    def test_scheduled_targets_use_first_step(self):
        doc = [{"defaultProfile": "p", "store": {"p": {
            "target_low": [{"time": "00:00", "value": "3.5"}],
            "target_high": [{"time": "00:00", "value": 9.0}]}}}]
        r = profile_range(doc)
        self.assertEqual((r["low"], r["high"]), (3.5, 9.0))

    def test_missing_profile_defaults(self):
        r = profile_range(None)
        self.assertFalse(r["found"])
        self.assertEqual((r["low"], r["high"]), (DEFAULT_TARGET_LOW, DEFAULT_TARGET_HIGH))

    def test_timezone_read(self):
        doc = [{"defaultProfile": "p", "store": {"p": {"timezone": "Europe/London"}}}]
        self.assertEqual(profile_range(doc)["timezone"], "Europe/London")


class PumpStateTest(unittest.TestCase):
    def test_fields_extracted(self):
        row = {"pump": {
            "reservoir": 210.5, "battery": {"percent": 90},
            "iob": {"iob": 2.25}, "autoMode": {"shieldState": "AUTO_BASAL"},
            "extended": {"Sensor remaining": "150 h", "Pump software": "9.9T",
                         "Pump model": "TEST"}}}
        p = pump_state(row)
        self.assertEqual(p["reservoir"], 210.5)
        self.assertEqual(p["battery"], 90)
        self.assertEqual(p["iob"], 2.25)
        self.assertEqual(p["sensor_hours"], 150.0)
        self.assertEqual(p["smartguard"], "AUTO_BASAL")
        self.assertEqual(p["model"], "TEST")

    def test_empty_row_is_safe(self):
        p = pump_state({})
        self.assertIsNone(p["reservoir"])
        self.assertIsNone(p["sensor_hours"])


class AgeTest(unittest.TestCase):
    def test_current_reading_says_nothing(self):
        points = [(_utc(2026, 8, 17, 12, 0), 6.0)]
        self.assertEqual(format_age(points, _utc(2026, 8, 17, 12, 3)), "")

    def test_stale_reading_is_announced(self):
        """The old chart drew stale data full-width and said nothing."""
        points = [(_utc(2026, 8, 17, 9, 0), 6.0)]
        text = format_age(points, _utc(2026, 8, 17, 12, 0))
        self.assertIn("3 h ago", text)
        self.assertIn("stopped", text)

    def test_no_points(self):
        self.assertEqual(format_age([], _utc(2026, 8, 17)), "no readings")


class SvgTest(unittest.TestCase):
    def _render(self, points=None, low=3.9, high=10.0, now=None, pump=None,
                removed=0, hours=24, tz="UTC"):
        # `or` would treat an empty list as "not supplied"; an empty window is
        # exactly the case one of these tests exists to cover.
        if points is None:
            points = _points(12, _utc(2026, 8, 17, 12))
        now = now or _utc(2026, 8, 17, 13)
        return build_svg(points, hours, low, high, dt.timezone.utc, tz,
                         pump or {}, now, removed_dupes=removed)

    def test_document_is_well_formed_xml(self):
        svg = self._render()
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))

    def test_avg_label_is_mmol_not_divided_twice(self):
        """Regression from v0.1.0: the label was divided by 18 twice."""
        svg = self._render()
        self.assertIn("avg 8.0", svg)
        self.assertNotIn("avg 0.4", svg)

    def test_axis_unit_is_labelled(self):
        self.assertIn("mmol/L", self._render())

    def test_trace_is_drawn(self):
        svg = self._render()
        self.assertIn("<polyline", svg)

    def test_target_band_uses_the_profile_range(self):
        svg = self._render(low=4.5, high=8.0)
        self.assertIn("4.5", svg)
        self.assertIn("TIR", svg)
        self.assertIn("(4.5-8)", svg)

    def test_low_segment_is_red_and_high_is_blue(self):
        points = [( _utc(2026, 8, 17, 12, 0), 3.0),
                  (_utc(2026, 8, 17, 12, 5), 6.0),
                  (_utc(2026, 8, 17, 12, 10), 14.0)]
        svg = self._render(points=points, now=_utc(2026, 8, 17, 13))
        self.assertIn(COLOUR_LOW, svg)
        self.assertIn(COLOUR_HIGH, svg)

    def test_stale_chart_says_so_in_the_footer(self):
        points = _points(6, _utc(2026, 8, 17, 6))
        svg = self._render(points=points, now=_utc(2026, 8, 17, 12))
        self.assertIn("sensor may have stopped", svg)

    def test_x_axis_anchors_to_now_not_to_the_last_reading(self):
        """A stale trace must not stretch to fill the frame."""
        early = _points(6, _utc(2026, 8, 17, 0))
        svg_early = self._render(points=early, now=_utc(2026, 8, 17, 12))
        late = _points(6, _utc(2026, 8, 17, 11, 30))
        svg_late = self._render(points=late, now=_utc(2026, 8, 17, 12))
        # The late trace's rightmost x must be further right than the early one.
        def rightmost(svg):
            xs = []
            for part in svg.split("points=\"")[1:]:
                for pair in part.split('"')[0].split():
                    xs.append(float(pair.split(",")[0]))
            return max(xs) if xs else 0
        self.assertGreater(rightmost(svg_late), rightmost(svg_early) + 100)

    def test_duplicate_count_appears_when_present(self):
        svg = self._render(removed=7)
        self.assertIn("7 duplicate timestamps collapsed", svg)

    def test_pump_state_in_footer(self):
        pump = {"iob": 2.4, "reservoir": 210.0, "battery": 90, "sensor_hours": 150.0,
                "smartguard": "AUTO_BASAL"}
        svg = self._render(pump=pump)
        self.assertIn("IOB 2.4 U", svg)
        self.assertIn("reservoir 210 U", svg)
        self.assertIn("auto basal", svg)

    def test_no_points_still_produces_valid_svg(self):
        svg = self._render(points=[])
        ET.fromstring(svg)
        self.assertIn("no readings", svg)

    def test_every_coordinate_is_inside_the_canvas(self):
        """A stray point outside the frame is invisible but still in the file."""
        svg = self._render()
        root = ET.fromstring(svg)
        for node in root.iter():
            if node.tag.endswith("polyline"):
                for pair in node.get("points").split():
                    x, y = (float(n) for n in pair.split(","))
                    self.assertGreaterEqual(x, 0, f"x={x} off canvas")
                    self.assertLessEqual(x, 900)
                    self.assertGreaterEqual(y, 0)
                    self.assertLessEqual(y, 340)

    def test_xml_special_characters_are_escaped(self):
        svg = self._render(tz='A<B & "C"')
        ET.fromstring(svg)


class MainTest(unittest.TestCase):
    """`main()` reads the wall clock, so the fixtures live relative to now."""

    @staticmethod
    def _recent_entries(count=5, spacing_min=5, sgv=144):
        now = dt.datetime.now(dt.timezone.utc)
        return [{"date": int((now - dt.timedelta(minutes=spacing_min * i)).timestamp() * 1000),
                 "sgv": sgv} for i in range(count)]

    def test_writes_the_file_and_reports_the_count(self):
        entries = self._recent_entries()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "cgm.svg")
            argv = ["ns-cgm-graph", "--hours", "24", "--out", out, "--tz", "UTC"]
            with patch("ns_cgm_graph.fetch_entries", return_value=entries), \
                    patch("ns_cgm_graph.fetch_profile",
                          return_value={"low": 3.9, "high": 10.0, "timezone": None,
                                        "found": False}), \
                    patch("ns_cgm_graph.fetch_devicestatus", return_value={}), \
                    patch.object(sys, "argv", argv):
                self.assertEqual(main(), 0)
            with open(out) as f:
                svg = f.read()
        ET.fromstring(svg)
        self.assertIn("<polyline", svg)

    def test_no_entries(self):
        with patch("ns_cgm_graph.fetch_entries", return_value=[]), \
                patch.object(sys, "argv", ["x", "--out", "/dev/null"]):
            self.assertEqual(main(), 0)

    def test_network_failure_exits_2_with_the_url(self):
        with patch("ns_cgm_graph.fetch_entries",
                   side_effect=NightscoutError("cannot reach http://x/y: refused")), \
                patch.object(sys, "argv", ["x", "--out", "/dev/null"]):
            self.assertEqual(main(), 2)

    def test_zero_hours_refused(self):
        with patch.object(sys, "argv", ["x", "--hours", "0"]):
            self.assertEqual(main(), 2)

    def test_bad_timezone_is_reported_not_silently_swapped(self):
        entries = self._recent_entries(3)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "cgm.svg")
            with patch("ns_cgm_graph.fetch_entries", return_value=entries), \
                    patch("ns_cgm_graph.fetch_profile",
                          return_value={"low": 3.9, "high": 10.0, "timezone": None,
                                        "found": False}), \
                    patch("ns_cgm_graph.fetch_devicestatus", return_value={}), \
                    patch.object(sys, "argv",
                                 ["x", "--out", out, "--tz", "Not/AZone"]):
                main()
            with open(out) as f:
                svg = f.read()
        self.assertIn("could not resolve", svg)


if __name__ == "__main__":
    unittest.main()
