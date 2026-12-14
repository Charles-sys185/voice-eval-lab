"""Single-reviewer packets. Keep the randomization key separate from the ballot."""
import base64
import json
import random
import re
from html import escape as h
from pathlib import Path
from statistics import fmean
from .core import SIDES, validate, inspect_audio, local_audio, digest
from .example import dump
from .metrics import mean

DIMS=('content','fluency','clarity','stability','expression')
LABELS=('内容准确与听辨','自然与流畅','音质清晰','片内音色稳定','表达适切')
OPTIONS={'ab':['A','B','tie','NA'],'numeric':['1','2','3','4','5','NA']}


def packet(doc_path,out,judge,mode,seed):
    doc=json.loads(doc_path.read_text('utf8'))
    validate(doc)
    if not re.fullmatch('[a-zA-Z0-9_-]{1,40}', judge):
        raise ValueError('use an anonymous rater code')
    rnd=random.Random(f"{seed}-{judge}")
    key={'judge':judge,'mode':mode,'manifest':digest(doc_path.read_bytes()),'items':{}}
    items=[]
    for p in doc['pairs']:
        pair=list(SIDES)
        rnd.shuffle(pair)
        if mode=='ab':
            items.append((p,pair))
        else:
            items.extend([(p,[s]) for s in pair])
    rnd.shuffle(items)
    cards=[]
    for num,(p,order) in enumerate(items,1):
        k=str(num)
        key['items'][k]=[p['id'],order]
        sounds=''
        for ix,s in enumerate(order):
            v=p[s]
            if v['status']!='ok' or inspect_audio(doc_path.parent,v) is None:
                raise ValueError('complete local WAV files required for listening')
            audio=base64.b64encode(local_audio(doc_path.parent,v['wav']).read_bytes()).decode()
            sounds+=f'<label>{chr(ix+65)} <audio controls preload="none" src="data:audio/wav;base64,{audio}"></audio></label>'
        select='<option value="">请选择</option>'+''.join(f'<option>{choice}</option>' for choice in OPTIONS[mode])
        fields=''.join(f'<label>{label}<select required name="{name}">{select}</select></label>' for name,label in zip(DIMS,LABELS))
        cards.append(f'<article data-k="{k}"><b>{num:02}　{h(p["scene"])}</b><p>{h(p["spoken"])}</p>{sounds}<div>{fields}</div><input aria-label="问题描述" placeholder="低分或无法判断时注明时间点与原因"></article>')
    key['packet']=digest(json.dumps(key,sort_keys=True).encode())
    header=('逐维选择 A 或 B。偏好相近选 tie，证据不足选 NA。' if mode=='ab'
            else '逐维独立评分。5 自然无明显问题，4 轻微，3 可感知，2 影响理解，1 严重。证据不足选 NA。')
    template=(Path(__file__).parent/'ballot.html').read_text('utf8')
    page=template.replace('PACKET_ID',key['packet']).replace('INSTRUCTION',header).replace('CARDS',''.join(cards))
    out.mkdir(parents=True,exist_ok=False)
    dump(out/'key.private.json',key)
    (out/'listen.html').write_text(page,encoding='utf8')
    return key


def aggregate(entries):
    if not entries:
        raise ValueError('empty submissions')
    judges=set()
    groups={}
    mode=entries[0][0]['mode']
    root=entries[0][0]['manifest']
    for key,ballot in entries:
        judge=key['judge']
        if (judge in judges or mode!=key['mode'] or root!=key['manifest']
            or ballot['packet']!=key['packet'] or set(ballot['answers'])!=set(key['items'])):
            raise ValueError('duplicate reviewer, missing rows, or incompatible packet')
        judges.add(judge)
        for k,(uid,order) in key['items'].items():
            ans=ballot['answers'][k]
            group=groups.setdefault(uid if mode=='ab' else (uid,order[0]),{d:[] for d in DIMS})
            for dim in DIMS:
                vote=ans[dim]
                if vote not in OPTIONS[mode]:
                    raise ValueError('invalid vote')
                if vote in ('NA','1','2','3') and not ans.get('note','').strip():
                    raise ValueError("low scores and NA require a note")
                if vote=='NA':
                    continue
                group[dim].append(order['AB'.index(vote)] if vote in ('A','B') else vote)
    summary={}
    for dim in DIMS:
        if mode=='ab':
            values=[g[dim] for g in groups.values() if g[dim]]
            summary[dim]=dict(covered=len(values),pairs=len(groups),
                valid_votes=sum(map(len,values)),
                rates={s:mean([v.count(s)/len(v) for v in values]) for s in (*SIDES,'tie')})
        else:
            summary[dim]={}
            for s in SIDES:
                all_votes=[g[dim] for (_,side),g in groups.items() if side==s]
                values=[fmean(map(int,v)) for v in all_votes if v]
                summary[dim][s]=dict(score=mean(values),covered=len(values),items=len(all_votes),
                                     valid_votes=sum(map(len,all_votes)))
    return dict(mode=mode,reviewers=len(judges),manifest=root,dimensions=summary)
