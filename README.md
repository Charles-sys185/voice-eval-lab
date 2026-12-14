# Voice Eval Lab

**一套能逐条复查的 TTS 版本验收工具。** 固定文本和音色条件，分别看短回复与长播报，再把机器提示交给人听。用 Python 标准库即可查看案例，也可以接入自己的转写和声纹向量。

![配对评测报告，演示数据](docs/report.png)

[English & schema](docs/protocol.md) · [试听指南](docs/review.md) · [样本](examples/pairs.json) · [逐条结果](examples/metrics.json) · [待复核记录](examples/review.json)

## 60 秒跑通

~~~bash
git clone https://github.com/Charles-sys185/voice-eval-lab.git
cd voice-eval-lab
python -m voice_eval demo --out build/demo
python -m voice_eval score examples/pairs.json --out build/replay
python -m voice_eval check examples/metrics.json build/replay/metrics.json
python -m unittest discover -s tests -v
~~~

Python 3.11 / 3.12。打开 build/demo/index.html。8 对自编样例的 ASR 文本和二维声纹是**人工构造的统计测试数据**，不对应任何实际语音模型。整批平均 ΔSIM 约 +0.0013，拆开后短回复 +0.0425、长播报 −0.0400。改变一条 trial.spoken 后再跑，程序会拒绝将两段不同的输入当作版本差异。

~~~mermaid
flowchart LR
    A[Paired manifest] --> B[Validate text and references]
    B --> C[ASR and speaker vectors]
    B --> D[Anonymous WAV packets]
    C --> E[Corpus CER and paired SIM]
    D --> F[Per-item scores or A/B]
    E --> G[Review queue]
    F --> H[Preference and coverage]
    G --> I[Listen and retest]
    H --> I
~~~

## 用真实音频盲听

Windows 如有中文 SAPI 桌面语音，可从根目录用 PowerShell 运行以下命令。脚本把 8 句以两档语速合成 16 段 WAV，记录哈希和时长。**此时没有 ASR 与声纹提取器，指标会留空**。其他平台请按 [协议](docs/protocol.md) 导入自己的 WAV。

~~~powershell
./scripts/render-windows.ps1
python -m voice_eval listen build/sapi/pairs.json --mode ab --judge r01 --out build/r01
python -m voice_eval listen build/sapi/pairs.json --mode numeric --judge r02 --out build/r02
~~~

只向评审分发各自目录的 listen.html，文件内嵌音频，避免泄露原始路径。系统顺序按匿名评审编号和种子打乱。每位评审完整提交后，把导出的 votes.json 放回对应目录，**两种协议分开统计**。

~~~bash
python -m voice_eval tally build/r01 --out build/preference.json
python -m voice_eval tally build/r02 --out build/ratings.json
~~~

![单独导出的盲听包](docs/listen.png)

## 如何用在新批次

| 需要确认 | 工具行为 | 人工判断 |
|---|---|---|
| 是同一句话吗 | 检查 ID、实际输入、条件参考和评估参考 | 确认绑定音色、语种和读法 |
| 是读错还是转写差异 | 保留原始及归一后的 S/D/I，聚合字错率 | 回听，核对数字、否定词和同音词 |
| 是长句退化吗 | 同文比较余弦相似度，按文本配对重采样 | 控制时长、参考、采样配置，再听首中尾 |
| 人更偏好哪个版本 | 每对每维先还原真实系统，再对有效题等权 | 单独检查平票、缺评和低分原因 |
| 修复是否有效 | 保留输入摘要与独立 JSON 报告 | 复用冻结样例做回归，另设未见集 |

本仓为 AI 编程辅助开发的独立方法实现。无需公司接口、在线模型或身份凭据。没有自动下载 ASR 或声纹模型，不以 TTS 字错率替代听感，不实现用户数据收集。仅限已获授权的音频。代码采用 [MIT](LICENSE)，外部语音和模型遵循各自许可。
