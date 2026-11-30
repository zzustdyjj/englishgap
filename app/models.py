"""数据模型。

原始对话保留；用户移入垃圾箱的消息可在七天内恢复。
从对话中提炼出三层：语言单元 Unit（判重主键）→ GAP（具体问题、复习卡片）→ 遭遇 Encounter（一次发生）。
"""

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), default="新对话")
    # 对话现在用什么方式：chat 打字/语音输入 | voice 语音对话（回复会被读出来）
    # 旧数据里还有 screenshot / text，按 chat 处理
    source: Mapped[str] = mapped_column(String(20), default="chat")
    auto_titled: Mapped[bool] = mapped_column(default=False)  # 标题已由 AI 起好
    # 旧版“围绕一份资料的对话”；现在资料以 role="material" 的消息附在对话里，可以有多份
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"))
    # 一天一个会话：这一天的日期（如 2026-10-14，以凌晨 4 点为界）；旧的普通对话为空
    day: Mapped[str | None] = mapped_column(String(10), index=True)
    # 从 GAP 库「继续聊」开的会话：围绕哪个 GAP（整段对话 Iris 都知道）
    gap_id: Mapped[int | None] = mapped_column()
    # 功能栏历史里显示的短名（不超过 10 个字）：AI 按内容概括；用户改过名就是那个名字，short_title_n 记成很大不再改
    short_title: Mapped[str | None] = mapped_column(String(40))
    short_title_n: Mapped[int] = mapped_column(default=0, server_default="0")  # 起名时有几句用户的话
    # 结束后的整理：""（没在整理）| running | failed；失败原因放 organize_error
    organize_status: Mapped[str] = mapped_column(String(20), default="", server_default="")
    organize_error: Mapped[str | None] = mapped_column(Text)
    organized_at: Mapped[datetime | None] = mapped_column()
    # 一天聊得太长时，较早的部分压缩成摘要：summary 覆盖到 summary_upto 这条消息（含）
    summary: Mapped[str | None] = mapped_column(Text)
    summary_upto: Mapped[int | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", order_by="Message.id", cascade="all, delete-orphan",
        primaryjoin="and_(Conversation.id == Message.conversation_id, Message.deleted_at.is_(None))"
    )


class RecordBatch(Base):
    """用户点一次“记录”产生一批，覆盖上次记录之后的所有消息。"""

    __tablename__ = "record_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"))
    # 本次记录的结果（显示在对话里的记录卡片）
    results: Mapped[list | None] = mapped_column(JSON)
    # 本次记录之前、被本次碰到的已有 GAP 的复习进度：{gap_id: 快照}，用于“撤销本次记录”
    before: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"))
    role: Mapped[str] = mapped_column(String(20))  # user | assistant | material（附上了一份资料，text 为当时的标题）
    text: Mapped[str] = mapped_column(Text, default="")
    deleted_at: Mapped[datetime | None] = mapped_column(default=None)
    revision: Mapped[int] = mapped_column(default=0, server_default='0')
    image_path: Mapped[str | None] = mapped_column(String(300))  # 相对 UPLOAD_DIR；一次发了几张截图时是第一张
    more_images: Mapped[list | None] = mapped_column(JSON)  # 同一条消息里的第 2、3 张截图（相对 UPLOAD_DIR）
    audio_path: Mapped[str | None] = mapped_column(String(300))  # 用户录音或 AI 语音，相对 UPLOAD_DIR
    record_batch_id: Mapped[int | None] = mapped_column(ForeignKey("record_batches.id"))
    misheard: Mapped[bool] = mapped_column(default=False)  # 用户在这条 AI 语音上点了“没听懂”
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"))  # role="material" 时附上的资料
    material_mode: Mapped[str | None] = mapped_column(String(10))  # 附资料时选的用法：ask 我来问 | discuss 陪我聊 | listen 精听
    # 标在用户原句上的改正：{"edits": [{"type": "error|style", "start", "end", "original", "replacement"}]}；
    # None 表示没检查（纯中文或还没出结果）
    correction: Mapped[dict | None] = mapped_column(JSON)
    learning_note: Mapped[dict | None] = mapped_column(JSON)  # display-only native reply supplement + source fingerprints
    image_text: Mapped[str | None] = mapped_column(Text)  # 图片里抄下的文字：整理模型只读文字时用
    material_refs: Mapped[list | None] = mapped_column(JSON)  # 这句 @ 了哪些资料（资料 id，按顺序）
    kind: Mapped[str | None] = mapped_column(String(10))  # welcome：隔了一阵回到 app 时 Iris 打的招呼

    @property
    def images(self) -> list[str]:
        """这条消息的所有截图，按发的顺序。"""
        return ([self.image_path] if self.image_path else []) + list(self.more_images or [])
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    material: Mapped["Material | None"] = relationship()


