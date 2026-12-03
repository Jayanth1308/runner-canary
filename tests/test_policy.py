import copy
import unittest
from pathlib import Path

import yaml

from canary.policy import PolicyError, load, parse, parse_duration

ROOT = Path(__file__).resolve().parents[1]
RAW = yaml.safe_load((ROOT / "rollout.yaml").read_text())


class PolicyTest(unittest.TestCase):
    def test_repo_policy_loads(self):
        policy = load(ROOT / "rollout.yaml")
        self.assertEqual(policy.canary.scale_set, "runner-canary")
        self.assertEqual(policy.gates.min_bake_seconds, 6 * 3600)

    def test_durations(self):
        self.assertEqual(parse_duration("30m"), 1800)
        self.assertEqual(parse_duration("2d"), 172800)
        with self.assertRaises(PolicyError):
            parse_duration("soon")

    def test_rejects_unpinned_image(self):
        for image in ("ghcr.io/x/actions-runner", "ghcr.io/x/actions-runner:latest"):
            data = copy.deepcopy(RAW)
            data["canary"]["image"] = image
            with self.assertRaisesRegex(PolicyError, "pin a version"):
                parse(data)

    def test_rejects_same_scale_set(self):
        data = copy.deepcopy(RAW)
        data["canary"]["scale_set"] = data["stable"]["scale_set"]
        with self.assertRaisesRegex(PolicyError, "different scale sets"):
            parse(data)

    def test_rejects_rate_above_one(self):
        data = copy.deepcopy(RAW)
        data["gates"]["max_runner_lost_rate"] = 2
        with self.assertRaisesRegex(PolicyError, "between 0 and 1"):
            parse(data)


if __name__ == "__main__":
    unittest.main()
