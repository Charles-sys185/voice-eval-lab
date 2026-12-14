"""Offline metrics. Bounds: no guessing pronunciations or inferring human judgments."""
import math
import random
import statistics
import unicodedata
from collections import Counter
from statistics import fmean


def normalize(s):
    # Conservative for numbers, signs, decimals and homophones.
    s = unicodedata.normalize("NFKC", s).casefold()
    return "".join(c for c in s if not c.isspace() and c not in "。!?,、;“”‘’")


def alignment(ref, hyp):
    """Return Levenshtein S,D,I,N in O(len(ref)*len(hyp)) time and O(len(hyp)) space."""
    if not ref:
        raise ValueError("reference must have at least one scored character")
    row=[(0,0,i) for i in range(len(hyp)+1)]
    for i,a in enumerate(ref,1):
        new=[(0,i,0)]
        for j,b in enumerate(hyp,1):
            if a==b:
                cell=row[j-1]
            else:
                s,d,t=row[j-1]
                u,v,w=row[j]
                x,y,z=new[j-1]
                cell=min((s+1,d,t),(u,v+1,w),(x,y,z+1),key=sum)
            new.append(cell)
        row=new
    return dict(zip("SDIN",(*row[-1],len(ref))))


def cer(counts):
    total=Counter()
    for c in counts:
        total.update(c)
    return sum(total[k] for k in 'SDI')/total['N'] if total['N'] else None


def cosine(a,b):
    if not a or len(a)!=len(b) or any(type(x) not in (float,int) or not math.isfinite(x) for x in a+b):
        raise ValueError("invalid embedding")
    na,nb=math.hypot(*a),math.hypot(*b)
    if not na or not nb:
        raise ValueError("zero norm")
    return math.fsum((x/na)*(y/nb) for x,y in zip(a,b))


def paired_ci(ds, seed=17, reps=2000):
    """Exploratory percentile bootstrap with one independent delta per text."""
    if len(ds)<2:
        return None
    rng=random.Random(seed)
    samples=sorted(fmean(rng.choices(ds,k=len(ds))) for _ in range(reps))
    return [samples[int(.025*reps)],samples[int(.975*reps)-1]]


def mean(xs):
    return statistics.fmean(xs) if xs else None