class Unit(Base):
    """语言单元：被学习的东西本身，也是判重的主键。"""

    __tablename__ = "units"

    id: Mapped[int] = mapped_column(primary_key=True)
    # word 单词 | chunk 词块 | expression 整句表达 | grammar 语法/用法点 | pronunciation 发音点
    unit_type: Mapped[str] = mapped_column(String(20))
    # 规范键：单词 "normal#师范"；词块 "split the bill"；语法 "语法:动词+to do"；发音 "发音:/t/#split"
    key: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    display: Mapped[str] = mapped_column(String(300))  # 展示用的英文原文
    sense: Mapped[str | None] = mapped_column(String(100))  # 义项，如“师范”
    note: Mapped[str] = mapped_column(Text, default="")  # 关于这个单元的通用说明
    # AI 补充的拓展笔记（搭配、例句、易混词……）：每晚整理时按类别补上，不算用户遇到过
    extra: Mapped[str] = mapped_column(Text, default="", server_default="")
    # 新建时发现和某个已有单元很像，留给用户确认是否合并
    possible_dup_of: Mapped[int | None] = mapped_column(ForeignKey("units.id"))
    # 用户点了“忽略”：以后弱证据不再记录；强证据（明确用错、明确提问）照常记
    ignored: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)

    gaps: Mapped[list["Gap"]] = relationship(back_populates="unit", order_by="Gap.id")
    aliases: Mapped[list["UnitAlias"]] = relationship(back_populates="unit", cascade="all, delete-orphan")
    ai_values: Mapped[list["AIFieldValue"]] = relationship(cascade="all, delete-orphan")


class UnitAlias(Base):
    """单元的旧键：合并或改名后保留，模型以后再给出旧键时仍归到这个单元。"""

    __tablename__ = "unit_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)

    unit: Mapped[Unit] = relationship(back_populates="aliases")


class Gap(Base):
    """用户在某个单元上暴露的一个具体问题；也是复习卡片的单位。"""

    __tablename__ = "gaps"

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    # 看不懂 | 不会用 | 说错写错 | 听不出 | 分不清
    gap_type: Mapped[str] = mapped_column(String(20))
    # 新分类（见 taxonomy.py）：类别 单词/表达/语法/发音/听力/语用；标签 不懂/说不出/说错/不地道/分不清
    category: Mapped[str] = mapped_column(String(10), default="", server_default="")
    label: Mapped[str] = mapped_column(String(10), default="", server_default="")
    skills: Mapped[list] = mapped_column(JSON, default=list)  # 读/听/说/写，第一项为主类别
    recall_question: Mapped[str] = mapped_column(Text, default="")  # 复习卡片正面的回忆问题
    answer: Mapped[str] = mapped_column(Text, default="")  # 卡片背面：弄清楚的核心结论
    # observing 观察中（不进复习）| active 学习中 | solved 已解决
    status: Mapped[str] = mapped_column(String(20), default="observing")
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)
    last_reviewed_at: Mapped[datetime | None] = mapped_column()
    review_count: Mapped[int] = mapped_column(default=0)
    # 间隔复习：step 为下次答对时要用的间隔档位；due_at 为到期时间（空 = 立即到期）；streak 为连续答对次数
    step: Mapped[int] = mapped_column(default=0)
    due_at: Mapped[datetime | None] = mapped_column()
    streak: Mapped[int] = mapped_column(default=0)
    # 记忆模型（见 memory_model.py）：稳定度 S（天）、难度 D（1～10）、上次想起来的时间、答错次数、
    # 在对话里自己用对过的日子（用于判断“已解决”）
    stability: Mapped[float | None] = mapped_column()
    difficulty: Mapped[float] = mapped_column(default=5.0, server_default="5.0")
    last_recall_at: Mapped[datetime | None] = mapped_column()
    lapses: Mapped[int] = mapped_column(default=0, server_default="0")
    used_days: Mapped[list | None] = mapped_column(JSON, default=list)

    unit: Mapped[Unit] = relationship(back_populates="gaps")
    encounters: Mapped[list["Encounter"]] = relationship(
        back_populates="gap", order_by="Encounter.id", cascade="all, delete-orphan"
    )
    reviews: Mapped[list["ReviewAttempt"]] = relationship(
        back_populates="gap", order_by="ReviewAttempt.id", cascade="all, delete-orphan"
    )
    card: Mapped["GapCard | None"] = relationship(back_populates="gap", cascade="all, delete-orphan")


