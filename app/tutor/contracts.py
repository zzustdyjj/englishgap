from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class RequestContext:
    turn_id: str
    user_text: str
    source_message_id: int | None
    conversation_id: int
    call_id: str | None
    device_id: str
    study_id: str | None
    now: datetime
    timezone: str = 'Asia/Shanghai'

    def __post_init__(self):
        if not self.turn_id or not self.device_id or self.conversation_id <= 0:
            raise ValueError('Missing request identity')
        if self.now.tzinfo is None:
            raise ValueError('Request clock must include timezone')
        ZoneInfo(self.timezone)

    def scope_key(self, scope: str) -> str:
        if scope == 'turn':
            return self.turn_id
        if scope == 'call' and self.call_id:
            return f'{self.device_id}:{self.call_id}'
        if scope == 'day':
            return self.now.astimezone(ZoneInfo(self.timezone)).date().isoformat()
        if scope == 'persistent':
            return '*'
        raise ValueError('Invalid or unavailable preference scope')
