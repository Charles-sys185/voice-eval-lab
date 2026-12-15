"""Regression tests for the opt-in policy comparison. No external ASR calls."""
import json
from pathlib import Path
import unittest

from voice_eval.cer_audit import audit, candidate
from voice_eval.core import digest
from voice_eval.metrics import normalize


FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "cer-audit"


def encoded(*items):
    return b"\n".join(json.dumps(item, ensure_ascii=False).encode("utf8") for item in items)


def sample(uid="s", ref="开窗", hyp="关窗"):
    return {"id": uid, "reference": ref, "asr": hyp}


class AuditTests(unittest.TestCase):
    def test_stored_report_and_unchanged_baseline(self):
        data = (FIXTURES / "fixed.jsonl").read_bytes()
        out = audit(data, "authored")
        expected = json.loads((FIXTURES / "expected.json").read_text(encoding="utf8"))
        self.assertEqual(out, expected)
        self.assertEqual(out["source_sha256"], digest(data))
        self.assertEqual((out["before"]["edits"], out["before"]["N"]), (41, 119))
        self.assertEqual((out["after"]["edits"], out["after"]["N"]), (18, 123))
        for item, line in zip(out["rows"], data.splitlines(), strict=True):
            self.assertEqual(item["id"], json.loads(line)["id"])
            for key in ("reference", "asr"):
                self.assertEqual(item["raw"][key], json.loads(line)[key])
                self.assertEqual(item["before"][key], normalize(item["raw"][key]))

    def test_clock_and_unit_rewrites(self):
        for source, expected in (
            ("早上08:01出发", "早上八点零一分出发"),
            ("定在２０：００", "定在二十点整"),
            ("倒入0.75升", "倒入零点七五升"),
            ("请倒入，6mL", "请倒入六毫升"),
            ("限重13kg", "限重十三千克"),
            ("温度6℃", "温度六摄氏度"),
        ):
            with self.subTest(source=source):
                value, trace = candidate(source)
                self.assertEqual(value, expected)
                self.assertEqual(len(trace), 1)
                self.assertEqual(candidate(value), (value, []))

    def test_unlicensed_contexts_remain_untouched(self):
        for source in (
            "比分12:15", "请在24:10出发", "时间是18:66", "上午11:09:20", "编号07",
            "01分钟", "两三张", "十几米", "1,234米", "1 23米", "2.301克", "-5米",
            "− 5米", "S12kg", "3km/h", "2至5米", "1.2.3升", "3米²", "36千克每小时",
        ):
            with self.subTest(source=source):
                self.assertEqual(candidate(source), (normalize(source), []))

    def test_semantic_differences_survive(self):
        for ref, hyp in (
            ("请勿启用", "请启用"), ("准备两三张", "准备23张"),
            ("上午10:03集合", "上午十点三十分集合"), ("8kg", "八克"),
            ("0.40升", "零点四升"), ("二小时", "两小时"), ("−5米", "5米"),
        ):
            with self.subTest(ref=ref, hyp=hyp):
                self.assertGreater(audit(encoded(sample(ref=ref, hyp=hyp)))["after"]["edits"], 0)

    def test_denominator_only_and_error_growth(self):
        out = audit(encoded(sample("a", "35分钟", "36分钟"), sample("b", "34分钟", "3分钟")))
        self.assertEqual(out["changed_cer_ids"], ["a", "b"])
        self.assertEqual(out["changed_N_ids"], ["a", "b"])
        self.assertEqual(out["more_edits"], ["b"])
        self.assertEqual(out["rows"][0]["delta_edits"], 0)
        self.assertEqual(out["rows"][1]["delta_edits"], 1)
        self.assertAlmostEqual(out["before"]["cer"], 2/8)
        self.assertAlmostEqual(out["after"]["cer"], 3/10)

    def test_missing_is_not_silence(self):
        valid = audit(encoded(sample("a", "醒来", ""), sample("b", "打开窗帘", "打开窗帘")))
        self.assertEqual(valid["after"]["D"], 2)
        self.assertEqual(valid["after"]["cer"], 2 / 6)
        for data in (b"", encoded(sample(hyp=None)), encoded(sample(ref="？ ")),
                     encoded(sample(), sample()), encoded(sample(uid=1)), encoded(sample(uid="  "))):
            with self.subTest(data=data), self.assertRaises(ValueError):
                audit(data)

    def test_each_side_is_independent(self):
        left = audit(encoded(sample("a", "15分钟", "十五分钟")))["rows"][0]
        right = audit(encoded(sample("a", "15分钟", "5分钟")))["rows"][0]
        self.assertEqual(left["after"]["reference"], right["after"]["reference"])
        self.assertEqual(left["trace"]["reference"], right["trace"]["reference"])
        self.assertFalse(left["trace"]["asr"])
        self.assertEqual(right["trace"]["asr"][0]["to"], "五分钟")
