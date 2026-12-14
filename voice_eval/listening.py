"""Single-reviewer packets. Keep the randomization key separate from the ballot."""
import base64
import json
import random
import re
from html import escape as h
from pathlib import Path
from statistics import fmean
from .core import SIDES, validate, read_audio, digest
from .example import dump
from .metrics import mean

DIMS=('content','fluency','clarity','stability','expression')
LABELS=('内容准确性','自然流畅度','音质清晰度','音色稳定性','表达适切性')
OPTIONS={'ab':['A','B','tie','NA'],'numeric':['1','2','3','4','5','NA']}


def packet_digest(key):
    """Bind every randomized display position to its manifest and reviewer."""
    fields = {name: value for name, value in key.items() if name != "packet"}
    return digest(json.dumps(fields, sort_keys=True).encode())


def packet(doc_path,out,judge,mode,seed):
    source = doc_path.read_bytes()
    doc=json.loads(source.decode('utf8'))
    validate(doc)
    if not re.fullmatch('[a-zA-Z0-9_-]{1,40}', judge):
        raise ValueError('use an anonymous rater code')
    rnd=random.Random(f"{seed}-{judge}")
    if mode not in OPTIONS:
        raise ValueError("unknown listening mode")
    key={'judge':judge,'mode':mode,'manifest':digest(source),'items':{}}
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
            if v['status']!='ok' or not v.get("wav"):
                raise ValueError('complete local WAV files required for listening')
            _, verified = read_audio(doc_path.parent, v)
            audio=base64.b64encode(verified).decode()
            tag=chr(ix+65) if mode=='ab' else "音频"
            sounds+=f'<label>{tag} <audio controls preload="metadata" src="data:audio/wav;base64,{audio}"></audio></label>'
        choices={'A':'A 更优','B':'B 更优','tie':'持平','NA':'无法判断'}
        select='<option value="">请选择</option>'+''.join(f'<option value="{c}">{choices.get(c,c)}</option>' for c in OPTIONS[mode])
        fields=''.join(f'<label>{label}<select required name="{name}">{select}</select></label>' for name,label in zip(DIMS,LABELS))
        cards.append(f'<article data-k="{k}"><b>样本 {num:02}　/　{h(p["scene"])}</b><p>{h(p["spoken"])}</p><div class="clips">{sounds}</div><div class="fields">{fields}</div><label>听评备注<input aria-label="听评备注" placeholder="记录问题出现的时间、对应词句和可听见的异常"></label></article>')
    key['packet']=packet_digest(key)
    header=('对比同一文本的两段音频，分别评价五项指标。差异不明显时选「持平」，证据不足时选「无法判断」并备注原因。' if mode=='ab'
            else '逐项评分，5 表示无明显问题，4 表示轻微，3 表示明显，2 表示影响理解，1 表示严重失效。1–3 分或无法判断时请备注原因。')
    name='语音合成 A/B 盲评' if mode=='ab' else '语音合成单样本评分'
    template=(Path(__file__).parent/'ballot.html').read_text('utf8')
    page=template.replace('PACKET_ID',key['packet']).replace('PROTOCOL_NAME',name).replace('INSTRUCTION',header).replace('CARDS',''.join(cards))
    out.mkdir(parents=True,exist_ok=False)
    dump(out/'key.private.json',key)
    (out/'listen.html').write_text(page,encoding='utf8')
    return key


def numeric_scores(groups, dim):
    """Separate per-system summaries from comparisons with matched coverage."""
    summary = {}
    scores = {}
    for side in SIDES:
        votes = {uid: item[dim] for (uid, s), item in groups.items() if s == side}
        scores[side] = {uid: fmean(map(int, v)) for uid, v in votes.items() if v}
        summary[side] = dict(score=mean(list(scores[side].values())),
                             covered=len(scores[side]), items=len(votes),
                             valid_votes=sum(map(len, votes.values())))
    paired = sorted(scores["base"].keys() & scores["trial"].keys())
    summary["paired"] = {
        "covered": len(paired),
        "pairs": summary["base"]["items"],
        "base": mean([scores["base"][uid] for uid in paired]),
        "trial": mean([scores["trial"][uid] for uid in paired]),
        "delta": mean([scores["trial"][uid] - scores["base"][uid] for uid in paired]),
    }
    return summary


def aggregate(entries):
    if not entries:
        raise ValueError('empty submissions')
    judges=set()
    groups={}
    mode=entries[0][0]['mode']
    root=entries[0][0]['manifest']
    for key,ballot in entries:
        if mode not in OPTIONS or key.get('packet') != packet_digest(key):
            raise ValueError('invalid mode or modified listening key')
        judge=key['judge']
        if (judge in judges or mode!=key['mode'] or root!=key['manifest']
            or not isinstance(ballot, dict) or not isinstance(ballot.get("answers"), dict)
            or ballot.get('packet')!=key['packet'] or set(ballot['answers'])!=set(key['items'])):
            raise ValueError('duplicate reviewer, missing rows, or incompatible packet')
        judges.add(judge)
        for k,(uid,order) in key['items'].items():
            ans=ballot['answers'][k]
            if not isinstance(ans, dict) or not isinstance(ans.get("note", ""), str):
                raise ValueError("invalid ballot entry")
            group=groups.setdefault(uid if mode=='ab' else (uid,order[0]),{d:[] for d in DIMS})
            for dim in DIMS:
                vote=ans.get(dim)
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
            summary[dim] = numeric_scores(groups, dim)
    return dict(mode=mode,reviewers=len(judges),manifest=root,dimensions=summary)
