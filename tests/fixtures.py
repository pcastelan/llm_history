import json
import os
from pathlib import Path


def write_jsonl(path: Path, records: list[dict], tail: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    path.write_text(lines + tail, encoding="utf-8")


def _user(content: str, **extra) -> dict:
    return {"type": "user", **extra, "message": {"role": "user", "content": content}}


def _assistant(text: str, **extra) -> dict:
    return {"type": "assistant", **extra,
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


def _touch(path: Path, mtime: float) -> None:
    os.utime(path, (mtime, mtime))


def make_projects_dir(root: Path) -> Path:
    projects = root / "projects"
    alpha = projects / "-home-u-www-alpha"
    s1 = alpha / "s1.jsonl"
    write_jsonl(s1, [
        {"type": "custom-title", "customTitle": "Sessão alpha"},
        _user("Pergunta sobre Laravel", uuid="u1", cwd="/home/u/www/alpha", timestamp="2026-11-01T10:00:00Z"),
        _assistant("Resposta 🤖 LARAVEL", uuid="a1", timestamp="2026-11-01T10:00:05Z"),
        {"type": "api-request-blob", "message": {"role": "user", "content": "laravel laravel"}},
    ], tail='{"type":"user","message":{"content":"laravel')
    subagents = alpha / "s1" / "subagents"
    write_jsonl(subagents / "agent-abc.jsonl", [_user("subagente laravel", uuid="sa1", isSidechain=True)])
    (subagents / "agent-abc.meta.json").write_text(
        '{"agentType":"Explore","description":"procura coisas"}', encoding="utf-8")
    write_jsonl(subagents / "agent-def.jsonl", [_user("sem meta", uuid="sd1", isSidechain=True)])
    s3 = alpha / "s3.jsonl"
    write_jsonl(s3, [
        {"type": "ai-title", "aiTitle": "Outra alpha"},
        _user("nada aqui <img src=x onerror=\"document.title='xss'\">", uuid="u3", cwd="/home/u/www/alpha"),
    ])
    s2 = projects / "-home-u-www-beta" / "s2.jsonl"
    write_jsonl(s2, [_user("beta laravel", uuid="u2", cwd="/opt/beta")])
    s4 = projects / "-home-u-www-gamma" / "s4.jsonl"
    write_jsonl(s4, [_assistant("só resposta", uuid="a4")])
    (projects / "-tmp-empty-xyz").mkdir()
    for path, mtime in [(s1, 1000), (subagents / "agent-abc.jsonl", 100),
                        (subagents / "agent-def.jsonl", 200), (s3, 2000), (s2, 3000), (s4, 500)]:
        _touch(path, mtime)
    return projects
