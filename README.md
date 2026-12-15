# Voice Eval Lab

**语音合成版本评测工具**　·　Python 3.11 / 3.12　·　仅依赖标准库　·　[MIT](LICENSE)

用于比较同一批文本在两个 TTS 版本上的发音准确性、声纹相似度和主观听感。支持按样本 ID 合并推理结果，按场景或长度分组统计，并生成离线 A/B 盲评包。适用于模型微调、推理参数调整和文本前处理变更后的回归分析。

[数据接入](docs/input.md) · [中文 CER 规则审计](docs/cer-audit.md) · [听评与回归规范](docs/review.md) · [English protocol](docs/protocol.md) · [输入样例](examples/pairs.json) · [逐条指标](examples/metrics.json) · [复核清单](examples/review.json)

## 评测设计

每组样本共享实际合成文本、音色条件和声纹评估参考。工具分开计算两类客观指标，并保留各自的有效样本数。主观听评使用同一批次的音频，评审看不到系统名称和客观分数。

```mermaid
flowchart LR
  A["评测集与系统配置"] --> C["按 ID 配对<br/>核对文本与参考条件"]
  B["基线与候选推理记录"] --> C
  C --> D["ASR 转写<br/>声纹向量"]
  C --> E["本地 WAV<br/>哈希与格式校验"]
  D --> F["字错率与相似度<br/>分组差值与覆盖率"]
  E --> G["随机化盲评<br/>五维评分或成对偏好"]
  F --> H["人工核对异常样本<br/>记录证据与回归条件"]
  G --> H
```

合成、ASR 和声纹编码由上游执行。仅有转写和向量即可运行客观评测，仅有 WAV 也可组织主观听评。两条路径可独立使用。

## 复现实例

```bash
git clone https://github.com/Charles-sys185/voice-eval-lab.git
cd voice-eval-lab
python -m voice_eval score examples/pairs.json --out build/replay
python -m voice_eval check examples/metrics.json build/replay/metrics.json
```

打开 `build/replay/index.html` 查看报告。仓库中的 8 组转写和二维向量为人工构造的测试数据，用于验证统计实现。以此为例，**整体平均相似度变化接近零，但两个分组的变化方向相反**。

| 文本分组 | 有效配对 | 平均 ΔSIM | SIM 下降 | 基线 CER | 候选 CER |
|:---|---:|---:|---:|---:|---:|
| 短回复 | 4 | +0.0425 | 1/4 | 5.00% | 5.00% |
| 长播报 | 4 | −0.0400 | 3/4 | 0.00% | 3.16% |
| 全部 | 8 | +0.00125 | 4/8 | 0.87% | 3.48% |

样本 `t04` 的 ΔSIM 为 +0.0800，候选转写却漏掉了“先**不**要关灯”中的否定词。该样本应优先回听。仅凭转写差异无法区分合成漏读和 ASR 漏识别。

<details>
<summary>查看报告截图及 t04 的逐条编辑错误</summary>

![配对报告展示短回复与长播报的声纹差值和 t04 的单字删除](docs/report.png)

</details>

## 接入已有评测流水线

已有成对数据时，直接使用 `score`。若两个系统分别导出 JSONL，按[字段规范](docs/input.md)准备 `protocol.json`、`items.jsonl`、`base.jsonl` 和 `trial.jsonl`。以下命令使用[最小导入样例](examples/import)演示乱序合并与单侧合成失败。

```bash
python -c "from shutil import copytree; copytree('examples/import', 'build/run01')"
python -m voice_eval.assemble build/run01
python -m voice_eval score build/run01/pairs.json --out build/run01/report
```

| 输出文件 | 内容与下游用途 |
|---|---|
| `pairs.json` | 按评测集顺序配对后的输入。重复、缺失或额外 ID 会中止合并 |
| `report/metrics.json` | 协议、输入 SHA-256、全量和分组统计、逐条原始及归一化转写、编辑错误、声纹相似度 |
| `report/index.html` | 可离线查看的版本对比报告，支持展开单条文本核对两侧转写 |
| `report/review.json` | 包含异常原因的复核模板，可填写责任人、判定、证据及重测记录 |