class GapCard(Base):
    """GAP 卡片的展示字段与原始对话引用。"""

    __tablename__ = "gap_cards"
    gap_id: Mapped[int] = mapped_column(ForeignKey("gaps.id", ondelete="CASCADE"), primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    title_override: Mapped[str | None] = mapped_column(Text)
    content_override: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(50), default="", server_default="")
    subtype: Mapped[str] = mapped_column(String(100), default="", server_default="")
    sources: Mapped[list[dict]] = mapped_column(JSON, default=list)  # message_id, revision
    answer_refs: Mapped[list[dict]] = mapped_column(JSON, default=list)  # message_id, revision, paragraphs
    # Nightly v3 cards (gap_episode_import): leaf path on the GAP tree, direction, role in the episode
    # (main / side / error) and the episode {day, index, intent, fix}. Empty on older cards.
    leaf: Mapped[str] = mapped_column(String(200), default="", server_default="")
    direction: Mapped[str] = mapped_column(String(10), default="", server_default="")
    role: Mapped[str] = mapped_column(String(10), default="", server_default="")
    episode: Mapped[dict | None] = mapped_column(JSON)

    gap: Mapped[Gap] = relationship(back_populates="card")


class ReviewLog(Base):
    """One row per review in the review page (2026-11-23 scheduler): what was shown, the outcome and the
    interval. Kept so a trained scheduler (FSRS-style) can replace the fixed ladder later."""

    __tablename__ = "review_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    gap_id: Mapped[int] = mapped_column(index=True)
    at: Mapped[datetime] = mapped_column(default=datetime.now)
    kind: Mapped[str] = mapped_column(String(10))  # new | review | again (a same-day repeat) | known (marked as known)
    rating: Mapped[str] = mapped_column(String(10))  # ok | again | grad
    level_before: Mapped[int | None] = mapped_column(default=None)
    level_after: Mapped[int | None] = mapped_column(default=None)
    elapsed_days: Mapped[int | None] = mapped_column(default=None)  # days since the previous review of this card
    due_after: Mapped[str | None] = mapped_column(String(10), default=None)


class ReviewProgress(Base):
    """Date-grouped review progress (static/core/review-engine.js state), one row per account database,
    so every device continues the same batch."""

    __tablename__ = "review_progress"
    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)


