import json
from dataclasses import dataclass
from pathlib import Path

COLLAPSED_KINDS = frozenset({"thinking", "tool_result", "attachment", "system"})
TOOL_USE_COLLAPSE_AT = 3000
TITLE_LENGTH = 80
ATTACHMENT_TEXT_FIELDS = ("content", "stdout", "text", "prompt", "snippet")
ENVELOPE_KEYS = frozenset({
    "type", "subtype", "uuid", "parentUuid", "logicalParentUuid", "timestamp", "cwd",
    "sessionId", "session_id", "isSidechain", "isMeta", "userType", "entrypoint",
    "version", "gitBranch", "level", "slug", "dataFlowOn",
})


@dataclass
class Block:
    kind: str
    label: str
    text: str
    timestamp: str | None = None
    group: str | None = None
    uid: str | None = None

    @property
    def collapsed(self) -> bool:
        if self.kind in COLLAPSED_KINDS:
            return True
        return self.kind == "tool_use" and len(self.text) > TOOL_USE_COLLAPSE_AT

    @property
    def markdown(self) -> bool:
        return self.kind == "thinking" or (self.kind == "assistant" and self.label == "Claude")


@dataclass
class Transcript:
    title: str | None
    cwd: str | None
    blocks: list[Block]


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _format_input(value) -> str:
    if not isinstance(value, dict) or not value:
        return _dump(value)
    lines = []
    for key, item in value.items():
        if isinstance(item, str):
            lines.append(f"{key}:\n{item}" if "\n" in item else f"{key}: {item}")
        else:
            lines.append(f"{key}: {_dump(item)}")
    return "\n".join(lines)


def _non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


class _Parser:
    def __init__(self):
        self.blocks: list[Block] = []
        self.tool_names: dict[str, str] = {}
        self.custom_title: str | None = None
        self.ai_title: str | None = None
        self.first_prompt: str | None = None
        self.cwd: str | None = None
        self.uuid: str | None = None
        self.position = 0

    def add(self, kind: str, label: str, text, timestamp) -> None:
        if not _non_empty_str(text):
            return
        uid = f"{self.uuid}#{self.position}" if self.uuid else None
        self.position += 1
        self.blocks.append(Block(kind, label, text, timestamp if isinstance(timestamp, str) else None, uid=uid))

    def record(self, record) -> None:
        if not isinstance(record, dict):
            return
        self.uuid = record["uuid"] if isinstance(record.get("uuid"), str) and record["uuid"] else None
        self.position = 0
        if self.cwd is None and isinstance(record.get("cwd"), str):
            self.cwd = record["cwd"]
        kind = record.get("type")
        if kind == "custom-title" and _non_empty_str(record.get("customTitle")):
            self.custom_title = record["customTitle"]
        elif kind == "ai-title" and _non_empty_str(record.get("aiTitle")):
            self.ai_title = record["aiTitle"]
        elif kind == "user":
            self.user(record)
        elif kind == "assistant":
            self.assistant(record)
        elif kind == "attachment":
            self.attachment(record)
        elif kind == "system":
            self.system(record)

    def user(self, record: dict) -> None:
        message = record.get("message")
        if not isinstance(message, dict):
            return
        content = message.get("content")
        ts = record.get("timestamp")
        if isinstance(content, str):
            self.remember_prompt(content)
            self.add("user", "Você", content, ts)
            return
        if not isinstance(content, list):
            return
        for item in content:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == "text":
                self.add("user", "Você", item.get("text"), ts)
            elif item_type == "image":
                self.add("user", "Você", "[imagem]", ts)
            elif item_type == "tool_result":
                self.add("tool_result", self.result_label(item), self.result_text(item.get("content")), ts)
            else:
                self.add("user", str(item_type), _dump(item), ts)

    def remember_prompt(self, content: str) -> None:
        if self.first_prompt is not None or content.lstrip().startswith("<"):
            return
        collapsed = " ".join(content.split())
        if collapsed:
            self.first_prompt = collapsed[:TITLE_LENGTH]

    def result_label(self, item: dict) -> str:
        name = self.tool_names.get(item.get("tool_use_id"))
        label = f"Resultado: {name}" if name else "Resultado"
        return label + " (erro)" if item.get("is_error") else label

    @staticmethod
    def result_text(content) -> str:
        if isinstance(content, str):
            return content
        if not isinstance(content, list):
            return ""
        parts = []
        for part in content:
            part_type = part.get("type") if isinstance(part, dict) else None
            if part_type == "text":
                parts.append(str(part.get("text", "")))
            elif part_type == "image":
                parts.append("[imagem]")
            else:
                parts.append(json.dumps(part, ensure_ascii=False))
        return "\n".join(parts)

    def assistant(self, record: dict) -> None:
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        ts = record.get("timestamp")
        if isinstance(content, str):
            self.add("assistant", "Claude", content, ts)
            return
        if not isinstance(content, list):
            return
        for item in content:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == "text":
                self.add("assistant", "Claude", item.get("text"), ts)
            elif item_type == "thinking":
                self.add("thinking", "Raciocínio", item.get("thinking"), ts)
            elif item_type == "tool_use":
                name = str(item.get("name", "ferramenta"))
                if isinstance(item.get("id"), str):
                    self.tool_names[item["id"]] = name
                self.add("tool_use", name, _format_input(item.get("input")), ts)
            else:
                self.add("assistant", str(item_type), _dump(item), ts)

    def attachment(self, record: dict) -> None:
        attachment = record.get("attachment")
        if not isinstance(attachment, dict):
            return
        label = str(attachment.get("type", "attachment"))
        if attachment.get("hookName"):
            label += f" · {attachment['hookName']}"
        text = next((attachment[k] for k in ATTACHMENT_TEXT_FIELDS if _non_empty_str(attachment.get(k))), None)
        if text is None:
            text = _dump({k: v for k, v in attachment.items() if k != "type"})
        self.add("attachment", label, text, record.get("timestamp"))

    def system(self, record: dict) -> None:
        content = record.get("content")
        if not _non_empty_str(content):
            content = _dump({k: v for k, v in record.items() if k not in ENVELOPE_KEYS})
        self.add("system", str(record.get("subtype") or "system"), content, record.get("timestamp"))

    def result(self) -> Transcript:
        title = self.custom_title or self.ai_title or self.first_prompt
        return Transcript(title=title, cwd=self.cwd, blocks=self.blocks)


def parse_transcript(path: Path) -> Transcript:
    parser = _Parser()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            parser.record(record)
    return parser.result()
