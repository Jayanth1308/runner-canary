import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from canary.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def run(fixture):
    buffer = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        metrics = Path(tmp) / "canary.prom"
        with redirect_stdout(buffer):
            code = main(
                [
                    "evaluate",
                    "--policy",
                    str(ROOT / "rollout.yaml"),
                    "--jobs",
                    str(FIXTURES / fixture),
                    "--github-output",
                    str(out),
                    "--metrics-out",
                    str(metrics),
                ]
            )
        return code, json.loads(buffer.getvalue()), out.read_text(), metrics.read_text()


class DecideTest(unittest.TestCase):
    def test_healthy_canary_is_promoted(self):
        code, report, output, metrics = run("jobs-healthy.json")
        self.assertEqual((code, report["action"]), (0, "promote"))
        self.assertIn("action=promote", output)
        self.assertIn('runner_canary_decision{action="promote"} 1', metrics)

    def test_test_failures_do_not_block_promotion(self):
        _, report, _, _ = run("jobs-healthy.json")
        self.assertEqual(report["canary"]["runner_lost_rate"], 0)

    def test_runner_lost_rolls_back(self):
        code, report, output, _ = run("jobs-runner-lost.json")
        self.assertEqual((code, report["action"]), (2, "rollback"))
        self.assertTrue(any("runner-lost rate" in r for r in report["reasons"]))
        self.assertIn("action=rollback", output)

    def test_too_early_holds(self):
        code, report, _, _ = run("jobs-too-early.json")
        self.assertEqual((code, report["action"]), (0, "hold"))
        self.assertTrue(any("jobs on the canary" in r for r in report["reasons"]))
        self.assertTrue(any("baked" in r for r in report["reasons"]))

    def test_slow_startup_rolls_back(self):
        _, report, _, _ = run("jobs-slow-start.json")
        self.assertEqual(report["action"], "rollback")
        self.assertTrue(any("startup p95" in r for r in report["reasons"]))

    def test_hosted_jobs_are_ignored(self):
        _, report, _, _ = run("jobs-healthy.json")
        self.assertEqual(report["stable"]["jobs"] + report["canary"]["jobs"], 165)


if __name__ == "__main__":
    unittest.main()
