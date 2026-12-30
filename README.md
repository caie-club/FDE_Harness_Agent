# FDE 之 Harness Agent 开发

> 面向有技术基础学生的免费 FDE Agent 开发课程。全部内容以可运行的 Jupyter Notebook 呈现，文字解释与代码对照，可直接自学。

## 课程简介

**FDE（Forward Deployed Engineer，前置部署工程师）** 是既能写代码、又能深入业务现场把 AI 能力落成可用系统的角色。本课程聚焦 FDE 的 Agent 开发方向，以 LangChain 官方的 **Deep Agents（Agent Harness）** 为主线，带你从零理解并动手扩展一个能处理长任务的 Agent。

课程围绕一条技术栈展开：

| 层 | 作用 | 本课涉及 |
|---|---|---|
| LangGraph | 运行时：图编排、持久化、流式、中断 | 第 2 课 |
| LangChain | 框架：模型、工具、Agent 循环、中间件 | 第 1、2 课 |
| Deep Agents | Harness：预装规划、文件系统、子 Agent、上下文管理 | 第 1、3–9 课 |
| LangSmith | 可观测性：追踪、调试、评估 | 第 8 课 |

共 7 节学习任务、9 份 Notebook。

### 学完你将能够

- 理解  Harness Agent 开发技术栈的分工，读懂 `create_deep_agent()` 的默认装配；
- 用五种基本图（串行、并行、路由、编排者-工作者、评估者-优化者）理解并手写 Agent 循环；
- 使用虚拟文件系统、上下文压缩与清理、工具重试管理长任务上下文；
- 定义子 Agent 做上下文隔离，用 Checkpointer / Store 实现短期与长期记忆；
- 用 Skills 封装 SOP、用 `FilesystemPermission` 控制文件权限、用 `MCPAdapter` 接入 MCP 工具；
- 用 LangSmith 追踪 Agent 调用链，用 `interrupt_on` 实现人工审批（HITL）。

## 适合人群

- **有技术基础的学生与开发者：** 具备 Python 基础、用过至少一种大模型 API，希望系统入门 Agent 开发。
- **FDE / AI 交付方向求职者：** 想从事前置部署工程师（Forward Deployed Engineer）岗位，需要掌握把 Agent 落到真实业务场景的开发能力。
- **希望提升 Agent 工程能力的职场人士：** 用过简单的 Agent 框架，想进一步掌握上下文管理、子 Agent、权限与人工审批等工程实践。

## 学习目录

### 第一节 AI和Agent基础知识

- [0-1_AI基础知识](./0_AI和Agent基础知识/AI基础知识.md)
- [0-2_Agent基础知识](./0_AI和Agent基础知识/Agent基础理论篇.md) — Agent 定义与三阶段演进、系统构成与两种编排、LLM 原理、提示词三种形态、知识库与 RAG、Skill 与 MCP、ReAct 与 Workflow、产品谱系
- [0-3_Agent基础-WorkBuddy的使用.md](./0_AI和Agent基础知识/Agent基础-WorkBuddy的使用.md) — 安装与工作空间配置、权限与沙箱、运行模式（Worker / Ask）、模型与自定义接入、分组与项目、技能 / 连接器 / MCP、记忆、定时任务与看板、十个案例

两条简介的取舍依据：

表格

| 条目 | 覆盖章节 | 简介取舍 |
| --- | --- | --- |
| 0-2 理论篇 | 一至七章：Agent 是什么 → 系统构成 → LLM 原理 → 提示词 → 上下文与知识库 / Skill → 工具与编排 → 产品谱系 | 按「认知 → 机制 → 能力 → 选型」顺序串关键词，与第 1 课「建立全局观」的定位一致 |
| 0-3 WorkBuddy 篇 | 一至八章：安装配置 → 权限沙箱 → 运行模式 → 模型 → 任务组织 → 技能扩展 → 长期运行 → 案例训练营 | 偏「操作路径」而非概念，末尾点出十个案例，和 0-2 形成「理论 / 上 |

### 第二节 Deep Agents 基础

- [1_Deep_Agent_基础.ipynb](./1_Deep_Agent_基础.ipynb) — 三层技术栈、第一个 Deep Agent、消息历史、多轮对话、流式输出、任务规划、中间件

### 第三节 LangGraph 基础

- [2_LangGraph_基础.ipynb](./2_LangGraph_基础.ipynb) — 五种图（串行 / 并行 / 路由 / 编排者-工作者 / 评估者-优化者）与 ReAct Agent 循环

### 第四节 虚拟文件系统

- [3_虚拟文件系统.ipynb](./3_虚拟文件系统.ipynb) — 存储后端、内置文件工具、自动摘要、上下文污染与清理、工具重试

### 第五节 子 Agent 与长期记忆

- [4_子Agent与上下文隔离.ipynb](./4_子Agent与上下文隔离.ipynb) — 子 Agent 定义、结构化输出、多子 Agent 协作、异步子 Agent
- [5_长期记忆.ipynb](./5_长期记忆.ipynb) — Checkpointer（内存 / SQLite）、StoreBackend 跨会话记忆

### 第六节 Skills 与 MCP

- [6_Skills和权限.ipynb](./6_Skills和权限.ipynb) — Skill 规范与渐进式加载、FilesystemPermission 权限控制
- [7_MCP_集成.ipynb](./7_MCP_集成.ipynb) — MCPAdapter 接入远程 HTTP 与本地 stdio MCP 服务

### 第七节 可观测性与人机协作

- [8_LangSmith_监控与追踪.ipynb](./8_LangSmith_监控与追踪.ipynb) — 追踪 Deep Agent 调用链、查看 Token 与运行记录
- [9_Human-in-the-Loop_人机协作.ipynb](./9_Human-in-the-Loop_人机协作.ipynb) — 中断与恢复、四种人工决策、多轮审批、子 Agent 审批

## 环境准备

1. **Python**：3.12 及以上。
2. **安装依赖**：

   ```bash
   pip install -r requirements.txt
   ```

3. **配置环境变量**（按课程进度需要）：

   | 环境变量 | 用途 | 用到它的课 |
   |---|---|---|
   | `DEEPSEEK_API_KEY` | DeepSeek 模型（`deepseek-flash`） | 全部 |
   | `TAVILY_API_KEY` | Tavily 联网搜索工具 | 第 1、3、4 课 |
   | `LANGSMITH_API_KEY` | LangSmith 追踪 | 第 8 课 |
   | `ARK_API_KEY` | Seedream 文生图 MCP 服务 | 第 7 课 |

4. **启动 Notebook**：

   ```bash
   jupyter lab
   ```

   也可以直接用 VS Code 打开 `.ipynb`，选择安装了 `requirements.txt` 依赖的 Python 环境作为内核。

## 学习建议

- **按顺序学**：第 1 课建立全局观，第 2 课补图思维，第 3–9 课逐项拆解 Harness 能力。
- **先读文字再跑代码**：每份 Notebook 的文字解释都是为自学写的；跑完代码后建议改一改参数或提示词，观察输出变化。
- **注意版本**：本课程基于 `deepagents>=0.7.53`、`langchain>=1.7.0`、`langgraph>=1.3.3`；框架迭代较快，遇到 API 变化以 [LangChain 官方文档](https://docs.langchain.com/) 为准。
- **配套活动**：课程配套 7 次打卡学习计划，详见 [课程宣传.md](./课程宣传.md)。
