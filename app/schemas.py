"""HTTP 请求类型：只负责结构校验，不访问数据或调用模型。"""
from typing import Literal
from pydantic import BaseModel


MaterialMode = Literal["ask", "discuss", "listen"]


Mode = Literal["chat", "voice"]


class ConversationIn(BaseModel):
    # voice：一进来就是语音对话；旧版的 screenshot / text 当作 chat
    source: Literal["chat", "voice", "screenshot", "text"] = "chat"
    material_id: int | None = None  # 从资料页开始：先附上这份资料
    material_mode: MaterialMode = "ask"


class ConversationPatch(BaseModel):
    source: Mode | None = None
    title: str | None = None


class AttachIn(BaseModel):
    material_id: int
    mode: MaterialMode = "ask"


class OpenerIn(BaseModel):
    gap_id: int | None = None
    discuss: bool = False  # 「继续聊」开的会话：Iris 先开口，回顾这个 GAP、引出话题


class MisheardIn(BaseModel):
    value: bool = True


class DeleteConversationsIn(BaseModel):
    ids: list[int]
    record_first: bool = False


class TTSIn(BaseModel):
    text: str
    always: bool = False  # 用户消息的英文版：没有原声，一定要合成（统一语音输出的账号也要）
    rate: float = 1.0  # 用户英文版的慢速：Google 按这个语速重新合成


class GapPatch(BaseModel):
    recall_question: str | None = None
    answer: str | None = None
    card_title: str | None = None
    card_content: str | None = None
    card_category: Literal["单词", "表达", "语法", "发音", "听力", "语用", "其他"] | None = None
    status: Literal["observing", "active", "solved"] | None = None
    gap_type: Literal["看不懂", "不会用", "说错写错", "听不出", "分不清"] | None = None
    skills: list[Literal["读", "听", "说", "写"]] | None = None
    category: Literal["单词", "表达", "语法", "发音", "听力", "语用"] | None = None
    label: Literal["不懂", "说不出", "说错", "不地道", "分不清"] | None = None


class MemoryIn(BaseModel):
    content: str


class UnitPatch(BaseModel):
    display: str | None = None
    sense: str | None = None
    note: str | None = None
    ignored: bool | None = None
    not_duplicate: bool = False


class UnitMerge(BaseModel):
    into: int


class SelfReviewIn(BaseModel):
    result: Literal["remembered", "forgot"]


class DisputeIn(BaseModel):
    verdict: Literal["pass", "partial", "fail"]
    reason: str | None = None


class UploadStartIn(BaseModel):
    filename: str
    size: int


class LinkIn(BaseModel):
    url: str


class MaterialPatch(BaseModel):
    title: str | None = None
    source_note: str | None = None
    link: str | None = None


class TemplateCopy(BaseModel):
    source: str  # 要复制的模板（内置或自己的）
    name: str | None = None


class TemplateUpdate(BaseModel):
    name: str | None = None
    spec: dict | None = None
    note: str | None = None


class TemplateRevise(BaseModel):
    instruction: str
