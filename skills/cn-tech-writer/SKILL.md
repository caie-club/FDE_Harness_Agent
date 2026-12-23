---
name: cn-tech-writer
description: 中文技术写作专精能力包。在 tech-writer 的基础上增加中文文档的特殊规范（全角标点、中英文空格、中文序号等）。当面向中文读者撰写技术文档时优先使用此 Skill。
license: MIT
---

# 中文技术写作 Skill

> 本 Skill 扩展 `tech-writer` 的全部工作流程和规范。
> 以下为中文文档的额外要求。当与 `tech-writer` 规则冲突时，本 Skill 的规则优先。

## 激活流程（必须执行）

Deep Agents 不会自动继承另一个 Skill。激活本 Skill 后，必须按顺序读取：

1. `/skills/tech-writer/SKILL.md`：获取通用技术写作工作流程。
2. `/skills/tech-writer/references/style-guide.md`：获取完整格式和风格规范。
3. 再应用本文件的中文额外规范完成任务。

## 额外规范

- 使用全角中文标点（，。！？「」）
- 英文术语与中文之间留一个半角空格（例如：使用 Python 编写）
- 数字与单位之间留一个半角空格（例如：10 MB）
- 段落首行不缩进
- 标题序号使用中文数字（一、二、三...）

## 与父 Skill 的关系

本 Skill 是 `tech-writer` 的中文特化版本：
- 通过上述显式读取步骤应用 `tech-writer` 的全部 5 步工作流程
- 通过上述显式读取步骤应用 `tech-writer` 的全部通用规则与 `style-guide.md`
- 在此基础上叠加以上「额外规范」
- 当两者规则有差异时，以本 Skill 为准