每次评测使用独立目录。重复运行 `score` 会覆盖报告目录中的三个文件，人工复核记录应另存。

### 指标定义

- **字错率 CER**。对双侧均有转写的样本，分别计算总替换、删除、插入数之和除以总参考字符数。主指标使用统一归一化规则，同时保存原始 CER。空转写按全部删除计，缺失转写不计入有效配对。
- **声纹相似度 SIM**。计算各侧声纹向量与同一参考向量的余弦相似度，按样本计算候选减基线。对有效差值等权求均值，按样本对有放回抽样 2,000 次，报告探索性 95% 百分位区间。少于两对时不生成区间。
- **覆盖率**。合成成功数、有效转写对数和有效声纹对数分别统计。若候选版本在困难样本上集中失败，仅比较有效对可能高估其表现。
- **解释边界**。声纹相似度无法衡量自然度。重复文本、同一说话人的多次采样等相关观测应另做聚类重采样。微型样例的区间仅用于验证实现。

### 固定转写的 CER 规则审计

评估新的文本规则时，保留同一份原始转写，分别检查编辑次数和参考字符数。“等候35分钟”和“等候36分钟”展开成汉字后仍只相差一个字，参考字符数却从 6 变为 7。下列独立命令生成逐条差异和改写记录，默认版本评测仍使用原规则。

```bash
python -m voice_eval.cer_audit examples/cer-audit/fixed.jsonl --origin authored --out build/cer-audit.json
python -m voice_eval check examples/cer-audit/expected.json build/cer-audit.json
```

[14 条自编边界样本](examples/cer-audit/fixed.jsonl) · [逐条差异报告](examples/cer-audit/expected.json) · [规则适用范围与接入说明](docs/cer-audit.md)

## 离线听评

已有音频时将相对路径和 SHA-256 写入输入清单。Windows 用户可选用本地中文 SAPI 语音，以两档语速生成 8 对测试 WAV，验证分发和回收流程。此脚本不提取 ASR 和声纹。

```powershell
./scripts/render-windows.ps1
python -m voice_eval listen build/sapi/pairs.json --mode ab --judge r01 --out build/r01
python -m voice_eval listen build/sapi/pairs.json --mode ab --judge r02 --out build/r02
```

每名评审使用独立匿名编号，仅分发对应的 `listen.html`。文件内嵌音频，`key.private.json` 由组织者保管。将各自导出的 `votes.json` 放回相应目录后汇总。

```bash
python -m voice_eval tally build/r01 build/r02 --out build/preference.json
```

![五维 A/B 听评界面，示例音频由本地系统生成](docs/listen.png)

`ab` 模式按样本对计算基线、候选及持平票的占比，再对有效样本对等权平均。`numeric` 模式对单条音频独立打 1–5 分，先求同一条音频的评审均值，再按系统对有效样本求平均。比较两个系统时，使用各维度的 `paired` 字段，仅计算双侧都有评分的样本。两种模式分开汇总，无法判断的票不进入分母。详见[评分锚点与争议处理](docs/review.md)。

## 开发与验证

```bash
python -m unittest discover -s tests -v
python -m voice_eval demo --out build/demo
python -m voice_eval check examples/metrics.json build/demo/metrics.json
```

[配对校验](voice_eval/core.py) · [指标实现](voice_eval/metrics.py) · [随机化与听评聚合](voice_eval/listening.py) · [回归测试](tests/test_core.py) · [贡献指南](CONTRIBUTING.md)

本项目由作者使用 AI 编程工具辅助开发。仓库只包含自编测试数据。处理与分发音频前需确认数据和声音使用授权，外部模型及语料遵循各自许可。
