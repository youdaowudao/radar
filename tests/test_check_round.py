import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts"))
import check_round
import collect


def instant(value):
    return check_round.parse_time(value)


def data(updated="2026-10-18T00:38:00Z"):
    return {"updated_at": updated, "scores": [{"model": "gpt-6-astra", "effort": "high", "score": 100.5}]}


class RoundTests(unittest.TestCase):
    def test_fixed_boundaries_and_utc_day_rollover(self):
        cases = {
            "2026-10-18T00:00:00Z": "2026-10-17T18:37:00Z",
            "2026-10-18T00:36:59Z": "2026-10-17T18:37:00Z",
            "2026-10-18T00:37:00Z": "2026-10-18T00:37:00Z",
            "2026-10-18T06:36:59Z": "2026-10-18T00:37:00Z",
            "2026-10-18T06:37:00Z": "2026-10-18T06:37:00Z",
            "2026-10-18T12:37:00Z": "2026-10-18T12:37:00Z",
            "2026-10-18T23:59:59Z": "2026-10-18T18:37:00Z",
        }
        for now, expected in cases.items():
            with self.subTest(now=now):
                self.assertEqual(check_round.latest_round(instant(now)), instant(expected))

    def test_delayed_native_schedule_uses_current_plan_not_last_success(self):
        self.assertEqual(check_round.latest_round(instant("2026-10-17T20:53:53Z")), instant("2026-10-17T18:37:00Z"))

    def test_timezone_conversion(self):
        sg = datetime.timezone(datetime.timedelta(hours=8))
        now = datetime.datetime(2026, 10, 18, 8, 57, tzinfo=sg)
        self.assertEqual(check_round.latest_round(now), instant("2026-10-18T00:37:00Z"))

    def test_requested_round_stays_fixed_even_when_job_starts_next_round(self):
        start = "2026-10-18T00:37:00Z"
        self.assertEqual(check_round.resolve_round(start, instant("2026-10-18T08:00:00Z")), instant(start))

    def test_invalid_rounds_rejected(self):
        for value in ("2026-10-18T06:37:00Z", "2026-10-18T01:17:00Z", "2026-10-18T00:37:01Z",
                      "2026-02-30T00:37:00Z", "2026-10-18T08:37:00+08:00", "2026-10-18T00:37:00Z\n"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_round.resolve_round(value, instant("2026-10-18T00:57:00Z"))


class CompleteTests(unittest.TestCase):
    def setUp(self):
        self.start = instant("2026-10-18T00:37:00Z")
        self.now = instant("2026-10-18T01:17:00Z")

    def complete(self, obj):
        return check_round.is_complete(obj, self.start, self.now)

    def test_0454_singapore_is_not_success_for_0837_round(self):
        self.assertFalse(self.complete(data("2026-10-17T20:54:59Z")))

    def test_finished_round_skips_both_backups_and_late_native_run(self):
        obj = data()
        for now in ("2026-10-18T00:57:00Z", "2026-10-18T01:17:00Z", "2026-10-18T03:53:53Z"):
            self.assertTrue(check_round.is_complete(obj, self.start, instant(now)))

    def test_green_partial_run_with_old_timestamp_still_needs_backup(self):
        obj = data("2026-10-17T20:54:59Z")
        obj["scores"][0]["score"] = 101
        self.assertFalse(self.complete(obj))

    def test_completion_at_boundary_counts(self):
        self.assertTrue(self.complete(data("2026-10-18T00:37:00Z")))

    def test_unknown_or_future_timestamp_does_not_suppress_backup(self):
        for value in (None, "invalid", "2026-10-18T01:17:01Z", "2026-02-30T00:38:00Z"):
            with self.subTest(value=value):
                self.assertFalse(self.complete(data(value)))

    def test_malformed_data_does_not_suppress_backup(self):
        for obj in (None, [], {}, {"updated_at": data()["updated_at"], "scores": []}):
            self.assertFalse(self.complete(obj))
        for cell in ({}, [], {"model": "m", "effort": [], "score": 1},
                     {"model": "m", "effort": "high", "score": True},
                     {"model": "m", "effort": "high", "score": float("nan")},
                     {"model": "m", "effort": "high", "score": 151}):
            obj = data()
            obj["scores"] = [cell]
            self.assertFalse(self.complete(obj))
        obj = data()
        obj["scores"] *= 2
        self.assertFalse(self.complete(obj))

    def test_every_collected_effort_is_complete(self):
        self.assertIn("persistent", collect.EFFORTS)
        for effort in collect.EFFORTS:
            obj = data()
            obj["scores"][0]["effort"] = effort
            with self.subTest(effort=effort):
                self.assertTrue(self.complete(obj))
        obj["scores"][0]["effort"] = "unknown"
        self.assertFalse(self.complete(obj))

    def test_valid_null_score_is_complete(self):
        obj = data()
        obj["scores"][0]["score"] = None
        self.assertTrue(self.complete(obj))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = os.path.join(self.directory.name, "radar.json")
        self.now = instant("2026-10-18T00:57:00Z")

    def invoke(self, obj=None, extra=()):
        if obj is not None:
            with open(self.path, "w") as target:
                json.dump(obj, target)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_round.main(["--data", self.path, *extra], now=self.now)
        return code, out.getvalue(), err.getvalue()

    def test_missing_file_collects(self):
        code, out, _ = self.invoke()
        self.assertEqual(code, 0)
        self.assertEqual(out, "round_start=2026-10-18T00:37:00Z\ncollect=true\n")

    def test_current_file_skips(self):
        code, out, _ = self.invoke(data())
        self.assertEqual(code, 0)
        self.assertIn("collect=false\n", out)

    def test_partial_update_verification_fails_but_preserves_data(self):
        obj = data("2026-10-17T20:54:59Z")
        code, _, _ = self.invoke(obj, ("--require-complete",))
        self.assertEqual(code, 1)
        with open(self.path) as source:
            self.assertEqual(json.load(source), obj)

    def test_complete_update_verification_succeeds(self):
        self.assertEqual(self.invoke(data(), ("--require-complete",))[0], 0)

    def test_invalid_input_has_no_github_outputs(self):
        code, out, _ = self.invoke(extra=("--round-start", "invalid\ncollect=false"))
        self.assertEqual(code, 2)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
