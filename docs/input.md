# 评测数据契约 · Schema 1

[项目首页](../README.md) · [最小导入示例](../examples/import) · [成对清单](../examples/pairs.json) · [English](protocol.md)

## 1. 选择输入格式

两次推理的行顺序可能不同。以稳定的样本 ID 为连接键，保留评测集中的所有样本，包括超时或生成失败的样本。输入一律为 UTF-8，无 BOM。

| 文件 | 写入方 | 粒度 |
|---|---|---|
| [protocol.json](../examples/import/protocol.json) | 评测负责人 | 每批一份 JSON 对象 |
| [items.jsonl](../examples/import/items.jsonl) | 评测集维护者 | 每个 ID 一行，定义文本、分组和参考 |
| [base.jsonl](../examples/import/base.jsonl) | 基线推理任务 | 每个 ID 一行，含实际输入及观测 |
| [trial.jsonl](../examples/import/trial.jsonl) | 候选推理任务 | 字段同基线，允许乱序 |

`python -m voice_eval.assemble <目录>` 核对三个 ID 集合、配对字段和向量有效性，按 items 顺序输出同目录的 `pairs.json`。目录内已有同名输出时会停止。若上游可以直接生成此结构，可跳过合并步骤。音频完整性由 `score` 或 `listen` 检查。

## 2. 定义配对条件

| 层级 | 字段 | 约束 |
|---|---|---|
| 批次 | `schema`、`mode` | 版本为整数 1。自有数据使用 `import`，模拟指标用 `fixture`，本地音频演示用 `local-audio` |
| 批次 | `base_id`、`trial_id` | 两个不同且可追溯的系统版本 |
| 批次 | `asr_version`、`speaker_version`、`normalization` | 转写模型版本、声纹编码器版本和规则名 `conservative-v1`。未执行的模型填 `not-measured` |
| 样本 | `id`、`scene`、`slice` | ID 由 1–60 位英文字母、数字、下划线或连字符组成。scene 标记语境，slice 是报告唯一分组键 |
| 样本 | `original`、`spoken`、`reference` | 原始业务文本、实际合成输入、预期读法对应的计分文本。均为非空字符串 |
| 样本与两侧 | `spoken`、`condition_id`、`eval_ref_id` | 须逐字一致。condition_id 标识生成时使用的说话人或提示音频，eval_ref_id 标识评估音频 |
| 样本 | `speaker_ref` | 评估参考向量。使用任一侧 embedding 时必须提供，未测可填 null。同批次同一 eval_ref_id 的非空参考向量必须完全一致 |
| 每侧 | `status`、`reason` | 生成成功填 `ok`。失败填 `failed` 并附非空文本原因，保留实际请求参数 |
| 每侧 | `asr`、`embedding` | 原始转写和声纹向量。未测填 null。空字符串是观测到的空转写 |
| 每侧 | `wav`、`sha256` | 听评必需。清单目录内的相对路径，单声道 PCM16 WAV，附文件 SHA-256 小写十六进制摘要 |

全部声纹向量必须具有相同维度，且范数为有限正数。声明 `not-measured` 的模型不得附带观测值。两侧的条件字段应采自各自的推理日志。工具比较的是声明值，无法识别同名 ID 背后发生的音频替换。建议为参考文件使用内容摘要，并在批次元数据中存档采样参数、种子和解码器版本。报告会保留额外的批次元数据，禁止写入密钥或用户身份。

### 读法与转写

例如原文为“早上 8 点见”，模型实际接收“早上 8 点见”，期望读法对应“早上八点见”。将第三者写入 `reference`，两侧的 `asr` 均保存真实输出。当前规则执行 Unicode NFKC、大小写折叠、移除空白和[指定标点](../voice_eval/metrics.py)。它不会将 8 自动改为八，也不会自动合并同音字。若转写输出“8”，应先核对读法及转写约定，再决定是否修订整批计分规则。

若实验因素正是合成输入文本的改变，应分别建立实验组，并为端到端比较另行定义配对条件。当前实现拒绝直接合并实际输入不同的记录。

## 3. 校验一批导入结果

[两条样例](../examples/import)中，候选文件将 t05 排在 t04 之前，且 t05 合成超时。可使用以下断言检查对齐、分母和错误保留。

```python
from pathlib import Path
from voice_eval.core import evaluate

result = evaluate(Path("build/run01/pairs.json"))
assert [r["id"] for r in result["records"]] == ["t04", "t05"]
assert result["all"]["n"] == 2
assert result["all"]["trial"]["success"] == 1
assert result["all"]["cer_pairs"] == result["all"]["sim_pairs"] == 1
assert result["all"]["ci"] is None
assert "trial:generation" in result["records"][1]["flags"]
```

`records[].base.counts` 和 `records[].trial.counts` 分别保存 S、D、I、N。N 是该样本归一化后的参考字符数。样本 t04 的候选记录有 1 次删除，N 为 5，因此候选 CER 为 20%。t05 仍计入生成成功率分母。

## 4. 常见异常

| 报错或标记 | 处理方式 |
|---|---|
| `missing` 或 `unexpected` | 核对分片是否遗漏及 ID 命名空间。仅对已知生成失败的请求补失败记录 |
| `unpaired input/reference` | 比较两份真实请求的文本和参考条件，按原协议重跑偏离的一侧 |
| `invalid embedding` 或 `zero norm` | 核对编码器及维度，排除非有限值、零范数和参考缺失。确实未测时设为 null |
| `audio hash mismatch` | 确认文件与推理批次的对应关系，检查是否被转码或替换 |
| `format_only` 或 `transcript_diff` | 前者归一化后完全一致，后者仍有差异。按[复核规范](review.md)核查实际读音 |
