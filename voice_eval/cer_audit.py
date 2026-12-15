"""Compare two CER text policies on a single immutable transcript export."""
import argparse
import json
from pathlib import Path
import re
import unicodedata

from .core import digest
from .example import dump
from .metrics import alignment, cer, normalize


DIGITS = "零一二三四五六七八九"
UNITS = {
    "分钟": "分钟", "秒": "秒", "小时": "小时", "毫升": "毫升", "升": "升",
    "千克": "千克", "克": "克", "千米": "千米", "厘米": "厘米", "米": "米",
    "摄氏度": "摄氏度", "°c": "摄氏度", "kg": "千克", "cm": "厘米",
    "km": "千米", "ml": "毫升",
}
# Match *before* stripping punctuation to avoid treating adjacent fields as a number.
# In particular, do not interpret a suffix of a grouped, signed or compound value.
CLOCK = re.compile(
    r"(?P<context>请在|定在|时间是|上午|下午|晚上|早上)"
    r"(?P<hour>[01]?[0-9]|2[0-3]):(?P<minute>[0-5][0-9])"
    r"(?=提醒|叫醒|提示|开始|结束|出发|集合|出门|响铃|启动|[。!?,;]|$)"
)
QUANTITY = re.compile(
    r"(?P<whole>0|[1-9][0-9]?)(?:\.(?P<fraction>[0-9]{1,2}))?"
    r"(?P<unit>" + "|".join(map(re.escape, sorted(UNITS, key=len, reverse=True))) + r")"
    r"(?![a-z0-9/²³每])"
)
BLOCKING_PREFIX = re.compile(
    r"(?:[a-z0-9.:/+\-−±~〇零一二两三四五六七八九十百千万亿]|[0-9]\s*[,至])\s*$"
)


def _number(value):
    n = int(value)
    if n < 10:
        return DIGITS[n]
    a, b = divmod(n, 10)
    return (DIGITS[a] if a > 1 else "") + "十" + (DIGITS[b] if b else "")


def _clock(m):
    hour, minute = m["hour"], m["minute"]
    if minute == "00":
        end = "整"
    else:
        end = ("零" if minute[0] == "0" else "") + _number(minute) + "分"
    return m["context"] + _number(hour) + "点" + end


def _quantity(m):
    result = _number(m["whole"])
    if m["fraction"]:
        result += "点" + "".join(DIGITS[int(c)] for c in m["fraction"])
    return result + UNITS[m["unit"]]


def candidate(text):
    """Local rewrite with trace. The other side of the alignment is never consulted."""
    value = unicodedata.normalize("NFKC", text).casefold()
    trace = []
    for rule, pattern, convert in (("clock", CLOCK, _clock), ("quantity", QUANTITY, _quantity)):
        def replace(match):
            if rule == "quantity" and BLOCKING_PREFIX.search(match.string, 0, match.start()):
                return match[0]
            result = convert(match)
            trace.append({"rule": rule, "from": match[0], "to": result})
            return result
        value = pattern.sub(replace, value)
    return normalize(value), trace


def _measure(ref, hyp):
    counts = alignment(ref, hyp)
    edits = sum(counts[k] for k in "SDI")
    return dict(reference=ref, asr=hyp, **counts, edits=edits, cer=cer([counts]))


def _totals(rows, side):
    counts = {k: sum(row[side][k] for row in rows) for k in "SDIN"}
    return dict(**counts, edits=sum(counts[k] for k in "SDI"), cer=cer([counts]))


def audit(data, origin="unspecified"):
    """Read UTF-8 JSONL bytes once. Fail the whole batch on invalid observations."""
    rows, seen = [], set()
    for line_no, line in enumerate(data.decode("utf8").split("\n"), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError(f"line {line_no}: expected an object")
        uid, ref, hyp = (item.get(k) for k in ("id", "reference", "asr"))
        if not isinstance(uid, str) or not uid.strip() or uid.strip() != uid or uid in seen:
            raise ValueError(f"line {line_no}: invalid or duplicate ID")
        seen.add(uid)
        if not isinstance(ref, str) or not normalize(ref):
            raise ValueError(f"line {line_no}: missing or empty reference")
        if not isinstance(hyp, str):
            raise ValueError(f"line {line_no}: missing ASR, expected a string")
        before = _measure(normalize(ref), normalize(hyp))
        next_ref, rt = candidate(ref)
        next_hyp, ht = candidate(hyp)
        after = _measure(next_ref, next_hyp)
        # Compare rational CER exactly, including changes to the denominator only.
        changed = before["edits"] * after["N"] != after["edits"] * before["N"]
        rows.append(dict(
            id=uid, raw=dict(reference=ref, asr=hyp), before=before, after=after,
            trace=dict(reference=rt, asr=ht), changed_cer=changed,
            delta_edits=after["edits"] - before["edits"], delta_N=after["N"] - before["N"],
        ))
    if not rows:
        raise ValueError("empty batch")
    return dict(
        source=origin, source_sha256=digest(data), count=len(rows),
        policies=dict(before="conservative-v1", after="zh-context-v1"),
        before=_totals(rows, "before"), after=_totals(rows, "after"),
        changed_cer_ids=[r["id"] for r in rows if r["changed_cer"]],
        fewer_edits=[r["id"] for r in rows if r["delta_edits"] < 0],
        more_edits=[r["id"] for r in rows if r["delta_edits"] > 0],
        changed_N_ids=[r["id"] for r in rows if r["delta_N"] != 0],
        rows=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="UTF-8 JSONL with id, reference and asr")
    parser.add_argument("--out", type=Path, required=True, help="output JSON file")
    parser.add_argument("--origin", choices=("authored", "external", "unspecified"), default="unspecified")
    args = parser.parse_args()
    if args.out.exists() and args.source.samefile(args.out):
        parser.error("input and output must be separate files")
    result = audit(args.source.read_bytes(), args.origin)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    dump(args.out, result)
    for side in ("before", "after"):
        stat = result[side]
        print(f"{result['policies'][side]}: {stat['edits']}/{stat['N']} = {stat['cer']:.3%}")
    print(f"Changed CER: {len(result['changed_cer_ids'])}/{result['count']}")


if __name__ == "__main__":
    main()