class Encounter(Base):
    """遭遇：一次具体发生。"""

    __tablename__ = "encounters"
    source_records: Mapped[dict | None] = mapped_column(JSON)

    id: Mapped[int] = mapped_column(primary_key=True)
    gap_id: Mapped[int] = mapped_column(ForeignKey("gaps.id"), index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"))
    record_batch_id: Mapped[int | None] = mapped_column(ForeignKey("record_batches.id"))
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"))  # 来自哪份资料
    material_seg: Mapped[int | None] = mapped_column()  # 原句在资料的第几段
    strength: Mapped[str] = mapped_column(String(10), default="strong")  # strong 强证据 | weak 弱证据
    evidence_kind: Mapped[str] = mapped_column(String(30), default="")  # 提问 / 追问 / 首次出错 / 笔误 …
    scene: Mapped[str] = mapped_column(Text, default="")  # 情景
    source_text: Mapped[str | None] = mapped_column(Text)  # 原句（截图里的、AI 说的）
    question: Mapped[str] = mapped_column(Text, default="")  # 当时卡在哪里；不会表达时为“想表达：…”
    # 尝试记录：[{"text": 用户原话, "errors": [{"point": 语法点, "note": 说明}]}]
    attempts: Mapped[list] = mapped_column(JSON, default=list)
    clarified: Mapped[str] = mapped_column(Text, default="")  # 这次弄清楚了什么
    level: Mapped[str] = mapped_column(String(20), default="已解释")  # 已解释 / 提示下复述 / 独立说出 / 新场景用对
    image_path: Mapped[str | None] = mapped_column(String(300))
    audio_path: Mapped[str | None] = mapped_column(String(300))
    clip_path: Mapped[str | None] = mapped_column(String(300))  # 从音频资料里截下的原声片段
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    gap: Mapped[Gap] = relationship(back_populates="encounters")
    material: Mapped["Material | None"] = relationship()


class ReviewAttempt(Base):
    """一次复习作答：自评，或打字/语音作答后由 AI 判卷。"""

    __tablename__ = "review_attempts"
    source_message_id: Mapped[int | None] = mapped_column(index=True)

    id: Mapped[int] = mapped_column(primary_key=True)
    gap_id: Mapped[int] = mapped_column(ForeignKey("gaps.id"), index=True)
    mode: Mapped[str] = mapped_column(String(10))  # self 自评 | text 打字 | voice 语音 | manual 手动标记 | chat 对话中用到
    answer_text: Mapped[str | None] = mapped_column(Text)  # 打字内容，或语音转写（保留原话错误）
    audio_path: Mapped[str | None] = mapped_column(String(300))
    # pass 通过 | partial 基本通过 | fail 未通过 | solved 手动标记已解决 | used 对话中用对了但还没到期（只记一笔，不改进度）
    verdict: Mapped[str] = mapped_column(String(10))
    ai_verdict: Mapped[str | None] = mapped_column(String(10))  # AI 原始判定（被用户纠正时与 verdict 不同）
    # AI 反馈：{"comment", "corrected", "natural", "issues": [{"point", "text", "note"}]}
    feedback: Mapped[dict | None] = mapped_column(JSON)
    disputed: Mapped[bool] = mapped_column(default=False)  # 用户点了“AI 判错了”
    dispute_reason: Mapped[str | None] = mapped_column(Text)
    dispute_reviewed: Mapped[bool] = mapped_column(default=False)  # 开发者是否已审核这条争议
    # 作答前的复习进度快照，用于“AI 判错了”时按新判定重新计算
    before: Mapped[dict | None] = mapped_column(JSON)
    # 对话中顺带复习（mode="chat"）：来自哪次记录、哪段对话；撤销那次记录时一起删
    record_batch_id: Mapped[int | None] = mapped_column()
    conversation_id: Mapped[int | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    gap: Mapped[Gap] = relationship(back_populates="reviews")


class Template(Base):
    """用户自己的导出模板（内置模板写在代码里，只读）。spec 的格式见 templating.py。"""

    __tablename__ = "templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    spec: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)

    versions: Mapped[list["TemplateVersion"]] = relationship(
        back_populates="template", order_by="TemplateVersion.id", cascade="all, delete-orphan"
    )


class TemplateVersion(Base):
    """模板的每一次修改都存一版，可以退回。"""

    __tablename__ = "template_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("templates.id"), index=True)
    spec: Mapped[dict] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text, default="")  # 这一版改了什么
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    template: Mapped[Template] = relationship(back_populates="versions")


class AIFieldValue(Base):
    """模板里“AI 补全”块的结果：同一单元、同一要求只生成一次。"""

    __tablename__ = "ai_field_values"

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    field_key: Mapped[str] = mapped_column(String(32), index=True)  # 要求文字的摘要
    prompt: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


class Material(Base):
    """用户自己提供的学习资料（课程文稿、字幕或录音），AI 先备课，对话围绕它进行。"""

    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    source_note: Mapped[str] = mapped_column(Text, default="")  # 来源说明：博主、第几期
    link: Mapped[str] = mapped_column(Text, default="")  # 原视频链接：贴链接加的资料由系统下载音频，其余只用来回去重看
    kind: Mapped[str] = mapped_column(String(20))  # text 粘贴文字 | subtitle 字幕/文本文件 | pdf | word | audio 音频或录屏 | image 图片
    # 分段：[{"t": 开始秒数或 None, "text": 文字}]；PDF 的段另带 "page": 页码，图片的段另带 "img": 第几张
    segments: Mapped[list] = mapped_column(JSON, default=list)
    # 备课笔记：{"summary", "sections": [{"pos", "title"}], "expressions": [{"text", "meaning", "quote", "pos"}]}
    notes: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="preparing")  # transcribing | preparing | ready | failed
    progress: Mapped[dict | None] = mapped_column(JSON)  # 转写进度 {"done", "total"}
    error: Mapped[str | None] = mapped_column(Text)
    audio_chunks: Mapped[list | None] = mapped_column(JSON)  # 上传的音频分段文件（相对 UPLOAD_DIR），即保留的原音频
    images: Mapped[list | None] = mapped_column(JSON)  # 图片资料的原图（相对 UPLOAD_DIR），按顺序
    word_times: Mapped[dict | None] = mapped_column(JSON)  # 截原声用的词级时间：{"分段序号": [{"w", "b", "e"}]}
    # 精听用：整段音频和按句切好的原文（每个词带时间）。贴视频链接加的资料才有
    # {"audio": 文件名, "duration": 秒, "sentences": [{"i", "s", "e", "text", "w": [[开始, 结束, 词], ...]}]}
    listen: Mapped[dict | None] = mapped_column(JSON)
    # 资料页上传的文件（2026-11-30 起）：原文件名、估算长度；超过 5 万 token 切成几份，同组共用 group_key
    filename: Mapped[str | None] = mapped_column(String(255))
    tokens: Mapped[int | None] = mapped_column()
    group_key: Mapped[str | None] = mapped_column(String(40))
    part_no: Mapped[int | None] = mapped_column()
    part_total: Mapped[int | None] = mapped_column()
    part_label: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)


