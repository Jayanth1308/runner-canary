import unittest

from lifecycle import promote, self_update


class LifecycleTest(unittest.TestCase):
    def test_self_update_keeps_the_runner_up(self) -> None:
        self.assertEqual(self_update("running"), "running")

    def test_failed_canary_holds_the_image(self) -> None:
        self.assertEqual(promote(False), "held")

    def test_passed_canary_promotes_the_image(self) -> None:
        self.assertEqual(promote(True), "promoted")


if __name__ == "__main__":
    unittest.main()
