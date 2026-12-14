import json
import tempfile
import unittest
import wave
from pathlib import Path
from voice_eval.example import example,dump
from voice_eval.assemble import assemble
from voice_eval.core import evaluate,validate,local_audio,inspect_audio,digest
from voice_eval.listening import packet,aggregate,DIMS
from voice_eval.metrics import normalize,alignment,cer,cosine,paired_ci


class Lab(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.doc=example()
        self.path=self.root/'pairs.json'

    def run_lab(self):
        dump(self.path,self.doc)
        return evaluate(self.path)

    def test_edits(self):
        self.assertEqual(alignment("猫叫","狗叫了"),dict(S=1,D=0,I=1,N=2))
        self.assertEqual(cer([alignment('猫',''),alignment('一二三','一二三')]),.25)

    def test_normalization(self):
        self.assertEqual(normalize("８ 点！"),"8点")
        for x,y in [('1.2','12'),('不关灯','关灯'),('一两个','12个'),('二','两'),('−2','2')]:
            self.assertNotEqual(normalize(x),normalize(y))

    def test_vectors(self):
        self.assertEqual(cosine([3,0],[2,0]),1.)
        for v in [None,[0,0],[1],[float('nan'),2]]:
            with self.assertRaises(ValueError): cosine([1,2],v)

    def test_signed_change(self):
        r=self.run_lab()
        self.assertAlmostEqual(r['slices']['long']['delta'],-.04)
        self.assertEqual(r['slices']['long']['lower'],3)
        self.assertEqual(paired_ci([2,2]),[2,2])
        self.assertIsNone(paired_ci([1]))

    def test_pairing(self):
        for field in ['spoken','condition_id','eval_ref_id']:
            p=example()
            p['pairs'][0]['base'][field]='changed'
            with self.assertRaises(ValueError): validate(p)
        data = example()
        items = data.pop("pairs")
        dump(self.root / "protocol.json", data)
        for side in ("base", "trial"):
            rows = [dict(id=row["id"], **row.pop(side)) for row in reversed(items)]
            (self.root / f"{side}.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
        path = self.root / "items.jsonl"
        path.write_text("\n".join(map(json.dumps, items)), encoding="utf8")
        self.assertEqual(assemble(self.root), example())
        for bad in (items[:-1], items + [items[0]]):
            path.write_text("\n".join(map(json.dumps, bad)), encoding="utf8")
            with self.assertRaises(ValueError):
                assemble(self.root)

    def test_duplicate(self):
        self.doc['pairs']*=2
        with self.assertRaises(ValueError): validate(self.doc)

    def test_coverage(self):
        p=self.doc['pairs']
        p[0]['base']['asr']=None
        p[1]['trial']['embedding']=None
        p[2]['trial'].update(status='failed',reason='timeout')
        r=self.run_lab()['all']
        self.assertEqual((r['n'],r['cer_pairs'],r['sim_pairs'],r['trial']['success']),(8,6,6,7))

    def test_audio_contract(self):
        with self.assertRaises(ValueError): local_audio(self.root,'../escape.wav')
        self.audio()
        with self.assertRaises(ValueError): inspect_audio(self.root,dict(wav='x.wav',sha256='bad'))

    def audio(self):
        f=self.root/'x.wav'
        with wave.open(str(f),'wb') as out:
            out.setparams((1,2,8000,0,'NONE','NONE'))
            out.writeframes(b'\x00\x00'*800)
        for p in self.doc['pairs']:
            for side in ['base','trial']:
                p[side].update(wav='x.wav',sha256=digest(f.read_bytes()))
        dump(self.path,self.doc)

    def votes(self,mode,judge,vote):
        k=packet(self.path,self.root/judge,judge,mode,33)
        v={'packet':k['packet'],'answers':{}}
        for i,(uid,order) in k['items'].items():
            val='AB'[order.index(vote)] if vote in ['base','trial'] else vote
            v['answers'][i]=dict.fromkeys(DIMS,val)
            v['answers'][i]['note']='fixture'
        return k,v

    def test_blind_order(self):
        self.audio()
        a=self.votes('ab','r1','trial')
        b=self.votes('ab','r2','tie')
        out=aggregate([a,b])['dimensions']['content']
        self.assertEqual(out['rates'],dict(trial=.5,base=0.,tie=.5))
        with self.assertRaises(ValueError): aggregate([a,a])

    def test_score(self):
        self.audio()
        a=self.votes('numeric','r1','4')
        self.assertEqual(aggregate([a])['dimensions']['clarity']['base']['score'],4)

    def test_abstain(self):
        self.audio()
        a=self.votes('ab','r1','NA')
        self.assertIsNone(aggregate([a])['dimensions']['clarity']['rates']['base'])
        a[1]['answers']['1']['note']=''
        with self.assertRaises(ValueError): aggregate([a])

    def test_equal_pair_weight(self):
        self.audio()
        a=self.votes('ab','r1','trial')
        b=self.votes('ab','r2','base')
        for i,(uid,order) in b[0]['items'].items():
            if uid!='t01': b[1]['answers'][i]['fluency']='NA'
        self.assertAlmostEqual(aggregate([a,b])['dimensions']['fluency']['rates']['base'],.0625)

    def test_reference_identity(self):
        self.doc["pairs"][0]["speaker_ref"] = [-1, 0]
        with self.assertRaisesRegex(ValueError, "conflicting vectors"):
            self.run_lab()

    def test_batch_embedding_dimensions(self):
        item = self.doc["pairs"][0]
        item["speaker_ref"] = [1, 0, 0]
        item["eval_ref_id"] = "new-reference"
        for key in ("base", "trial"):
            item[key]["eval_ref_id"] = "new-reference"
            item[key]["embedding"].append(0)
        with self.assertRaisesRegex(ValueError, "dimension"):
            self.run_lab()

    def test_protocol_types_and_versions(self):
        for key, value in (("schema", True), ("schema", 1.0), ("base_id", " demo-a"),
                           ("speaker_version", "not-measured"), ("asr_version", "not-measured")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate(dict(self.doc, **{key: value}))
        for item in self.doc["pairs"]:
            item["speaker_ref"] = None
            for side in ("base", "trial"):
                item[side].update(asr=None, embedding=None)
        validate(dict(self.doc, asr_version="not-measured", speaker_version="not-measured"))

    def test_failed_generation_requires_text(self):
        for reason in (504, " ", None, {"code": "timeout"}):
            self.doc["pairs"][0]["base"].update(status="failed", reason=reason)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "reason"):
                self.run_lab()

    def test_modified_key(self):
        self.audio()
        key, vote = self.votes("ab", "judge", "trial")
        self.assertEqual(aggregate([(key, vote)])["dimensions"]["content"]["rates"]["trial"], 1)
        key["items"]["1"][1].reverse()
        with self.assertRaisesRegex(ValueError, "modified listening key"):
            aggregate([(key, vote)])

    def test_numeric_disjoint_coverage(self):
        self.doc["pairs"] = self.doc["pairs"][:2]
        self.audio()
        key, vote = self.votes("numeric", "judge", "5")
        for index, (uid, order) in key["items"].items():
            vote["answers"][index]["clarity"] = {
                ("t01", "base"): "5", ("t02", "trial"): "1",
            }.get((uid, order[0]), "NA")
        result = aggregate([(key, vote)])["dimensions"]["clarity"]
        self.assertEqual((result["base"]["score"], result["trial"]["score"]), (5, 1))
        self.assertEqual(result["paired"], {
            "covered": 0, "pairs": 2, "base": None, "trial": None, "delta": None,
        })

    def test_numeric_partial_coverage(self):
        self.doc["pairs"] = self.doc["pairs"][:2]
        self.audio()
        key, vote = self.votes("numeric", "judge", "4")
        for index, (uid, order) in key["items"].items():
            if order[0] == "trial":
                vote["answers"][index]["content"] = "NA" if uid == "t01" else "3"
            elif uid == "t01":
                vote["answers"][index]["content"] = "1"
        result = aggregate([(key, vote)])["dimensions"]["content"]
        self.assertEqual(result["base"]["score"], 2.5)
        self.assertEqual(result["paired"], {
            "covered": 1, "pairs": 2, "base": 4, "trial": 3, "delta": -1,
        })
