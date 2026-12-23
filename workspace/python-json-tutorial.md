# Python 中的 JSON 数据处理教程

> 本教程介绍 Python 标准库 `json` 模块的核心用法，包括解析、生成与常见问题处理。读完约需 5 分钟。

## 一、JSON 简介

**JSON**（JavaScript Object Notation）是一种轻量级的数据交换格式。它以纯文本存储数据，结构清晰，便于阅读和解析，是网络 API 中最常用的数据格式之一。

Python 标准库自带 `json` 模块，无需安装第三方包。JSON 与 Python 数据类型的对应关系如下：

| JSON 类型 | Python 类型 | 说明 |
|-----------|-------------|------|
| `object` | `dict` | 对象，键值对集合 |
| `array` | `list` | 数组，有序列表 |
| `string` | `str` | 字符串 |
| `number` | `int` / `float` | 数字 |
| `true` / `false` | `bool` | 布尔值 |
| `null` | `None` | 空值 |

## 二、解析 JSON

解析指把 JSON 文本转换为 Python 对象，也叫**反序列化**。`json` 模块提供两个函数：

- `json.loads()`：解析 JSON 字符串
- `json.load()`：解析文件内容

```python
import json

# 将 JSON 字符串解析为 Python 对象
text = '{"name": "小明", "age": 18}'
data = json.loads(text)
print(data["name"])   # 输出：小明

# 从文件读取并解析
with open("data.json", "r", encoding="utf-8") as f:
    data = json.load(f)
```

解析成功后，`data` 即为普通的 `dict` 或 `list`，可像 Python 原生对象一样访问。

## 三、生成 JSON

生成指把 Python 对象转换为 JSON 文本，也叫**序列化**。常用函数有两个：

- `json.dumps()`：返回 JSON 字符串
- `json.dump()`：直接写入文件

```python
import json

data = {"name": "小明", "age": 18, "tags": ["学生", "编程"]}

# 转为字符串，保留中文并美化缩进
text = json.dumps(data, ensure_ascii=False, indent=2)
print(text)

# 写入文件
with open("data.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
```

两个参数值得注意：

- `ensure_ascii=False`：保留中文，避免转成 `\uXXXX`
- `indent=2`：美化输出，便于阅读

## 四、常见问题

1. **中文被转义**。`dumps()` 默认把非 ASCII 字符转成 `\uXXXX`。设置 `ensure_ascii=False` 即可，写入文件时记得使用 `encoding="utf-8"`。
2. **无法序列化的类型**。`datetime`、自定义对象等类型会抛出 `TypeError`。此时可传入 `default` 参数，指定转换函数：

```python
import json
from datetime import datetime

data = {"time": datetime.now()}
text = json.dumps(data, default=str)   # 将 datetime 转为字符串
```

3. **解析非法 JSON**。字符串格式错误时抛出 `json.JSONDecodeError`，可用 `try` / `except` 捕获。

## 五、小结

| 需求 | 函数 |
|------|------|
| 字符串 → Python 对象 | `json.loads()` |
| 文件 → Python 对象 | `json.load()` |
| Python 对象 → 字符串 | `json.dumps()` |
| Python 对象 → 文件 | `json.dump()` |

处理中文时，建议统一使用 `ensure_ascii=False` 与 `encoding="utf-8"`，可避免绝大多数编码问题。

> 字数：约 800 | 适用版本：Python 3.8+ | 最后更新：2026-04-10
