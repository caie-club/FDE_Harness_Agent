# 搜索主题三：金融 NLP / 文档理解深度学习新模型（2024-2026）

> 搜索目的：了解在 DocLLM（JPMorgan）、TableLlama、TAPAS 之后，
> 金融自然语言处理与文档理解（VDU）出现了哪些更新、更前沿、经过实践检验的模型。
> 检索关键词涵盖 "金融文档理解 大模型 2025 财报问答 布局理解 DocLLM 之后 finGPT"、
> "financial document understanding 2025 financial LLM benchmark"、
> "multimodal document understanding 2025 DocOwl mPLUG OCR-free financial"。

---

## 一、关键趋势：金融领域"专用 LLM 已成基础设施"，文档理解走向"OCR-free 多模态大模型"

- 行业共识（2026）："领域专用 LLM 不再是可选项，而是基础设施。"（Gilberto Titericz，前 Bloomberg AI）
- 两条主线：
  1. **金融领域 LLM（FinLLM）**：在通用 LLM 上做领域继续预训练 / 指令微调（BloombergGPT、FinGPT、CFGPT、DISC-FinLLM、KodeX 等）。
  2. **视觉文档理解（VDU）/ 多模态文档大模型**：同时理解文本语义 + 空间布局 + 图像（DocLLM 之后：mPLUG-DocOwl 系列等）。

---

## 二、金融领域 LLM 新进展

### 1. BloombergGPT（Bloomberg，2023 起，持续演进）
- **规模**：500 亿参数，约 7000 亿 token（其中 3630 亿来自 Bloomberg 40 年自有的 FinPile 金融数据）。
- **验证/落地**：模型本身未开源，但能力已集成进 Bloomberg Terminal（AI Assist、文档搜索、财报电话会议摘要），
  服务 **30 万+ 终端订阅用户**；**BQuant + AI（2024）** 支持用自然语言描述回测并自动生成 Python 代码。
- **意义**："通用 LLM 无法处理金融词汇"成为行业共识的起点。

### 2. FinGPT（开源社区）
- **定位**：开源金融 LLM 生态，强调"数据中心（data-centric）"，7B-20B 参数，基于 Llama2/3、GPT-NeoX、InternLM 等骨干。
- **技术**：低秩适配（LoRA）参数高效微调 + 自动实时数据清洗管线。
- **实践验证**：
  - 实时舆情交易：微调后在 Sharpe 比率与胜率上显著优于基线 SMA/RSI 策略（Zhou 等，2025）。
  - RAG 检索代理：面向个人/机构的检索增强系统，响应延迟 **<2.5 秒**。
  - **zkFinGPT（2026-01）**：引入零知识证明（ZKP）保障推理可信与 IP 保护，面向高价值金融部署。
- **基准**：Golden Touchstone 中英双语金融 NLP 评测（8 项核心任务）。

### 3. 中文金融 LLM
- **CFGPT / CFBenchmark（"书生·济世"）**：同济大学 + 上海 AI Lab；CFGPT 构建 **1410 亿 token、5.84 亿文档**语料，
  在 6 项金融任务指令微调，中文场景可媲美更大规模的英文模型。
- **DISC-FinLLM（复旦）**：四大模块（金融咨询、金融文本分析、金融计算、知识检索问答），
  内置 Black-Scholes、EDF 等金融模型计算工具，数据集含 8.7 万篇东方财富文章。
- **KodeX（Llama 3.1 8B/70B 定制）**：在金融问答上超过 GPT-4（KodeX-8B 比同参数量指令模型高至 9.24%，比 GPT-4 高 7.07%）。
- **FinRobot / InvestLM / AlphaSense / Tegus / Daloopa** 等：研究 AI、投研、另类数据平台生态。

---

## 三、视觉文档理解（VDU）新进展 —— DocLLM 之后

### 1. DocLLM（JPMorgan，PDF 已提及，此处补充验证）
- 同时理解文本语义与空间布局的轻量级 Transformer；采用"解耦空间注意力"。
- 验证：在 **16 个已知数据集中的 14 个**上优于同类模型，在 **5 个未见数据集中的 4 个**上展现良好泛化；
  相较其他模型性能提升 **15%-61%**。
- 定位：JPMorgan 用于自动化财务报表分析，自动读取海量企业文档并输入下游模型。

### 2. mPLUG-DocOwl 系列（Alibaba X-PLUG，DocLLM 之后最活跃的开源路线）
- **核心理念**：**OCR-free** 文档理解——直接处理文档图像的视觉特征，不依赖传统 OCR。
- **mPLUG-DocOwl 1.5（2024-03）**：提出"统一结构学习（Unified Structure Learning）"，8B 多模态 LLM，
  成绩：**DocVQA 82.2、InfoVQA 50.7、ChartQA 70.2、TextVQA 68.6**（含表格、图表、文档）。
- **mPLUG-DocOwl 2（2024-09）**：SOTA 8B，多页文档理解；引入"高分辨率文档压缩器（High-resolution Doc Compressor）"，
  每张文档图像仅需 **324 个视觉 token**，兼顾分辨率与效率。
- **生态**：PaperOwl（ACM MM 2024）、UReader、TinyChart（图表理解）等。
- **金融适配**：财报、发票、合同、图表（K 线/财务图）的端到端解析，天然契合 DocLLM 描述的应用场景。

### 3. 相关新模型/工具
| 模型 | 年份 | 特点 |
| --- | --- | --- |
| **LayoutLM / LayoutLMv3** | 早期 | 文本+布局+图像三模态预训练，仍是文档理解经典基线 |
| **Donut** | 早期 | OCR-free，端到端文档理解 |
| **HunyuanOCR** | 2025 | 腾讯混元 OCR 技术报告 |
| **PaddleOCR-VL-1.5** | 2026 | 0.9B 多任务 VLM，面向"野外"文档解析 |
| **FinSheet-Bench（2026）** | 2026 | 金融表格/试算表评测基准 |

---

## 四、金融文档/财务处理的现实边界（重要提醒）

2026 Q1 金融 LLM 性能对比（Finance PhD Having Chien）与 FinSheet-Bench（2026）揭示：
- **简单数值查找**：约 **94%** 准确率；
- **复杂聚合计算**：仅 **20%-40%** 准确率；最佳整体模型约 82.4%。
- 根因：**LLM 本质上不理解 Excel 复杂表格结构**（隐藏公式、跨表引用、空间排列不可见），
  容易产出"看似合理但实际错误"的结果。
- 行业正在形成的标准架构：**AI 负责抽取/理解，Python/SQL 负责确定性计算**。

---

## 五、本主题关键结论
- 金融 NLP 已从"通用 LLM + RAG"走向 **"领域继续预训练 + 指令微调 + RAG +（可选）可信计算（ZKP）"** 的成熟范式。
- 文档理解的最新前沿是 **OCR-free 多模态文档大模型**（mPLUG-DocOwl 2 等），
  相较 DocLLM 的"文本+布局"更进一步做到"多页、跨模态、低 token 压缩"。
- 落地铁律：**LLM 做语义抽取与理解，确定性计算交给传统程序**；对复杂表格/聚合仍需人工复核与结构化管线。
- 中文金融场景有 CFGPT、DISC-FinLLM、KodeX 等本土化方案可选。
