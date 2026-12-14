import tempfile
import unittest
import wave
from pathlib import Path
from voice_eval.example import example,dump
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
        for v in [[0,0],[1],[float('nan'),2]]:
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
