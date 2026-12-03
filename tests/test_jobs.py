import unittest
from datetime import UTC, datetime

from canary.jobs import Job, from_api, percentile, summarize

T0 = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)


def job(conclusion="success", annotations=(), pool="runner-canary", startup=10):
    started = T0.replace(second=startup) if startup is not None else None
    return Job(id=1, scale_set=pool, conclusion=conclusion, created_at=T0, started_at=started, annotations=annotations)


class JobsTest(unittest.TestCase):
    def test_shutdown_signal_counts_as_runner_lost(self):
        self.assertTrue(job("failure", ("The runner has received a shutdown signal.",)).runner_lost)

    def test_lost_communication_counts(self):
        self.assertTrue(job("failure", ("The self-hosted runner lost communication with the server.",)).runner_lost)

    def test_test_failure_does_not_count(self):
        self.assertFalse(job("failure", ("Process completed with exit code 1.",)).runner_lost)

    def test_success_never_counts(self):
        self.assertFalse(job("success", ("The runner has received a shutdown signal.",)).runner_lost)

    def test_percentile_nearest_rank(self):
        self.assertEqual(percentile(list(range(1, 101)), 0.95), 95)
        self.assertIsNone(percentile([], 0.95))

    def test_summarize_ignores_other_pools_and_in_progress(self):
        jobs = [job(), job(pool="runner-stable"), job(conclusion=None), job("failure", ("lost communication with the server",))]
        stats = summarize(jobs, "runner-canary")
        self.assertEqual((stats.jobs, stats.runner_lost), (2, 1))
        self.assertEqual(stats.runner_lost_rate, 0.5)

    def test_from_api_picks_scale_set_label(self):
        raw = {
            "id": 5,
            "labels": ["self-hosted", "runner-canary"],
            "conclusion": "success",
            "created_at": "2026-12-03T10:00:00Z",
            "started_at": "2026-12-03T10:00:30Z",
        }
        parsed = from_api(raw, pools={"runner-canary", "runner-stable"})
        self.assertEqual(parsed.scale_set, "runner-canary")
        self.assertEqual(parsed.startup_seconds, 30)


if __name__ == "__main__":
    unittest.main()
