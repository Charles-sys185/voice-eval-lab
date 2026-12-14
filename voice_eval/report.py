"""Write a portable HTML report and an independent queue for human investigation."""
from html import escape as h
from .example import dump


def fmt(x,pct=False):
    if x is None:
        return '—'
    return f'{x:.2%}' if pct else f'{x:+.4f}'


def write(out,result):
    out.mkdir(parents=True,exist_ok=True)
    dump(out/'metrics.json',result)
    dump(out/'review.json',[dict(id=r['id'],hints=r['flags'],owner=None,decision=None,
          evidence=None,retest=None) for r in result['records'] if r['flags']])
    agg=result['all']
    mode=result['protocol']['mode']
    label={'fixture':'合成指标样例 · 仅验证统计逻辑','local-audio':'本地音频 · 缺测项不计分','import':'外部输入 · 需核验来源'}[mode]
    cards=''
    for name,x in result['slices'].items():
        ci=x['ci']
        band=' / '.join(fmt(t) for t in ci) if ci else '—'
        cards+=f"""<article>{h(name)}　·　{int(x['sim_pairs'])} 对有效声纹
        <h2>{fmt(x['delta'])}</h2>Δ SIM　·　下降 {x['lower']} 对<p>探索性 95% 区间　{band}</p></article>"""
    rows=''
    for r in result['records']:
        rows+=f"""<tr><td>{h(r['id'])}</td><td>{h(r['spoken'])}</td><td>{fmt(r['delta'])}</td>
        <td>{h(', '.join(r['flags'])) or '—'}</td></tr>"""
    page="""<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Voice Eval Lab</title>
    <style>body{max-width:1060px;margin:4% auto;padding:0 4%;font:16px/1.65 system-ui;background:#f5f7f6;color:#102e40}b{color:#126654;letter-spacing:1px}h1{font-size:clamp(24px,4vw,40px);margin:9px 0}section{display:grid;gap:15px;grid-template-columns:repeat(auto-fit,minmax(245px,1fr))}article{border-top:4px solid #088572;background:white;padding:22px}h2{font:600 36px monospace;margin:10px 0}p,td:last-child{color:#46616a}table{border-collapse:collapse;background:white;width:100%;font-size:14px}td,th{padding:12px;text-align:left;border-bottom:1px solid #d6e0dc}div{overflow:auto}code{overflow-wrap:anywhere}</style>"""
    page+=f"""<b>VOICE EVAL LAB　 /　 {label}</b><h1>按文本分组检查版本变化</h1>
    <p>同文配对 {agg['n']} 组　·　声纹有效 {agg['sim_pairs']} 组　·　转写有效 {agg['cer_pairs']} 组　·　差值为候选减基线</p>
    <section>{cards}</section><h3>整批字错率</h3><p>基线 {fmt(agg['base']['cer'],True)}　候选 {fmt(agg['trial']['cer'],True)}　按参考总字符数加权。转写差异需回听确认。</p>
    <div><table><tr><th>编号</th><th>实际输入</th><th>Δ SIM</th><th>复核线索</th></tr>{rows}</table></div>
    <p>区间按文本配对重采样 2,000 次。样例向量为手工构造，请勿据此排名模型。未观测记为 —。</p><code>SHA256 {result['manifest_sha256']}</code></html>"""
    (out/'index.html').write_text(page,encoding='utf8')
