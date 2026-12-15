"""Offline evaluation and listening packets."""
import argparse
import json
from pathlib import Path
from .core import evaluate
from .example import example, dump
from .listening import packet,aggregate
from .report import write
from .review import reconcile


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    for name in ["demo","score","listen","tally","check","review"]:
        c=sub.add_parser(name)
        if name in ("score","listen","review"):
            c.add_argument("manifest",type=Path)
        if name == "review":
            c.add_argument("decisions", type=Path, help="annotated copy of review.json")
            c.add_argument("--rerun", type=Path, help="new pairs.json for regression verification")
        if name=="check":
            c.add_argument("files",type=Path,nargs=2)
        else:
            c.add_argument("--out",type=Path,required=True)
        if name=="listen":
            c.add_argument("--judge",required=True)
            c.add_argument("--mode",choices=["numeric","ab"],required=True)
            c.add_argument("--seed",type=int,default=17)
        if name=="tally":
            c.add_argument("folders",nargs='+',type=Path)
    a=p.parse_args()
    if a.cmd == "review":
        try:
            summary = reconcile(a.manifest, a.decisions, a.out, a.rerun)
        except (ValueError, OSError) as exc:
            p.error(str(exc))
        print(a.out / "summary.json", summary["counts"])
        return
    if a.cmd=='check':
        if a.files[0].read_bytes()!=a.files[1].read_bytes():
            raise SystemExit('reports differ')
        print('identical metrics')
        return
    if a.cmd=='demo':
        a.out.mkdir(parents=True,exist_ok=True)
        a.manifest=a.out/'pairs.json'
        dump(a.manifest,example())
    if a.cmd in ('demo','score'):
        result=evaluate(a.manifest)
        write(a.out,result)
        print(a.out/'index.html',result['all'])
    if a.cmd=='listen':
        packet(a.manifest,a.out,a.judge,a.mode,a.seed)
        print('Share listen.html only. Keep the key private.')
    if a.cmd=='tally':
        entries=[[json.loads((folder/name).read_text('utf8')) for name in ['key.private.json','votes.json']] for folder in a.folders]
        dump(a.out,aggregate(entries))
        print(a.out)


if __name__=='__main__':
    main()
