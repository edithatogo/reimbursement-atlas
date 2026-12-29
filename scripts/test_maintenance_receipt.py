"""Isolated ordinary synthetic tests for the receipt summarizer."""
import unittest

from maintenance_receipt import summarize


class TestReceipt(unittest.TestCase):
    def setUp(self):
        self.row = {
            "repository": "example/fixture",
            "run_id": 1,
            "attempt": 1,
            "workflow": "maintenance",
            "workflow_conclusion": "success",
            "artifact_ids": [42],
            "candidate_artifact_id": 42,
            "publish_job_conclusion": "skipped",
            "pr_job_conclusion": "skipped",
        }

    def test_success_not_merge(self):
        receipt = summarize([self.row])
        self.assertEqual(receipt["counts"]["candidate_artifacts"], 1)
        self.assertEqual(receipt["counts"]["verified_receiving_merges"], 0)
        self.assertIsNone(receipt["runs"][0]["reviewed_pr"])

    def test_duplicate_fails(self):
        with self.assertRaises(ValueError):
            summarize([self.row, self.row])

    def test_missing_candidate_fails(self):
        with self.assertRaises(ValueError):
            summarize([{**self.row, "artifact_ids": []}])

    def test_order_invariant(self):
        a = {**self.row, "run_id": 2}
        self.assertEqual(summarize([a, self.row]), summarize([self.row, a]))

    def test_absent_is_unverified(self):
        receipt = summarize(
            [{**self.row, "artifact_ids": [], "candidate_artifact_id": None}]
        )
        self.assertEqual(receipt["runs"][0]["observed_phase"], "unverified")


if __name__ == "__main__":
    unittest.main()
