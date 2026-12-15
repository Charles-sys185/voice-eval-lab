# 中文 CER 计分规则审计

[项目首页](../README.md) · [自编输入](../examples/cer-audit/fixed.jsonl) · [预期输出](../examples/cer-audit/expected.json) · [规则实现](../voice_eval/cer_audit.py) · [边界测试](../tests/test_cer_audit.py)

比较归一化规则时，冻结原始参考文本与 ASR 转写，在相同输入上独立执行两套规则。该命令不合成音频、不调用识别模型，也不改变 `voice_eval score` 的默认计分方式。

## 复现

```bash
python -m voice_eval.cer_audit examples/cer-audit/fixed.jsonl --origin authored --out build/cer-audit.json
python -m voice_eval check examples/cer-audit/expected.json build/cer-audit.json
```

输入为 UTF-8 JSONL。每行的 `id` 必须是无首尾空白的唯一非空字符串，`reference` 是预期读法对应的文本，`asr` 是原始转写。缺字段、空参考或 null 转写会终止整批。转写为空字符串表示识别器未输出字符，按全删计分。接入外部数据时使用 `--origin external`。报告包含原始文本，仅在授权范围内保存。

```json
{"id":"denominator","reference":"等候35分钟。","asr":"等候36分钟"}
```

## 规则边界

| 规则 | 适用范围 | 保留的差异 |
|---|---|---|
| conservative-v1 | 与主流程相同。NFKC、大小写折叠、清理空白及指定标点 | 不推断数字、单位和同音字的读法 |
| zh-context-v1 · clock | 有明确时间引导词和限定后文的 24 小时时刻。如“请在09:05提示”转换为“请在九点零五分提示” | 比分、非法时间、带秒时刻不套用该规则。整点按“点整”计 |
| zh-context-v1 · quantity | 无前导零的 0–99 整数或带 1–2 位小数，紧接白名单单位。如“0.75升”转为“零点七五升” | 保留小数尾零，区分克和千克。不将概数、编号、否定词改成近似表达 |

候选规则先按上下文展开，再沿用基线的字符清理操作。参考和转写分别处理，双方都不能读取对方的结果。规则仅覆盖有限的中文书写形式，未穷举方言、量词、多种等价说法及复合单位。统一使用“二”读阿拉伯数字 2，不自动合并“二”和“两”。两套规则都会移除部分标点和空白，涉及数学表达、分组数字或格式敏感任务时应另行指定规约。

## 逐条验收

| 自编样本 | 基线编辑数 / 参考字符 | 候选编辑数 / 参考字符 | 解释 |
|---|---:|---:|---|
| clock | 5/12 | 0/12 | 时刻写法差异消除 |
| negation | 1/9 | 1/9 | 转写缺失否定词，错误保留 |
| wrong-unit | 3/7 | 1/7 | 统一数字和单位写法后，数量级差异仍可见 |
| denominator | 1/6 | 1/7 | 数字展开后，参考和转写各多一个字符，编辑数不变 |
| truncated | 1/8 | 2/9 | “34”读为“三十四”，与“三”相比少两个字 |
| **总计（14 条）** | **41/119** | **18/123** | **8 条编辑次数变化，9 条 CER 变化** |

全批 CER 为各行替换、删除、插入次数之和除以总参考字符数。以上是专门构造的规则测试，覆盖时刻、单位、近似数量、否定和截断等边界，不能据此推断模型质量。

报告中 `rows[].raw` 保存原文，两侧的 `before`、`after` 含计分文本、S/D/I、参考字符数 N、编辑总数及 CER。`trace` 记录候选规则每次改写。`changed_cer_ids` 用整数交叉相乘判断分数变化，`fewer_edits`、`more_edits` 与 `changed_N_ids` 分别定位编辑数减少、增加及分母变化。输入摘要按原始字节计算，包含换行。
