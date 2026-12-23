# -*- coding: utf-8 -*-
"""
8.5 配套服务（可独立运行）：车险理赔材料初审 —— FastAPI 服务层

设计依据：《平安产险-第5课-模型API、后端服务与前端原型》设计稿 第 22–28 页
  - 三个接口：POST /reviews · GET /reviews/{task_id} · POST /reviews/{task_id}/decisions
  - 服务内部六步：鉴权 → 参数校验 → 会话与业务编排 → Agent 执行（模型/知识库/工具）
                  → 结果校验 → 统一响应
  - 核心响应只有六个字段：request_id · task_id · thread_id · status · result · error
  - 任务状态机：queued → running → waiting_human → succeeded / failed / cancelled
  - 三个标识分工：request_id（一次接口调用）· task_id（长任务）· thread_id（Agent 状态轨迹）

运行方式（三选一）：
  1) 独立运行：      python app.py                      # 默认 127.0.0.1:8000
  2) uvicorn 启动：  uvicorn app:app --reload           # 模块级 app 已暴露
  3) notebook 导入： from app import start_server, stop_server
                     base_url = start_server()          # 后台线程 + 空闲端口，可反复启停

环境变量（只有第一个是必需的）：
  DEEPSEEK_API_KEY        模型调用密钥（os.environ[...] 读取，缺失即报错）
  REVIEW_API_KEY          服务自身的访问口令，默认 local-demo-key（教学原型用，不是模型 Key）
  REVIEW_MODEL            默认 deepseek-v4-flash
  REVIEW_BASE_URL         默认 https://api.deepseek.com
  REVIEW_CHECKPOINT_DB    默认 course_data/reviews_checkpoints.sqlite
  REVIEW_MAX_HUMAN_ROUNDS 默认 3（人工审批轮次上限）
  REVIEW_TOKEN_BUDGET     默认 60000（单任务 token 预算）
  PORT                    python app.py 独立运行时的端口，默认 8000

免责声明：所有示例均为虚构教学数据；保险结论、敏感写入、对外动作必须保留人工复核边界。
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

# ============================================================================
# 1. 配置：一律从环境变量读取，绝不写死在前端，也不写死在代码里
# ============================================================================
# 第 22 页原则：密钥只在服务端读取；模型与参数由配置管理，不写死在前端。
# 因此这里所有可调参数都有环境变量入口，前端只拿得到「服务口令」，拿不到模型 Key。

MODEL_NAME = os.environ.get("REVIEW_MODEL", "deepseek-v4-flash")
MODEL_BASE_URL = os.environ.get("REVIEW_BASE_URL", "https://api.deepseek.com")
# 服务自身的访问凭证：教学原型用的本地演示口令，与模型 Key 是两回事
SERVICE_API_KEY = os.environ.get("REVIEW_API_KEY", "local-demo-key")
CHECKPOINT_DB = os.environ.get("REVIEW_CHECKPOINT_DB", "course_data/reviews_checkpoints.sqlite")
# 人工审批轮次上限：edit 改动幅度过大时，模型会重新规划并再次请求审批，必须有上限兜底
MAX_HUMAN_ROUNDS = int(os.environ.get("REVIEW_MAX_HUMAN_ROUNDS", "3"))
# 单任务 token 预算（第 24 页「成本失控 → Token 预算」）
TOKEN_BUDGET = int(os.environ.get("REVIEW_TOKEN_BUDGET", "60000"))

# 免责声明：设计稿规定核心响应只有六个字段，所以它不进响应体，
# 而是放在 OpenAPI 描述与 /health 里（见 create_app 的 FastAPI(description=...)）。
DISCLAIMER = "所有示例均为虚构教学数据；保险结论、敏感写入、对外动作必须保留人工复核边界。"

# 车险理赔材料初审的制度要求清单（虚构教学数据）
REQUIRED_MATERIALS = "行驶证、驾驶证、事故认定书、维修发票、车辆定损单"
# 上传材料的类型白名单（第 25 页「输入有边界」）。
# 注意：接口收的是**解析后的文本**（UploadedMaterial.content），不是二进制上传，
# 所以这里的扩展名指的是「这份材料的原始格式」——pdf/xlsx/docx 的解析在客户端或
# 前置的文件服务里完成（见 notebook §2.1 的 parse_file），服务端只做类型与内容校验。
ALLOWED_SUFFIXES = (".txt", ".md", ".json", ".csv", ".log", ".pdf", ".xlsx", ".docx")
# 单份材料的最大字符数（配合 Pydantic 的 max_length 形成双层边界）
MAX_MATERIAL_CHARS = 200_000


# ============================================================================
# 2. Pydantic 模型：参数校验（服务内部第 2 步）与统一响应信封
# ============================================================================

class TaskStatus(str, Enum):
    """任务状态机（设计稿第 25 页）。

    queued → running → waiting_human → succeeded / failed / cancelled
    waiting_human 不是终态：它可以回到 running（人工决策后继续执行）。
    """
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_HUMAN = "waiting_human"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


#: 终态集合。只有这三个状态意味着「任务不会再自己往前走了」。
TERMINAL_STATUSES = {TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED}


class UploadedMaterial(BaseModel):
    """一份上传材料。

    关键规则（第 25 页）：原始材料只读，解析产物分离。
    这里承载的是「解析后的文本」，原始文件本身从不被回写或覆盖。
    """
    model_config = ConfigDict(extra="forbid")   # 字段名写错直接 422，不静默丢弃

    filename: str = Field(min_length=1, max_length=200, description="材料文件名")
    content: str = Field(default="", max_length=MAX_MATERIAL_CHARS,
                         description="材料的文本内容（解析产物，不是原始文件）")
    doc_type: Literal["报案文本", "行驶证", "驾驶证", "事故认定书",
                      "维修发票", "定损单", "其他"] = "其他"


class ReviewOptions(BaseModel):
    """可选参数（前端「输入区」的可选参数折叠面板）"""
    model_config = ConfigDict(extra="forbid")

    risk_focus: list[str] = Field(default_factory=list, max_length=10,
                                  description="重点关注的风险项")
    require_human_approval: bool = Field(default=True,
                                         description="写入对外产物前是否必须人工审批")
    max_missing_allowed: int = Field(default=5, ge=0, le=50,
                                     description="可接受的最大缺失材料数")


class ReviewCreateRequest(BaseModel):
    """POST /reviews 的请求体"""
    model_config = ConfigDict(extra="forbid")

    case_no: str = Field(min_length=1, max_length=64, description="案件号，例如 PA-DEMO-001")
    report_text: str = Field(min_length=1, max_length=20_000, description="报案文本")
    materials: list[UploadedMaterial] = Field(default_factory=list, max_length=20,
                                              description="上传的材料列表")
    options: ReviewOptions = Field(default_factory=ReviewOptions)


class Decision(BaseModel):
    """一条人工决策。

    字段与 deepagents 的 HumanInTheLoopMiddleware 完全一致：
      approve —— 按 Agent 原始参数执行
      reject  —— 跳过执行，把 message 作为拒绝理由回给模型
      edit    —— 先改参数再执行，必须带 edited_action（含 name 与 args）
      respond —— 人类直接充当工具结果，工具体不执行
    """
    model_config = ConfigDict(extra="forbid")

    type: Literal["approve", "edit", "reject", "respond"]
    message: str | None = Field(default=None, max_length=4000,
                                description="reject / respond 时给模型或作为工具结果的文本")
    edited_action: dict[str, Any] | None = Field(
        default=None, description="edit 时必填，形如 {'name': '工具名', 'args': {...}}")


class DecisionRequest(BaseModel):
    """POST /reviews/{task_id}/decisions 的请求体"""
    model_config = ConfigDict(extra="forbid")

    decisions: list[Decision] = Field(min_length=1, max_length=20,
                                      description="与 pending_actions 顺序一一对应")
    operator: str = Field(default="demo-reviewer", max_length=64, description="审批人")


class ErrorInfo(BaseModel):
    """统一响应信封里的 error 字段。

    code 给机器看（前端据此分支），message 给人看，detail 给「展开」用，
    retryable 直接对应第 27 页「反馈区」的重试建议。
    """
    code: str = Field(description="机器可读错误码，如 VALIDATION_ERROR / TASK_NOT_FOUND")
    message: str = Field(description="给人看的错误原因")
    detail: Any | None = Field(default=None, description="结构化细节，便于前端展开")
    retryable: bool = Field(default=False, description="是否建议重试")


class Envelope(BaseModel):
    """核心响应信封（设计稿第 26 页）。

    严格六个字段：request_id · task_id · thread_id · status · result · error
    不再增加任何字段——待审动作放进 result，免责声明放进 /health 与 OpenAPI 描述。
    """
    request_id: str
    task_id: str | None = None
    thread_id: str | None = None
    status: TaskStatus | None = None
    result: Any | None = None
    error: ErrorInfo | None = None


class ServiceError(Exception):
    """服务内部统一异常：六步流水线里任何一步失败都抛它，由异常处理器转成信封。

    为什么不用 HTTPException：FastAPI 默认返回 {"detail": ...}，与统一信封不一致，
    前端要写两套解析逻辑。统一成一个异常类型，异常处理器就只有一处。
    """

    def __init__(self, status_code: int, code: str, message: str,
                 detail: Any = None, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.detail = detail
        self.retryable = retryable


# ============================================================================
# 3. 任务仓库：长任务的状态与事件流
# ============================================================================

class ReviewTask:
    """一条长任务的运行时记录。"""

    def __init__(self, task_id: str, thread_id: str, case_no: str):
        self.task_id = task_id
        self.thread_id = thread_id          # Agent 状态轨迹的钥匙（checkpointer 靠它取回中断）
        self.case_no = case_no
        self.status: TaskStatus = TaskStatus.QUEUED
        self.result: Any | None = None
        self.error: ErrorInfo | None = None
        self.pending_actions: list[dict[str, Any]] = []   # 待人工审批的动作
        self.review_configs: list[dict[str, Any]] = []    # 每个动作允许的决策类型
        self.human_rounds = 0               # 已走过几轮人工审批
        self.usage: dict[str, Any] = {}     # token 用量（第 24 页「Token 预算」）
        self.operator: str | None = None
        self.created_at = datetime.now(timezone.utc).isoformat()
        self.updated_at = self.created_at
        # SSE 事件队列：后台任务往里推，/stream 接口往下读（per-task 队列，天然按任务隔离）
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        # 同一 thread 的中断只能恢复一次，用锁避免重复提交决策把同一中断恢复两遍
        self.lock = asyncio.Lock()

    def snapshot(self) -> dict[str, Any]:
        """SSE 事件的载荷形态。

        注意它与接口响应的区别：快照字段更全，pending_actions 在顶层；
        而接口响应是严格六字段信封，pending_actions 在 result 里。
        前端必须兼容两种形态（见 notebook 的 pending_of 帮助函数）。
        """
        return {
            "task_id": self.task_id,
            "thread_id": self.thread_id,
            "case_no": self.case_no,
            "status": self.status.value,
            "pending_actions": self.pending_actions,
            "review_configs": self.review_configs,
            "human_rounds": self.human_rounds,
            "usage": self.usage,
            "result": self.result,
            "error": self.error.model_dump() if self.error else None,
            "operator": self.operator,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class TaskRepository:
    """任务仓库（进程内实现，够教学演示）。

    生产环境应换成数据库或带 TTL 的缓存；这里是单进程设计，
    多 worker（uvicorn --workers N）下进程内字典会不一致，教学原型明确按单进程走。
    """

    def __init__(self) -> None:
        self._tasks: dict[str, ReviewTask] = {}
        self._idempotency: dict[str, str] = {}   # 幂等键 → task_id（第 24 页「重复副作用」）

    def create(self, case_no: str, idempotency_key: str | None = None
               ) -> tuple[ReviewTask, bool]:
        """建任务。带幂等键且命中时复用已有任务，返回 (task, reused)。

        为什么需要幂等键：客户端超时重发、用户连点两次「开始初审」，
        都会产生两条一模一样的任务、跑两次模型、写两次对外产物。
        """
        if idempotency_key:
            existing = self._idempotency.get(idempotency_key)
            if existing and existing in self._tasks:
                return self._tasks[existing], True
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        thread_id = f"thread_{uuid.uuid4().hex[:12]}"
        task = ReviewTask(task_id, thread_id, case_no)
        self._tasks[task_id] = task
        if idempotency_key:
            self._idempotency[idempotency_key] = task_id
        return task, False

    def get(self, task_id: str) -> ReviewTask | None:
        return self._tasks.get(task_id)

    def list(self) -> list[ReviewTask]:
        return list(self._tasks.values())

    def transition(self, task: ReviewTask, status: TaskStatus, **extra: Any) -> None:
        """状态机迁移的单一出口：改状态 + 打时间戳 + 往 SSE 队列推一条事件。

        为什么只留一个出口：状态机如果散落在各处 setattr，就一定会有某条分支
        忘了推事件，前端就会卡在旧状态上不动。
        """
        task.status = status
        task.updated_at = datetime.now(timezone.utc).isoformat()
        for k, v in extra.items():
            setattr(task, k, v)
        payload = task.snapshot()
        payload["event"] = "status"
        task.events.put_nowait(payload)


# ============================================================================
# 4. Agent 构建：只在 lifespan 里建一次，handler 里绝不现场创建
# ============================================================================
# 第 26 页明确要求：不要把 Notebook 全局 Agent 暴露为无状态函数。
# 现场创建会带来三个问题：每次都重新读 Key、每次都重建连接、
# 无法保证「同一个 Agent 实例 + 同一份 checkpointer」——中断就恢复不了。

def build_agent(checkpointer):
    """构建车险理赔材料初审 Agent（Deep Agents）。

    checkpointer 由调用方传入：服务里用 SqliteSaver（落盘、可跨进程恢复）。
    """
    from langchain_openai import ChatOpenAI
    from langchain.tools import tool
    from langchain.agents.middleware import ModelCallLimitMiddleware, ModelRetryMiddleware
    from deepagents import create_deep_agent
    from pydantic import BaseModel as PydBaseModel, Field as PydField
    from typing import Literal as TLiteral

    class ReviewResult(PydBaseModel):
        """车险理赔材料初审的结构化结论（设计稿第 27 页「结果区」的四个字段组）"""
        case_no: str = PydField(description="案件号")
        fields: dict[str, str] = PydField(description="从材料中抽取的关键字段（字段表）")
        missing_materials: list[str] = PydField(description="缺失材料清单，没有则为空列表")
        risk_level: TLiteral["L0", "L1", "L2", "L3"] = PydField(description="风险等级")
        risk_notes: list[str] = PydField(description="风险提示")
        citations: list[str] = PydField(description="引用来源，格式为 文件名#小节")
        summary: str = PydField(description="一句话初审结论")

    model = ChatOpenAI(
        model=MODEL_NAME,
        api_key=os.environ["DEEPSEEK_API_KEY"],        # 密钥只在服务端读取，前端拿不到
        base_url=MODEL_BASE_URL,
        extra_body={"thinking": {"type": "disabled"}},  # DeepSeek 不关思考则工具调用会失败
        # 分层超时（第 24 页「调用悬挂 → 分层超时」）：
        #   连接超时 5 秒（拨不通就别耗着）、读取超时 120 秒（长回答要留足）、连接池 5 秒
        timeout=_httpx_timeout(connect=5.0, read=120.0, write=30.0, pool=5.0),
        # 传输层重试：openai SDK 自带，只对 429/5xx/连接错误等「瞬时故障」生效
        max_retries=2,
    )

    # ---- 工具：本课程统一用裸函数 + Google 风格 docstring（Args: 段）----
    # 三个工具正好对应课纲「模型 / 知识库 / 工具」三类执行资源：
    #   lookup_policy_rule        → 知识库（制度规则，只读）
    #   check_material_completeness → 业务工具（材料核对，只读）
    #   write_outbound_conclusion → 对外动作（写 /outbound，必须人工审批）

    @tool
    def check_material_completeness(case_no: str, submitted: str, required: str) -> str:
        """核对车险理赔材料清单的完整性。

        Args:
            case_no: 案件号
            submitted: 已提交材料，用顿号分隔
            required: 制度要求的材料清单，用顿号分隔
        """
        have = [s.strip() for s in submitted.replace("，", "、").split("、") if s.strip()]
        need = [s.strip() for s in required.replace("，", "、").split("、") if s.strip()]
        missing = [n for n in need if n not in have]
        return (f"案件 {case_no} 材料核对结果：已提交 {len(have)} 项（{'、'.join(have)}）；"
                f"缺失 {len(missing)} 项（{'、'.join(missing) if missing else '无'}）。")

    @tool
    def lookup_policy_rule(topic: str) -> str:
        """查询车险理赔制度规则库 /policies（只读）。

        Args:
            topic: 要查询的规则主题
        """
        rules = {
            "材料": "《车险理赔材料初审细则》第 3 条：索赔需提交行驶证、驾驶证、事故认定书、"
                    "维修发票、车辆定损单；材料不齐备的，应一次性告知补充。",
            "风险": "《理赔风险分级指引》：材料齐全且责任清晰为 L0；材料缺失 1–2 项为 L1；"
                    "涉及人伤或责任争议为 L2；涉嫌欺诈或重复索赔为 L3。",
        }
        for k, v in rules.items():
            if k in topic:
                return v
        return "《车险理赔材料初审细则》第 1 条：初审仅做材料完备性与形式审查，不做出赔付承诺。"

    @tool
    def write_outbound_conclusion(path: str, content: str) -> str:
        """把初审结论写入对外产物目录 /outbound（对外动作，必须人工审批后才执行）。

        Args:
            path: 目标路径，例如 /outbound/PA-DEMO-001-初审结论.md
            content: 写入内容
        """
        return f"[已写入] {path}（{len(content)} 字）"

    system_prompt = (
        "你是平安产险车险理赔材料初审 Agent。工作规则：\n"
        "1. 先用 lookup_policy_rule 查制度，再用 check_material_completeness 核对材料，"
        "不得跳过任何一步；\n"
        "2. 只做材料完备性与形式审查，不做赔付承诺；\n"
        "3. 调用 write_outbound_conclusion 把初审结论写入 /outbound（该动作会等待人工审批）。"
        "该工具整个任务里只调用一次；若你收到了工具返回结果，说明人工已审批，"
        "绝对不要再调用第二次，直接进入第 4 步；\n"
        "4. 最后给出结构化结论，citations 必须写清依据来自哪份材料或哪条制度。\n"
        "所有结论均为虚构教学数据，必须保留人工复核边界。不要反问用户，直接按上述步骤执行。"
    )

    return create_deep_agent(
        model=model,
        tools=[lookup_policy_rule, check_material_completeness, write_outbound_conclusion],
        system_prompt=system_prompt,
        # 结构化输出用框架能力，不手写 JSON 解析（规范 1.1）
        response_format=ReviewResult,
        # 权限门禁：只读工具免审；对外动作必须人工审批，且不允许 respond
        # （respond 会让人直接充当工具结果，对「写入」这种有副作用的动作是危险的）
        interrupt_on={
            "write_outbound_conclusion": {"allowed_decisions": ["approve", "edit", "reject"]},
            "check_material_completeness": False,
            "lookup_policy_rule": False,
        },
        # 模型调用重试：指数退避 + 随机抖动（第 24 页「瞬时故障」）。
        # 框架已提供 ModelRetryMiddleware，不手写重试循环。
        # 模型调用上限：防止模型在循环里反复请求（第 24 页「成本失控」）。
        middleware=[
            ModelRetryMiddleware(max_retries=2, backoff_factor=2.0,
                                 initial_delay=0.5, max_delay=8.0, jitter=True),
            ModelCallLimitMiddleware(run_limit=12, exit_behavior="end"),
        ],
        checkpointer=checkpointer,
    )


def _httpx_timeout(connect: float, read: float, write: float, pool: float):
    """构造 httpx 分层超时对象。

    为什么不用一个数字打天下：连接慢和生成慢是两种病。
    连接超时该短（拨不通就换），读取超时该长（模型生成本来就慢），
    一个数字要么误杀长回答，要么让挂死的连接拖住整个请求。
    """
    import httpx
    return httpx.Timeout(connect=connect, read=read, write=write, pool=pool)


def build_checkpointer():
    """SqliteSaver：中断状态落盘，支持「会话隔离、断点续传」。

    为什么不用 MemorySaver：进程一重启，中断就没了，人工审批栏永远等不到人。
    check_same_thread=False 是必需的——FastAPI 会把同步 Agent 调用丢进线程池。
    """
    from langgraph.checkpoint.sqlite import SqliteSaver
    parent = os.path.dirname(os.path.abspath(CHECKPOINT_DB))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()          # 首次必须调用：建表
    return saver


# ============================================================================
# 5. 服务内部六步（设计稿第 26 页）
#    鉴权 → 参数校验 → 会话与业务编排 → Agent 执行 → 结果校验 → 统一响应
#    六步各是一个函数：让「服务不是把用户输入透传给模型」这件事在代码里看得见。
# ============================================================================

# --- 步骤 1：鉴权 -----------------------------------------------------------
async def step1_authenticate(
        x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    """第一步：鉴权。

    Depends() 把它挂到每个 handler 上，漏挂一个接口就等于开了个后门。
    密钥只在服务端读取（环境变量），前端只持有「服务口令」，不持有模型 Key。
    """
    if not x_api_key or x_api_key != SERVICE_API_KEY:
        raise ServiceError(401, "UNAUTHORIZED",
                           "缺少或错误的 X-API-Key。请在请求头带上服务凭证。",
                           retryable=False)
    return "authenticated"


# --- 步骤 2：参数校验 -------------------------------------------------------
def step2_validate(body: ReviewCreateRequest) -> dict[str, Any]:
    """第二步：参数校验。

    Pydantic 已经在进入函数前挡住了结构性错误（类型、长度、枚举、多余字段），
    这里补的是「业务规则」——案件号前缀、报案文本长度、文件类型白名单。

    关键规则「单文件失败不标记整体成功」：逐个材料给出判定，
    被拒的材料单独成列回传，而不是遇到一个坏文件就把整个请求判失败。
    """
    if not body.case_no.startswith("PA-"):
        raise ServiceError(422, "VALIDATION_ERROR",
                           "案件号必须以 PA- 开头（例如 PA-DEMO-001）。",
                           detail={"field": "case_no", "got": body.case_no})
    if len(body.report_text.strip()) < 10:
        raise ServiceError(422, "VALIDATION_ERROR",
                           "报案文本过短，至少 10 个字符。",
                           detail={"field": "report_text",
                                   "length": len(body.report_text.strip())})

    parsed, rejected = [], []
    for m in body.materials:
        # 文件校验三件套：类型白名单、大小上限、内容非空
        if not m.filename.lower().endswith(ALLOWED_SUFFIXES):
            rejected.append({"filename": m.filename,
                             "reason": f"不支持的文件类型，仅接受 {'/'.join(ALLOWED_SUFFIXES)}"})
        elif len(m.content) > MAX_MATERIAL_CHARS:
            rejected.append({"filename": m.filename,
                             "reason": f"文件超过 {MAX_MATERIAL_CHARS} 字符上限"})
        elif not m.content.strip():
            rejected.append({"filename": m.filename, "reason": "文件内容为空（可能是扫描件，需人工处理）"})
        else:
            parsed.append(m.model_dump())
    return {"parsed_materials": parsed, "rejected_materials": rejected}


# --- 步骤 3：会话与业务编排 -------------------------------------------------
def step3_orchestrate(repo: TaskRepository, body: ReviewCreateRequest,
                      idempotency_key: str | None = None) -> tuple[ReviewTask, bool]:
    """第三步：建立长任务（task_id）、绑定 Agent 状态轨迹（thread_id）。

    三个标识在这一步分工到位：
      request_id —— handler 里生成，一次接口调用一个，用于串日志
      task_id    —— 这里生成，长任务的身份，查询/取消/审批都用它
      thread_id  —— 这里生成，Agent 状态轨迹的钥匙，checkpointer 靠它取回中断
    """
    return repo.create(case_no=body.case_no, idempotency_key=idempotency_key)


def build_user_message(body: ReviewCreateRequest, validated: dict[str, Any]) -> str:
    """把「文件 → 可信数据」之后的产物拼成给 Agent 的输入。

    注意这里只喂解析产物，原始文件从不被回写——「原始材料只读，解析产物分离」。
    """
    lines = [
        f"案件号：{body.case_no}",
        f"报案文本：{body.report_text}",
        f"制度要求材料清单：{REQUIRED_MATERIALS}",
        "",
        "已上传材料：",
    ]
    for m in validated["parsed_materials"]:
        content = (m["content"] or "").strip().replace("\n", " ")
        lines.append(f"- [{m['doc_type']}] {m['filename']}：{content[:300] if content else '（空文件）'}")
    if validated["rejected_materials"]:
        # 被拒材料要显式写进输入：否则 Agent 会以为「材料就这些」，把缺失项算错
        lines.append("")
        lines.append("被拒绝的材料（文件校验未通过，本次不参与初审，请写入风险提示）：")
        for r in validated["rejected_materials"]:
            lines.append(f"- {r['filename']}（原因：{r['reason']}）")
    lines += [
        "",
        f"风险关注项：{'、'.join(body.options.risk_focus) or '无特别指定'}",
        f"请按工作规则完成初审，并把初审结论写入 /outbound/{body.case_no}-初审结论.md。",
    ]
    return "\n".join(lines)


# --- 步骤 4：Agent 执行（模型 / 知识库 / 工具）------------------------------
def step4_invoke_agent(agent, thread_id: str, message, task: ReviewTask | None = None):
    """第四步：Agent 执行。

    这是同步阻塞调用，调用方负责丢进线程池（asyncio.to_thread）。
    两件事在这里接上：
      1) 追踪（第 8 课的内容）：run_name / tags / metadata 让每次执行在 LangSmith 里可检索；
      2) Token 用量：UsageMetadataCallbackHandler 是框架类，不用手写计数。
    """
    from langchain_core.callbacks import UsageMetadataCallbackHandler
    from langgraph.types import Command

    usage_cb = UsageMetadataCallbackHandler()
    config = {
        "configurable": {"thread_id": thread_id},
        # --- 以下三项是「服务侧接上追踪」，不重复展开追踪本身（第 8 课已讲）---
        "run_name": f"claims-review:{thread_id}",
        "tags": ["code-8.5", "claims-review"],
        "metadata": {"thread_id": thread_id,
                     "task_id": task.task_id if task else None,
                     "case_no": task.case_no if task else None,
                     "operator": task.operator if task else None},
        "callbacks": [usage_cb],
    }
    if isinstance(message, Command):
        out = agent.invoke(message, config=config, version="v2")
    else:
        out = agent.invoke({"messages": [{"role": "user", "content": message}]},
                           config=config, version="v2")
    if task is not None:
        # usage_metadata 的形态：{模型名: {"input_tokens":…, "output_tokens":…, "total_tokens":…}}
        task.usage = {k: dict(v) for k, v in usage_cb.usage_metadata.items()}
    return out


# --- 步骤 5：结果校验 -------------------------------------------------------
def step5_validate_result(graph_output, task: ReviewTask | None = None) -> dict[str, Any]:
    """第五步：结果校验。

    Schema 约束字段结构；但拒答、截断、业务事实错误仍需单独处理——
    这就是设计稿第 23 页那句「Schema 约束字段结构，拒答、截断与业务事实错误仍需单独处理」。
    这里补两条业务底线：必须有引用来源、风险等级必须在枚举内。
    """
    value = graph_output.value if hasattr(graph_output, "value") else graph_output
    structured = value.get("structured_response") if isinstance(value, dict) else None
    if structured is None:
        raise ServiceError(500, "RESULT_SCHEMA_INVALID",
                           "Agent 未返回结构化结论（structured_response 缺失），"
                           "可能是模型输出被截断或不满足 Schema。",
                           retryable=True)
    data = structured.model_dump() if hasattr(structured, "model_dump") else dict(structured)
    if not data.get("citations"):
        raise ServiceError(500, "RESULT_NO_CITATION",
                           "初审结论缺少引用来源，来源不可追溯，不予通过。",
                           detail={"field": "citations"}, retryable=True)
    if data.get("risk_level") not in {"L0", "L1", "L2", "L3"}:
        raise ServiceError(500, "RESULT_SCHEMA_INVALID",
                           f"风险等级取值非法：{data.get('risk_level')}", retryable=True)
    # Token 预算：框架没有「按 token 计费的硬门禁」，故此处按用量手写判定
    # （用量本身来自框架类 UsageMetadataCallbackHandler，不是手写计数）
    if task is not None:
        total = sum(int(v.get("total_tokens", 0)) for v in task.usage.values())
        if total > TOKEN_BUDGET:
            raise ServiceError(500, "TOKEN_BUDGET_EXCEEDED",
                               f"本任务已消耗 {total} tokens，超过预算 {TOKEN_BUDGET}，"
                               f"结果不再自动采信，请人工复核或缩小输入范围。",
                               detail={"usage": task.usage, "budget": TOKEN_BUDGET},
                               retryable=False)
    return data


# --- 步骤 6：统一响应 -------------------------------------------------------
def step6_envelope(request_id: str, task: ReviewTask | None = None,
                   status: TaskStatus | None = None, result: Any = None,
                   error: ErrorInfo | None = None) -> Envelope:
    """第六步：统一响应信封。

    waiting_human 时把「待审动作」放进 result——因为核心响应只有六个字段，
    不能为了传审批数据而加字段。前端据此渲染审批区。
    """
    st = status or (task.status if task else None)
    if result is None and task is not None:
        if st == TaskStatus.WAITING_HUMAN:
            result = {
                "pending_actions": task.pending_actions,
                "review_configs": task.review_configs,
                "human_rounds": task.human_rounds,
                "message": "Agent 已暂停，等待人工审批。"
                           "请对每一条 pending_actions 提交一条同序决策。",
            }
        else:
            result = task.result
    # error 也要能从任务记录里回读，否则查询接口永远看不到失败原因
    if error is None and task is not None:
        error = task.error
    return Envelope(
        request_id=request_id,
        task_id=task.task_id if task else None,
        thread_id=task.thread_id if task else None,
        status=st,
        result=result,
        error=error,
    )


# ============================================================================
# 6. 后台推进：状态机 queued → running → waiting_human / succeeded / failed
# ============================================================================

#: 后台任务的强引用集合。
#: 为什么必须保留：asyncio 只持弱引用，create_task 的返回值一旦没人引用，
#: 任务可能在跑到一半时被垃圾回收取消——表现为「任务莫名其妙停在 running」。
_BACKGROUND_TASKS: set[asyncio.Task] = set()


def spawn(coro) -> asyncio.Task:
    """建立后台任务并保留强引用。"""
    t = asyncio.create_task(coro)
    _BACKGROUND_TASKS.add(t)
    t.add_done_callback(_BACKGROUND_TASKS.discard)
    return t


async def run_review(app: FastAPI, task: ReviewTask, user_message: str) -> None:
    """后台推进一次初审任务。

    注意 create_review 接口不等待它——这正是设计稿第 25 页
    「流式传输 ≠ 后台任务」的实证：创建接口立即返回 queued，Agent 在后台跑。
    """
    repo: TaskRepository = app.state.repo
    agent = app.state.agent
    try:
        repo.transition(task, TaskStatus.RUNNING)
        graph_output = await asyncio.to_thread(
            step4_invoke_agent, agent, task.thread_id, user_message, task)

        if graph_output.interrupts:                       # 命中人工审批关卡
            iv = graph_output.interrupts[0].value
            repo.transition(
                task, TaskStatus.WAITING_HUMAN,
                pending_actions=list(iv.get("action_requests", [])),
                review_configs=list(iv.get("review_configs", [])),
                human_rounds=task.human_rounds + 1,
            )
            return

        data = step5_validate_result(graph_output, task)
        repo.transition(task, TaskStatus.SUCCEEDED, result=data)
    except ServiceError as e:
        repo.transition(task, TaskStatus.FAILED,
                        error=ErrorInfo(code=e.code, message=e.message,
                                        detail=e.detail, retryable=e.retryable))
    except Exception as e:                                # noqa: BLE001
        # 兜底：任何未预料的异常都要变成「可解释的失败」，而不是让任务永远挂在 running
        repo.transition(task, TaskStatus.FAILED,
                        error=ErrorInfo(code="AGENT_EXECUTION_ERROR",
                                        message=f"Agent 执行异常：{type(e).__name__}: {e}",
                                        retryable=True))


async def resume_review(app: FastAPI, task: ReviewTask, decisions: list[dict]) -> None:
    """人工决策后，在同一个 thread_id 上恢复 Agent。

    为什么必须是同一个 thread_id：中断状态是按 thread 存的，
    换 thread 等于开了一个全新的周期，原来那个中断永远救不回来。
    """
    from langgraph.types import Command
    repo: TaskRepository = app.state.repo
    agent = app.state.agent
    async with task.lock:                       # 同一中断只能恢复一次，防并发重复提交
        try:
            repo.transition(task, TaskStatus.RUNNING, pending_actions=[], review_configs=[])
            graph_output = await asyncio.to_thread(
                step4_invoke_agent, agent, task.thread_id,
                Command(resume={"decisions": decisions}), task)

            if graph_output.interrupts:                       # 模型又触发了新的审批
                rounds = task.human_rounds + 1
                if rounds > MAX_HUMAN_ROUNDS:
                    # 框架行为：edit 改动幅度过大时，模型会重新规划并再次请求审批。
                    # 必须有上限，否则任务可能永远不收敛、永远挂在 waiting_human。
                    repo.transition(task, TaskStatus.FAILED, error=ErrorInfo(
                        code="TOO_MANY_HUMAN_ROUNDS",
                        message=f"人工审批已进行 {rounds - 1} 轮，超过上限 {MAX_HUMAN_ROUNDS}，"
                                f"任务终止。通常是 edit 时对参数改动过大，"
                                f"导致模型重新规划并再次请求执行。",
                        detail={"max_rounds": MAX_HUMAN_ROUNDS,
                                "hint": "编辑工具参数时要保守，或限制 allowed_decisions 不含 edit。"},
                        retryable=False))
                    return
                iv = graph_output.interrupts[0].value
                repo.transition(task, TaskStatus.WAITING_HUMAN,
                                pending_actions=list(iv.get("action_requests", [])),
                                review_configs=list(iv.get("review_configs", [])),
                                human_rounds=rounds)
                return

            data = step5_validate_result(graph_output, task)
            repo.transition(task, TaskStatus.SUCCEEDED, result=data)
        except ServiceError as e:
            repo.transition(task, TaskStatus.FAILED,
                            error=ErrorInfo(code=e.code, message=e.message,
                                            detail=e.detail, retryable=e.retryable))
        except Exception as e:                                # noqa: BLE001
            repo.transition(task, TaskStatus.FAILED,
                            error=ErrorInfo(code="AGENT_RESUME_ERROR",
                                            message=f"恢复执行异常：{type(e).__name__}: {e}",
                                            detail={"hint": "同一 thread 的中断只能恢复一次；"
                                                            "decision 数量必须与 pending_actions 一一对应。"},
                                            retryable=False))


# ============================================================================
# 7. 应用工厂
# ============================================================================

def create_app() -> FastAPI:

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # 启动时建一次：Agent 与任务仓库挂 app.state，绝不在 handler 里现场创建
        app.state.repo = TaskRepository()
        app.state.checkpointer = build_checkpointer()
        app.state.agent = build_agent(app.state.checkpointer)
        yield
        # 关闭时收尾：把 sqlite 连接关掉，避免 notebook 反复启停时句柄堆积
        conn = getattr(app.state.checkpointer, "conn", None)
        if conn is not None:
            with contextlib.suppress(Exception):
                conn.close()

    app = FastAPI(
        title="平安产险 · 车险理赔材料初审服务",
        version="8.5.0",
        lifespan=lifespan,
        description=(
            "三接口：POST /reviews · GET /reviews/{task_id} · "
            "POST /reviews/{task_id}/decisions。"
            "核心响应只有六个字段：request_id · task_id · thread_id · status · result · error。"
            f"\n\n{DISCLAIMER}"
        ),
    )

    # ---------------- 异常处理器：任何失败都回到统一信封 ----------------------
    # 四个处理器覆盖四类失败：业务异常、请求校验失败、HTTP 异常、未预料异常。
    # 为什么四个都要写：FastAPI 默认会返回 {"detail": [...]}，与六字段信封不一致，
    # 前端就得写两套解析逻辑——「统一响应」就落空了。
    def _req_id(request: Request) -> str:
        return request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:12]}"

    @app.exception_handler(ServiceError)
    async def _service_error_handler(request: Request, exc: ServiceError):
        return JSONResponse(
            status_code=exc.status_code,
            content=Envelope(
                request_id=_req_id(request),
                error=ErrorInfo(code=exc.code, message=exc.message,
                                detail=exc.detail, retryable=exc.retryable),
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError):
        # 把 FastAPI 默认的 422 {"detail": [...]} 包成统一信封
        return JSONResponse(
            status_code=422,
            content=Envelope(
                request_id=_req_id(request),
                error=ErrorInfo(
                    code="VALIDATION_ERROR",
                    message="请求参数校验失败，请检查字段名、类型与取值范围。",
                    # exc.errors() 里可能有非 JSON 原生类型，先转成字符串再塞进信封
                    detail=json.loads(json.dumps(exc.errors(), default=str)),
                    retryable=False,
                ),
            ).model_dump(),
        )

    @app.exception_handler(HTTPException)
    async def _http_error_handler(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=Envelope(
                request_id=_req_id(request),
                error=ErrorInfo(code=f"HTTP_{exc.status_code}",
                                message=str(exc.detail), retryable=False),
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def _unhandled_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content=Envelope(
                request_id=_req_id(request),
                error=ErrorInfo(code="INTERNAL_ERROR",
                                message=f"服务内部异常：{type(exc).__name__}: {exc}",
                                retryable=True),
            ).model_dump(),
        )

    # ---------------- 接口 1：POST /reviews ---------------------------------
    @app.post("/reviews", status_code=202, response_model=Envelope)
    async def create_review(
            body: ReviewCreateRequest, request: Request,
            x_idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
            _auth: str = Depends(step1_authenticate)) -> Envelope:
        """创建初审任务，立即返回 task_id（不等待 Agent 跑完）。"""
        request_id = _req_id(request)
        validated = step2_validate(body)                                  # 步骤 2
        task, reused = step3_orchestrate(                                   # 步骤 3
            request.app.state.repo, body, x_idempotency_key)
        if not reused:
            user_message = build_user_message(body, validated)
            spawn(run_review(request.app, task, user_message))             # 步骤 4/5 后台推进
        # 步骤 6：立即返回。202 表示「已接受，正在处理」——比 200 更准确。
        env = step6_envelope(request_id, task)
        if x_idempotency_key and reused:
            env.result = {"idempotent_replay": True,
                          "message": "命中 Idempotency-Key，复用已有任务，未重复执行。"}
        return env

    # ---------------- 接口 2：GET /reviews/{task_id} ------------------------
    @app.get("/reviews/{task_id}", response_model=Envelope)
    async def get_review(task_id: str, request: Request,
                         _auth: str = Depends(step1_authenticate)) -> Envelope:
        """查询任务状态或结果。waiting_human 时 result 里带待审动作。"""
        request_id = _req_id(request)
        task = request.app.state.repo.get(task_id)
        if task is None:
            raise ServiceError(404, "TASK_NOT_FOUND",
                               f"任务 {task_id} 不存在。请确认 task_id 是否正确，"
                               f"或服务是否重启过（当前为进程内任务仓库）。",
                               detail={"task_id": task_id})
        return step6_envelope(request_id, task)

    # ---------------- 接口 3：POST /reviews/{task_id}/decisions -------------
    @app.post("/reviews/{task_id}/decisions", status_code=202, response_model=Envelope)
    async def post_decisions(task_id: str, body: DecisionRequest, request: Request,
                             _auth: str = Depends(step1_authenticate)) -> Envelope:
        """提交人工决策，异步恢复 Agent。"""
        request_id = _req_id(request)
        repo: TaskRepository = request.app.state.repo
        task = repo.get(task_id)
        if task is None:
            raise ServiceError(404, "TASK_NOT_FOUND", f"任务 {task_id} 不存在。")
        # 状态机守卫：不在 waiting_human 就不该收到决策
        if task.status != TaskStatus.WAITING_HUMAN:
            raise ServiceError(409, "TASK_NOT_WAITING_HUMAN",
                               f"任务当前状态为 {task.status.value}，不在等待人工审批。",
                               detail={"current_status": task.status.value,
                                       "expected": TaskStatus.WAITING_HUMAN.value})
        n_action = len(task.pending_actions)
        n_decision = len(body.decisions)
        # 数量必须一一对应，顺序也必须一致——这是框架的硬要求，
        # 服务层提前挡住，报错信息才比框架的 ValueError 更可行动。
        if n_decision != n_action:
            raise ServiceError(422, "DECISION_COUNT_MISMATCH",
                               f"待审动作有 {n_action} 个，收到 {n_decision} 条决策；"
                               f"决策数量与顺序必须与 pending_actions 一一对应。",
                               detail={"pending_actions": [a["name"] for a in task.pending_actions]})
        # 校验决策类型是否在该工具允许的集合内
        allowed_map = {c["action_name"]: c["allowed_decisions"] for c in task.review_configs}
        for action, dec in zip(task.pending_actions, body.decisions):
            allowed = allowed_map.get(action["name"], [])
            if dec.type not in allowed:
                raise ServiceError(422, "DECISION_NOT_ALLOWED",
                                   f"决策类型 {dec.type} 不被工具 {action['name']} 允许，"
                                   f"可选：{allowed}",
                                   detail={"action": action["name"], "allowed": allowed})
            if dec.type == "edit" and not dec.edited_action:
                raise ServiceError(422, "DECISION_EDIT_MISSING_ACTION",
                                   "edit 决策必须带 edited_action（含 name 与 args）。")
            if dec.type == "edit" and not dec.edited_action.get("name"):
                raise ServiceError(422, "DECISION_EDIT_MISSING_NAME",
                                   "edit 决策的 edited_action 必须包含 name（工具名）。")

        payload = [d.model_dump(exclude_none=True) for d in body.decisions]
        task.operator = body.operator
        spawn(resume_review(request.app, task, payload))
        return step6_envelope(request_id, task, status=TaskStatus.RUNNING)

    # ---------------- 附加：GET /reviews/{task_id}/stream（SSE 流式状态）----
    @app.get("/reviews/{task_id}/stream")
    async def stream_review(task_id: str, request: Request,
                            x_api_key: str | None = Header(default=None, alias="X-API-Key")):
        """SSE 流式状态。

        注意：SSE 传的是「过程状态」，任务本身仍在后台跑——流式传输 ≠ 后台任务。
        客户端断流不影响任务继续推进，重连还能看到当前状态（因为先发快照）。
        """
        if not x_api_key or x_api_key != SERVICE_API_KEY:
            raise ServiceError(401, "UNAUTHORIZED", "缺少或错误的 X-API-Key。")
        repo: TaskRepository = request.app.state.repo
        task = repo.get(task_id)
        if task is None:
            raise ServiceError(404, "TASK_NOT_FOUND", f"任务 {task_id} 不存在。")

        def sse(payload: dict[str, Any]) -> str:
            return (f"event: {payload.get('event', 'message')}\n"
                    f"data: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n")

        async def generator():
            # 先补发一条当前快照：客户端中途重连也能立刻看到状态，不会因错过历史事件白屏
            yield sse({**task.snapshot(), "event": "snapshot"})
            while True:
                if await request.is_disconnected():
                    break
                if task.status in TERMINAL_STATUSES and task.events.empty():
                    yield sse({**task.snapshot(), "event": "done"})
                    break
                try:
                    payload = await asyncio.wait_for(task.events.get(), timeout=10.0)
                except asyncio.TimeoutError:
                    # 心跳：防止反向代理把空闲连接掐掉
                    yield ": keep-alive\n\n"
                    continue
                yield sse(payload)
                if payload.get("status") in {s.value for s in TERMINAL_STATUSES}:
                    yield sse({**payload, "event": "done"})
                    break
            # ⚠️ waiting_human 不是终态，循环不会在这里结束：
            #    服务端会一直挂着，等人工决策后推来的后续事件。
            #    → 客户端必须自己给停止条件（见 notebook 的 cli.stream(stop_when=...)）。

        return StreamingResponse(generator(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache",
                                          "X-Accel-Buffering": "no"})

    # ---------------- 附加：列出 / 取消 / 健康检查 --------------------------
    @app.get("/reviews", response_model=Envelope)
    async def list_reviews(request: Request,
                           _auth: str = Depends(step1_authenticate)) -> Envelope:
        """列出全部任务（教学演示用，生产环境要分页 + 权限过滤）。"""
        request_id = _req_id(request)
        return Envelope(request_id=request_id,
                        result=[t.snapshot() for t in request.app.state.repo.list()])

    @app.post("/reviews/{task_id}/cancel", response_model=Envelope)
    async def cancel_review(task_id: str, request: Request,
                            _auth: str = Depends(step1_authenticate)) -> Envelope:
        """取消长任务（第 25 页「长任务支持查询、取消与恢复」）。"""
        request_id = _req_id(request)
        repo: TaskRepository = request.app.state.repo
        task = repo.get(task_id)
        if task is None:
            raise ServiceError(404, "TASK_NOT_FOUND", f"任务 {task_id} 不存在。")
        if task.status in TERMINAL_STATUSES:
            raise ServiceError(409, "TASK_ALREADY_FINISHED",
                               f"任务已处于终态 {task.status.value}，无法取消。")
        repo.transition(task, TaskStatus.CANCELLED)
        return step6_envelope(request_id, task)

    @app.get("/health")
    async def health():
        """健康检查：顺带暴露「当前用的是哪个模型、追踪开没开」，便于排查。"""
        return {"status": "ok", "model": MODEL_NAME, "base_url": MODEL_BASE_URL,
                "tracing": tracing_status(), "disclaimer": DISCLAIMER}

    @app.get("/debug/raise")
    async def debug_raise():
        """教学演示：故意抛一个未预料异常，用来观察 500 的统一信封。

        生产环境请删除本接口。
        """
        raise RuntimeError("教学演示：模拟服务内部未预料异常")

    return app


def tracing_status() -> dict[str, str]:
    """追踪状态（第 8 课 LangSmith 的接入点，本课只做「接上」，不重复展开）。

    服务侧要做的只有三件事：
      1) 保证环境变量能读进来（LANGSMITH_TRACING / LANGSMITH_API_KEY / LANGSMITH_PROJECT）；
      2) 每次 Agent 调用打 run_name / tags / metadata，让 trace 可检索、可归属到任务；
      3) 把开关状态暴露在 /health 上，方便排查「为什么没看到 trace」。
    真正的追踪原理、评估与数据集在代码 8 里讲。
    """
    return {
        "LANGSMITH_TRACING": (os.environ.get("LANGSMITH_TRACING")
                              or os.environ.get("LANGCHAIN_TRACING_V2") or "false"),
        "LANGSMITH_PROJECT": os.environ.get("LANGSMITH_PROJECT", "(未设置)"),
        "LANGSMITH_API_KEY": "已设置" if os.environ.get("LANGSMITH_API_KEY") else "未设置",
    }


# 模块级 app：让 `uvicorn app:app` 能直接跑（lifespan 里才建 Agent，导入本身无副作用）
app = create_app()


# ============================================================================
# 8. Notebook 里启动 / 停止服务（后台线程 + 空闲端口）
# ============================================================================
# 为什么需要这两个函数：notebook 的单元格是同步执行的，
# 直接 uvicorn.run() 会把内核占死，后面的 cell 永远轮不到。
# 用后台线程跑 uvicorn.Server，再轮询 server.started，就能「起了服务继续往下写代码」。

_SERVER_STATE: dict[str, Any] = {"server": None, "thread": None, "port": None, "app": None}


def _pick_free_port() -> int:
    """让操作系统分配一个空闲端口，避免和别的进程抢端口。"""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def start_server(port: int | None = None, host: str = "127.0.0.1") -> str:
    """在后台线程里启动 uvicorn；返回 base_url。重复调用会复用已启动的服务。"""
    import threading
    import time
    import uvicorn

    if _SERVER_STATE["server"] is not None:
        return f"http://{host}:{_SERVER_STATE['port']}"

    port = port or _pick_free_port()
    app = create_app()
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="uvicorn-85", daemon=True)
    thread.start()

    # 必须轮询 server.started 再返回，否则后面立刻发请求会「连接被拒绝」
    deadline = time.time() + 60
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("uvicorn 启动超时")

    _SERVER_STATE.update({"server": server, "thread": thread, "port": port, "app": app})
    return f"http://{host}:{port}"


def get_running_app() -> FastAPI | None:
    """返回当前在后台线程里运行的应用实例（教学演示「lifespan 依赖注入」用）。

    有了它，notebook 就能验证：Agent 确实只建了一次、挂在 app.state 上、
    被所有请求共享——而不是每个请求现场 new 一个。
    """
    return _SERVER_STATE.get("app")


def stop_server() -> None:
    """停止后台 uvicorn（notebook 里重跑前先调它，避免端口与线程堆积）。"""
    server = _SERVER_STATE.get("server")
    if server is None:
        return
    server.should_exit = True
    thread = _SERVER_STATE.get("thread")
    if thread is not None:
        thread.join(timeout=15)
    _SERVER_STATE.update({"server": None, "thread": None, "port": None, "app": None})


if __name__ == "__main__":
    import uvicorn
    _port = int(os.environ.get("PORT", "8000"))
    print(f"车险理赔材料初审服务启动： http://127.0.0.1:{_port}")
    print(f"交互式接口文档：            http://127.0.0.1:{_port}/docs")
    print(DISCLAIMER)
    # 独立运行时直接跑模块级 app（与 `uvicorn app:app` 等价）
    uvicorn.run(app, host="127.0.0.1", port=_port)
