"""Ordered acoustic segments assembled before persistence, correction or reply."""
from dataclasses import dataclass,field
import re
import time


@dataclass
class Segment:
    item: str
    start: int
    stopped: float | None = None
    end: int | None = None
    text: str | None = None
    failed: bool = False


@dataclass
class Utterance:
    parts: list[Segment] = field(default_factory=list)
    sealed: bool = False

    def start(self,item,start):
        part=Segment(item,start);self.parts.append(part);return part

    @property
    def ready(self):
        return bool(self.parts) and all(p.text is not None for p in self.parts)

    @property
    def text(self):
        result=''
        for part in self.parts:
            value=(part.text or '').strip()
            if not value:continue
            if result:
                # Remove artificial full stops only at a clearly open boundary.
                # Keep complete sentences in the same message punctuated.
                open_end=re.search(r'\b(?:enjoy|enjoying|enjoyed|to|and|because|if|the|a|an|with|for|of|my|your|his|her|our|their|is|are|was|were)\s*[.。]$|(?:因为|然后|我想说)[。.]$',result,re.I)
                if open_end:
                    result=result.rstrip('.。')
                    if re.match(r'^(The|A|An|And|Or|But)\b',value):value=value[0].lower()+value[1:]
                result+=' '
            result+=value
        return result

    @property
    def grace(self):
        text=re.sub(r'[\s.!?。！？]+$','',self.text.lower())
        return .4 if len(self.parts)==1 and text in {'yes','no','okay','ok','谢谢','好的','你继续','继续','go on'} else 2.4

    def resumable(self,now=None):
        now=time.monotonic() if now is None else now
        return (not self.sealed and bool(self.parts) and len(self.parts)<24
                and self.parts[-1].stopped is not None
                and now-self.parts[-1].stopped<=self.grace)

    def due(self,now=None):
        now=time.monotonic() if now is None else now
        return (not self.sealed and self.ready and self.parts[-1].stopped is not None
                and now-self.parts[-1].stopped>=self.grace)