class AuthSession(Base):
    """一次登录（访问密码）。Cookie 里是随机凭证，这里只存它的哈希；删掉就等于退出登录。"""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    pw_tag: Mapped[str] = mapped_column(String(32))  # 登录时访问密码的指纹：改了密码就失效
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    expires_at: Mapped[datetime] = mapped_column()


class MemoryDoc(Base):
    """长期记忆：agent（Iris 的人设和教学原则）、profile_user（用户自己写的画像）、profile_ai（AI 观察到的画像）。"""

    __tablename__ = "memory_docs"

    key: Mapped[str] = mapped_column(String(20), primary_key=True)
    content: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)


class MemoryVersion(Base):
    """长期记忆的历史版本：每次修改存一版，可以退回。每份最多留 30 版。"""

    __tablename__ = "memory_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(20), index=True)
    content: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(10), default="user")  # user 用户改的 | ai 整理时更新 | restore 退回
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


class ListenLab(Base):
    """听力板块（独立试验）：每份资料一行，存这个用户精听时的标记、热度、讲解缓存和问答。
    {"marks": {句号: {词序号: "miss"|"unknown"}}, "heat": {句号: 次数}, "heat2": {...}, "pass": 1|2,
     "stuck2": [句号], "pos": 秒, "notes": {句号: {词序号: {"sound", "meaning", "phrase"}}},
     "qa": [{"i": 句号或 None, "q", "a", "t"}]}"""

    __tablename__ = "listen_lab"

    material_id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)
