"""Portable paired metrics, per-record diagnostics and a review template."""
from html import escape as h

from .example import dump
from .metrics import cer


def fmt(value, pct=False):
    if value is None:
        return "—"
    return f"{value:.2%}" if pct else f"{value:+.4f}"


def matrix(name, group, scale):
    delta = group["delta"]
    width = 46 * abs(delta or 0) / scale
    left = 50 if (delta or 0) >= 0 else 50 - width
    sign = "positive" if (delta or 0) >= 0 else "negative"
    ci = group["ci"]
    band = "—" if not ci else " ～ ".join(fmt(v) for v in ci)
    return f"""<tr><th scope="row">{h(name)}</th>
    <td>{group['sim_pairs']} / {group['n']}</td>
    <td><div class="plot"><i class="{sign}" style="left:{left:.3f}%;width:{width:.3f}%"></i></div></td>
    <td class="{sign}">{fmt(delta)}</td><td>{band}</td><td>{group['lower'] if delta is not None else '—'}</td></tr>"""


LABELS = {
    "base": "基线", "trial": "候选", "generation": "生成失败",
    "asr_missing": "缺转写", "embedding_missing": "缺声纹向量",
    "format_only": "仅格式差异", "transcript_diff": "转写差异", "sim_down": "相似度下降",
}


def record(row):
    notes = ["".join(LABELS.get(s, s) for s in f.split(":")) for f in row["flags"]]
    texts = []
    for side in ("base", "trial"):
        data = row[side]
        counts = data["counts"]
        text = data.get("raw_asr")
        if counts is None:
            value = data["error"] or "未测"
        else:
            value = f"{text or '（空串）'}　S/D/I = {counts['S']}/{counts['D']}/{counts['I']}　CER {fmt(cer([counts]), True)}"
        texts.append(f"<div>{LABELS[side]}　{h(value)}</div>")
    return f"""<tr><td>{h(row['id'])}</td><td>{h(row['slice'])}</td>
    <td><details><summary>{h(row['spoken'])}</summary>
    <div>参考　{h(row['reference'])}</div>{''.join(texts)}</details></td>
    <td>{fmt(row['delta'])}</td><td>{h(' · '.join(notes)) or '—'}</td></tr>"""


def write(out, result):
    out.mkdir(parents=True, exist_ok=True)
    dump(out / "metrics.json", result)
    dump(out / "review.json", [
        dict(id=r["id"], hints=r["flags"], owner=None, decision=None, evidence=None, retest=None)
        for r in result["records"] if r["flags"]
    ])
    agg = result["all"]
    protocol = result["protocol"]
    label = {
        "fixture": "模拟数据 · 人工构造的转写与向量",
        "local-audio": "本地音频",
        "import": "外部评测数据",
    }[protocol["mode"]]
    slices = result["slices"]
    scale = max([abs(x["delta"] or 0) for x in slices.values()] + [1e-10])
    table = "".join(matrix(k, v, scale) for k, v in slices.items())
    rows = "".join(record(r) for r in result["records"])
    stats = [
        ("配对样本", f"{agg['n']} 组", f"合成成功　{agg['base']['success']} / {agg['trial']['success']}"),
        ("基线 CER", fmt(agg["base"]["cer"], True), "原始转写　" + fmt(agg["base"]["raw_cer"], True)),
        ("候选 CER", fmt(agg["trial"]["cer"], True), "原始转写　" + fmt(agg["trial"]["raw_cer"], True)),
        ("平均 ΔSIM", fmt(agg["delta"]), f"相似度下降　{agg['lower']} / {agg['sim_pairs']} 组"),
    ]
    cards = "".join(f"<article>{label}<b>{value}</b><small>{note}</small></article>" for label, value, note in stats)
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>TTS 配对评测报告 | Voice Eval Lab</title>
    <style>
    *{box-sizing:border-box}body{max-width:1190px;margin:auto;padding:28px 4%;background:#f4f6f9;color:#182e46;font:15px/1.55 system-ui,'Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}
    header,h2,section{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
    header{color:#146957;font-weight:700;font-size:13px;letter-spacing:1px}h1{font-size:clamp(23px,4vw,31px);margin:12px 0 5px}
    h2{font-size:19px;margin:25px 0 10px}small,p,summary~div{font-weight:400;font-size:13px;color:#506179;letter-spacing:0}
    p{margin:0 0 16px;overflow-wrap:anywhere}section,.panel{border:1px solid #d9e1eb;border-radius:8px;background:white}
    section{display:grid;grid-template-columns:repeat(4,1fr);gap:0;background:#172f4b;color:#dce8f5;padding:18px 0}
    article{padding:0 7%;font-size:14px}article+article{border-left:1px solid #48617a}
    b{display:block;font-size:28px;line-height:1.5;color:white;font-weight:600}article small{color:#cbdbed}
    .panel{overflow:auto}table{border-collapse:collapse;width:100%;text-align:left;font-size:14px;min-width:780px}
    td,th{padding:11px 15px}thead{color:#4a617b;background:#ebf0f6}tbody tr+tr{border-top:1px solid #e3e9ef}
    .axis{width:26%;text-align:center}.plot{height:23px;position:relative;background:linear-gradient(to right,#f5f7fa 49.7%,#8f9fb1 49.7% 50.3%,#f5f7fa 50.3%)}
    i{position:absolute;top:5px;height:13px;background:currentColor}
    .positive{color:#007563;font-weight:650}.negative{color:#b04720;font-weight:650}
    summary{cursor:pointer;overflow-wrap:anywhere}summary~div{max-width:400px;margin-top:6px;overflow-wrap:anywhere}
    footer{padding:15px 0}code{overflow-wrap:anywhere}details[open]{min-width:240px}
    @media(max-width:720px){body{padding:18px 4%}section{grid-template-columns:1fr 1fr;row-gap:14px}b{font-size:23px}article:nth-child(3){border:0}article small{font-size:12px}}
    </style>"""
    page += f"""<header>VOICE EVAL LAB <small>{label}</small></header>
    <main><h1>TTS 版本配对评测</h1>
    <p>基线　{h(protocol['base_id'])}　　 候选　{h(protocol['trial_id'])}　　 转写有效　{agg['cer_pairs']} / {agg['n']}　　 声纹有效　{agg['sim_pairs']} / {agg['n']}</p>
    <section>{cards}</section>
    <h2>分组声纹相似度 <small>ΔSIM = 候选 − 基线　·　按有效样本对等权平均</small></h2>
    <div class="panel"><table><thead><tr><th>分组</th><th>有效 / 总数</th><th class="axis">下降　←　0　→　上升</th><th>平均 ΔSIM</th><th>95% 区间</th><th>下降组数</th></tr></thead><tbody>{table}</tbody></table></div>
    <h2>逐条复核 <small>展开文本可查看参考读法、双侧转写及编辑错误数</small></h2>
    <div class="panel"><table><thead><tr><th>ID</th><th>分组</th><th>合成输入</th><th>ΔSIM</th><th>复核原因</th></tr></thead><tbody>{rows}</tbody></table></div>
    <footer><p>字错率按参考字符总数加权。相似度区间采用样本对级百分位 Bootstrap，重采样 2,000 次，仅作探索分析。缺测以 — 表示。</p>
    <p>ASR　{h(protocol['asr_version'])}　·　声纹编码器　{h(protocol['speaker_version'])}　·　归一化　{h(protocol['normalization'])}</p>
    <small>输入清单 SHA-256　<code>{h(result['manifest_sha256'])}</code></small></footer></main></html>"""
    (out / "index.html").write_text(page, encoding="utf8", newline="\n")
