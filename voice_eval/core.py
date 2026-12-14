"""Pair validation, quality gates, aggregation and review queue."""
import hashlib
import io
import json
import re
import wave
from pathlib import Path
from .metrics import normalize, alignment, cer, cosine, paired_ci, mean, vector_norm

SIDES=('base','trial')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local_audio(root, file):
    if not isinstance(file, str) or Path(file).anchor:
        raise ValueError("expected a relative WAV path")
    p=(root/file).resolve()
    if not p.is_relative_to(root.resolve()) or p.suffix.lower()!='.wav':
        raise ValueError("WAV must be inside the manifest directory")
    return p


def read_audio(root, side):
    if side.get('wav') is None and side.get('sha256') is None:
        return None, None
    path=local_audio(root,side.get('wav'))
    audio = path.read_bytes()
    if digest(audio)!=side.get('sha256'):
        raise ValueError("audio hash mismatch")
    with wave.open(io.BytesIO(audio),'rb') as f:
        n=f.getnframes()
        if n<=0 or f.getframerate()<=0 or f.getnchannels()!=1 or f.getsampwidth()!=2 or len(f.readframes(n))!=n*2:
            raise ValueError('expected nonempty mono PCM16 WAV')
        return dict(seconds=n/f.getframerate(), rate=f.getframerate(), sha256=side['sha256']), audio


def inspect_audio(root, side):
    return read_audio(root, side)[0]


def valid_text(value):
    return isinstance(value, str) and bool(value.strip())


def validate(doc):
    if (not isinstance(doc, dict) or type(doc.get("schema")) is not int or doc["schema"] != 1
            or not isinstance(doc.get("pairs"), list) or not doc["pairs"]
            or doc.get("mode") not in ("fixture", "import", "local-audio")):
        raise ValueError("unsupported manifest or empty pairs")
    for k in ('asr_version','speaker_version','normalization','base_id','trial_id'):
        if not valid_text(doc.get(k)) or doc[k] != doc[k].strip():
            raise ValueError("protocol missing "+k)
    if doc["normalization"]!="conservative-v1" or doc["base_id"]==doc["trial_id"]:
        raise ValueError("check protocol and system identity")
    seen=set()
    references = {}
    dimension = None
    for p in doc["pairs"]:
        uid = p.get("id") if isinstance(p, dict) else None
        if not isinstance(uid, str) or not re.fullmatch("[A-Za-z0-9_-]{1,60}", uid) or uid in seen:
            raise ValueError("bad/duplicate pair ID")
        seen.add(uid)
        for field in ('original','spoken','reference','condition_id','eval_ref_id','scene','slice'):
            if not valid_text(p.get(field)):
                raise ValueError(uid+" invalid field "+field)
        if not normalize(p["reference"]):
            raise ValueError("empty normalized reference")
        ref = p.get("speaker_ref")
        if ref is not None:
            if doc["speaker_version"] == "not-measured":
                raise ValueError(uid + " speaker vector without an encoder version")
            vector_norm(ref)
            if dimension is not None and dimension != len(ref):
                raise ValueError(uid + " inconsistent embedding dimension in batch")
            dimension = len(ref)
            if references.setdefault(p["eval_ref_id"], ref) != ref:
                raise ValueError(uid + " conflicting vectors for the same eval_ref_id")
        for side in SIDES:
            v=p.get(side)
            if not isinstance(v, dict) or any(p[k]!=v.get(k) for k in ('spoken','condition_id','eval_ref_id')):
                raise ValueError(uid+" unpaired input/reference")
            if v.get("status") not in ("ok","failed"):
                raise ValueError("unknown generation status")
            if v["status"] == "failed":
                if not valid_text(v.get("reason")):
                    raise ValueError(uid + " failed generation requires a nonempty text reason")
                continue
            if v.get("asr") is not None:
                if not isinstance(v["asr"], str) or doc["asr_version"] == "not-measured":
                    raise ValueError(uid + " invalid transcript or missing ASR version")
            if v.get("embedding") is not None:
                vector_norm(v["embedding"])
                if ref is None or len(ref) != len(v["embedding"]):
                    raise ValueError(uid + " missing or dimensionally incompatible speaker_ref")


def observe(p,v,root):
    if v['status']=='failed':
        return dict(error=v['reason'],sim=None,counts=None,raw_counts=None,audio=None)
    audio=inspect_audio(root,v)
    # null = no ASR result. Empty string = ASR observed no characters.
    ref=normalize(p['reference'])
    hyp=v.get('asr')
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
    source = path.read_bytes()
    doc=json.loads(source.decode('utf8'))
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
    return dict(manifest_sha256=digest(source),
                protocol={k:v for k,v in doc.items() if k!='pairs'},
                all=summarize(rows),slices={k:summarize([r for r in rows if r['slice']==k])
                for k in sorted(set(r['slice'] for r in rows))},records=rows)
