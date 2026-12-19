import contextlib
import io
import json
from unittest.mock import Mock, patch

import map_extractor as m
from tests.support import TempCase, URL


class RunLogTests(TempCase):
    def test_unique_timestamp_directories_and_summary(self):
        with m.RunLog(self.root, "analysis", {"url": URL}) as first:
            first.record("analysis", description="details")
            with m.RunLog(self.root, "extraction", {}) as second:
                second.status = "stopped"
        self.assertNotEqual(first.path, second.path)
        for run, status in [(first, "completed"), (second, "stopped")]:
            self.assertRegex(run.path.name, r"^\d{8}-\d{6}$")
            summary = json.loads((run.path / "summary.json").read_text(encoding="utf-8"))
            events = [json.loads(line) for line in (run.path / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(summary["status"], status)
            self.assertEqual(summary["events"], events)
            self.assertEqual(events[-1]["event"], "finished")

    def test_exception_is_recorded_and_propagated(self):
        with self.assertRaisesRegex(ValueError, "bad input"):
            with m.RunLog(self.root, "analysis", {}) as run:
                raise ValueError("bad input")
        summary = json.loads((run.path / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["status"], "failed")
        self.assertEqual(summary["events"][-2]["error"], "bad input")

    def test_cli_analysis_and_failure_are_logged(self):
        client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        with patch.object(m, "MapGenieClient", return_value=client), patch.object(m, "describe_map_with_availability", return_value="availability"), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(m.main([URL, "--inspect", "--output", str(self.root)]), 0)
            client.inspect_map.side_effect = m.MapGenieError("unavailable")
            self.assertEqual(m.main([URL, "--inspect", "--output", str(self.root)]), 2)
        summaries = [json.loads(path.read_text(encoding="utf-8")) for path in (self.root / "runs").glob("*/summary.json")]
        self.assertEqual({s["status"] for s in summaries}, {"completed", "failed"})
        success = next(s for s in summaries if s["status"] == "completed")
        self.assertEqual(next(e for e in success["events"] if e["event"] == "analysis")["description"], "availability")
