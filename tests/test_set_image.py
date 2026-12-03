import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from canary.__main__ import main
from canary.policy import load

ROOT = Path(__file__).resolve().parents[1]


class SetImageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copy(ROOT / "rollout.yaml", self.tmp / "rollout.yaml")
        shutil.copytree(ROOT / "deploy" / "arc", self.tmp / "arc")
        self.args = ["--policy", str(self.tmp / "rollout.yaml"), "--values-dir", str(self.tmp / "arc")]

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_moves_only_the_named_pool(self):
        before = load(self.tmp / "rollout.yaml")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["set-image", "canary", "ghcr.io/x/actions-runner:9.9.9-1", *self.args]), 0)
        after = load(self.tmp / "rollout.yaml")
        self.assertEqual(after.canary.image, "ghcr.io/x/actions-runner:9.9.9-1")
        self.assertEqual(after.stable.image, before.stable.image)
        self.assertIn("ghcr.io/x/actions-runner:9.9.9-1", (self.tmp / "arc" / "values-canary.yaml").read_text())
        self.assertNotIn("9.9.9", (self.tmp / "arc" / "values-stable.yaml").read_text())

    def test_refuses_latest(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main(["set-image", "stable", "ghcr.io/x/actions-runner:latest", *self.args]), 1)


if __name__ == "__main__":
    unittest.main()
