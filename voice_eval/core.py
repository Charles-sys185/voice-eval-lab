"""Pair validation, quality gates, aggregation and review queue."""
import hashlib
import json
import re
import wave
from pathlib import Path
from .metrics import normalize, alignment, cer, cosine, paired_ci, mean

SIDES=('base','trial')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local_audio(root, file):
    p=(root/file).resolve()
    if not p.is_relative_to(root.resolve()) or p.suffix.lower()!='.wav':
        raise ValueError("WAV must be inside the manifest directory")
    return p


def inspect_audio(root, side):
    if not side.get('wav'):
        return None
    path=local_audio(root,side['wav'])
    if digest(path.read_bytes())!=side.get('sha256'):
        raise ValueError("audio hash mismatch")
    with wave.open(str(path),'rb') as f:
        n=f.getnframes()
        if n<=0 or f.getnchannels()!=1 or f.getsampwidth()!=2 or len(f.readframes(n))!=n*2:
            raise ValueError('expected nonempty mono PCM16 WAV')
        return dict(seconds=n/f.getframerate(), rate=f.getframerate(), sha256=side['sha256'])


def validate(doc):
    if doc.get("schema")!=1 or not doc.get('pairs') or doc.get("mode") not in ("fixture","import","local-audio"):
        raise ValueError("unsupported manifest or empty pairs")
    for k in ('asr_version','speaker_version','normalization','base_id','trial_id'):
        if not isinstance(doc.get(k),str) or not doc[k].strip():
            raise ValueError("protocol missing "+k)
    if doc["normalization"]!="conservative-v1" or doc["base_id"]==doc["trial_id"]:
        raise ValueError("check protocol and system identity")
    seen=set()
    for p in doc["pairs"]:
        uid=p["id"]
        if not re.fullmatch("[A-Za-z0-9_-]{1,60}", uid) or uid in seen:
            raise ValueError("bad/duplicate pair ID")
        seen.add(uid)
        for field in ('original','spoken','reference','condition_id','eval_ref_id','scene','slice'):
            if not isinstance(p[field],str) or not p[field].strip():
                raise ValueError(uid+" invalid field "+field)
        if not normalize(p["reference"]):
            raise ValueError("empty normalized reference")
        for side in SIDES:
            v=p[side]
            if any(p[k]!=v[k] for k in ('spoken','condition_id','eval_ref_id')):
                raise ValueError(uid+" unpaired input/reference")
            if v.get("status") not in ("ok","failed"):
                raise ValueError("unknown generation status")
            if v["status"]=="failed" and not v.get("reason"):
                raise ValueError("record the failure reason")


def observe(p,v,root):
    if v['status']=='failed':
        return dict(error=v['reason'],sim=None,counts=None,raw_counts=None,audio=None)
    audio=inspect_audio(root,v)
    # null = no ASR result. Empty string = ASR observed no characters.
    ref=normalize(p['reference'])
    hyp=v.get('asr')
    if hyp is not None and not isinstance(hyp,str):
        raise ValueError("invalid transcript")
    emb=v.get('embedding')
    return dict(error=None,audio=audio,raw_asr=hyp,normalized_asr=normalize(hyp) if hyp is not None else None,
                sim=cosine(emb,p['speaker_ref']) if emb is not None else None,
                raw_counts=alignment(p['reference'],hyp) if hyp is not None else None,
                counts=alignment(ref,normalize(hyp)) if hyp is not None else None)


def summarize(rows):
    cs=[r for r in rows if all(r[s]['counts'] is not None for s in SIDES)]
    ss=[r for r in rows if r['delta'] is not None]
    d=[r['delta'] for r in ss]
    stats=dict(n=len(rows),cer_pairs=len(cs),sim_pairs=len(ss),delta=mean(d),
               lower=sum(x<0 for x in d),ci=paired_ci(d))
    for s in SIDES:
        stats[s]=dict(success=sum(r[s]['error'] is None for r in rows),
                      audio=sum(bool(r[s]['audio']) for r in rows),
                      cer=cer([r[s]['counts'] for r in cs]), raw_cer=cer([r[s]['raw_counts'] for r in cs]),
                      sim=mean([r[s]['sim'] for r in ss]))
    return stats


def evaluate(path):
    doc=json.loads(path.read_text('utf8'))
    validate(doc)
    rows=[]
    for p in doc['pairs']:
        row={k:p[k] for k in ('id','scene','slice','original','spoken','reference','eval_ref_id','condition_id')}
        row['normalized_reference']=normalize(p['reference'])
        flags=[]
        for s in SIDES:
            v=row[s]=observe(p,p[s],path.parent)
            if v['error']:
                flags.append(s+':generation')
                continue
            if v['counts'] is None:
                flags.append(s+':asr_missing')
            elif cer([v['counts']])>0:
                flags.append(s+':transcript_diff')
            elif cer([v['raw_counts']])>0:
                flags.append(s+':format_only')
            if v['sim'] is None:
                flags.append(s+':embedding_missing')
        x,y=row['base']['sim'],row['trial']['sim']
        row['delta']=None if None in (x,y) else y-x
        if row['delta'] is not None and row['delta']<0:
            flags.append('sim_down')
        row['flags']=flags
        rows.append(row)
    return dict(manifest_sha256=digest(path.read_bytes()),
                protocol={k:v for k,v in doc.items() if k!='pairs'},
                all=summarize(rows),slices={k:summarize([r for r in rows if r['slice']==k])
                for k in sorted(set(r['slice'] for r in rows))},records=rows)
