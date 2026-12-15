"""End-to-end checks for review provenance and regression exports."""
import json
import tempfile
import unittest
from pathlib import Path

from voice_eval.assemble import assemble
from voice_eval.core import digest, evaluate
from voice_eval.example import dump, example
from voice_eval.report import write
from voice_eval.review import reconcile


class Review(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "pairs.json"
        self.decisions = self.root / "decisions.json"
        self.out = self.root / "review"
        self.rerun = self.root / "rerun.json"
        batch = example()
        batch["pairs"] = batch["pairs"][3:5]
        dump(self.manifest, batch)
        write(self.root, evaluate(self.manifest))
        self.rows = json.loads((self.root / "review.json").read_text("utf8"))
        self.case = self.rows[0]
        self.case.update(owner="r01", evidence="synthetic omission", decision="tts",
                         criterion="negation audible")
        self.next = batch
        self.next["trial_id"] = "new"
        self.next["pairs"][0]["trial"]["asr"] = "先不要关灯"

    def run_case(self, rerun=False):
        dump(self.decisions, self.rows)
        if rerun:
            dump(self.rerun, self.next)
        return reconcile(self.manifest, self.decisions, self.out, self.rerun if rerun else None)

    def sign(self):
        dump(self.rerun, self.next)
        self.case["retest"] = dict(result="passed", evidence="synthetic follow-up",
                                   manifest_sha256=digest(self.rerun.read_bytes()))

    def test_export_round_trip(self):
        summary = self.run_case()
        self.assertEqual(summary["counts"], {"tts": 1, "pending": 1})
        record = self.next["pairs"][0]
        for side in ("base", "trial"):
            row = dict(id=record["id"], **record[side])
            (self.out / f"{side}.jsonl").write_text(json.dumps(row), encoding="utf8")
        dump(self.out / "protocol.json", {k: v for k, v in self.next.items() if k != "pairs"})
        self.assertEqual(assemble(self.out)["pairs"], [record])
        with self.assertRaises(FileExistsError):
            self.run_case()

    def test_other_causes_do_not_create_regression_bank(self):
        self.case.update(decision="asr", criterion=None)
        self.assertEqual(self.run_case()["regression"], [])
        self.assertFalse((self.out / "items.jsonl").exists())

    def test_queue_integrity(self):
        for rows in (self.rows[:-1], self.rows * 2, self.rows + [{"id": "unknown"}]):
            dump(self.decisions, rows)
            with self.assertRaises(ValueError):
                reconcile(self.manifest, self.decisions, self.out)
        for key, value in (("manifest_sha256", "other"), ("hints", []), ("decision", "typo"),
                           ("owner", ""), ("evidence", "  "), ("criterion", None)):
            original = self.case[key]
            self.case[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_case()
            self.case[key] = original

    def test_unflagged_control_can_enter_review(self):
        self.next["pairs"][0]["trial"]["asr"] = "先要关灯"
        item = self.next["pairs"][1]
        for side in ("base", "trial"):
            item[side].update(asr=item["reference"], embedding=[1, 0])
        dump(self.manifest, self.next)
        for row in self.rows:
            row["manifest_sha256"] = digest(self.manifest.read_bytes())
        self.rows[1].update(hints=[], decision="uncertain", owner="r01", evidence="noise")
        result = self.run_case()
        self.assertEqual(result["flagged"], 1)
        self.assertEqual(result["counts"]["uncertain"], 1)

    def test_metric_recovery_alone_does_not_close_case(self):
        check = self.run_case(True)["regression"][0]
        self.assertNotIn("trial:transcript_diff", check["rerun_hints"])
        self.assertEqual(check["status"], "pending")

    def test_example_and_template_are_reproducible(self):
        folder = Path(__file__).resolve().parents[1] / "examples"
        source = folder / "pairs.json"
        write(self.root, evaluate(source))
        self.assertEqual((self.root / "review.json").read_bytes(),
                         (folder / "review.json").read_bytes())
        result = reconcile(source, folder / "reviewed.json", self.out)
        self.assertEqual(result["counts"], {"tts": 1, "asr": 1, "clear": 1, "pending": 5})
        self.assertEqual([r["id"] for r in result["regression"]], ["t04"])

    def test_matching_retest(self):
        self.sign()
        self.assertEqual(self.run_case(True)["regression"][0]["status"], "passed")

    def test_stale_retest_evidence(self):
        self.sign()
        with self.assertRaisesRegex(ValueError, "matching"):
            self.run_case()
        self.next["trial_id"] = "another"
        with self.assertRaisesRegex(ValueError, "matching"):
            self.run_case(True)

    def test_failed_generation_cannot_pass(self):
        self.next["pairs"][0]["trial"].update(status="failed", reason="timeout")
        self.sign()
        with self.assertRaisesRegex(ValueError, "cannot pass"):
            self.run_case(True)

    def test_changed_protocol_or_input(self):
        self.next["trial_id"] = "demo-b"
        with self.assertRaisesRegex(ValueError, "protocol"):
            self.run_case(True)
        self.next["trial_id"] = "new"
        self.next["pairs"][0]["reference"] = "变更读法"
        with self.assertRaisesRegex(ValueError, "changed regression"):
            self.run_case(True)
        self.next["pairs"].pop(0)
        with self.assertRaisesRegex(ValueError, "changed regression"):
            self.run_case(True)
