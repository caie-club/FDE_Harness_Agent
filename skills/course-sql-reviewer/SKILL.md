---
name: course-sql-reviewer
description: 审查 Agent 生成的 SQL 是否适合课堂与生产环境。只读查询（SELECT/WITH）、必须带 LIMIT、先看 schema 再写字段。当任务涉及 SQL 生成、SQL 审查或数据库查询安全时使用。
metadata:
  version: "1.0.0"
  owner: 课程组
---

# SQL 安全审查 Skill

这个 Skill 用于审查 Agent 生成的 SQL 是否适合课堂和生产环境。

## 审查清单

- SQL 必须是 SELECT 或 WITH。
- 必须避免 INSERT、UPDATE、DELETE、DROP、ALTER、CREATE、TRUNCATE 等写入或 DDL 语句。
- 查询默认要带 LIMIT。
- 如果问题需要表结构，应先查看 schema，不要猜字段。
- 回答中要把查询目的和 SQL 结果分开。
