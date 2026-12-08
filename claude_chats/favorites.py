import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

from .matching import count_matches, find_matches, is_blank_query, make_haystack
from .transcript import Block

FILE_VERSION = 1
FAVORITES_ID = "__favoritas__"
FAVORITES_TITLE = "★ Favoritas"


def _valid(favorite) -> bool:
    return (isinstance(favorite, dict) and isinstance(favorite.get("id"), str)
            and isinstance(favorite.get("text", ""), str))


class FavoriteStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def all(self) -> list[dict]:
        with self._lock:
            return self._read()

    def ids(self) -> list[str]:
        return [f["id"] for f in self.all()]

    def add(self, favorite: dict) -> dict:
        with self._lock:
            favorites = self._read()
            existing = next((f for f in favorites if f["id"] == favorite["id"]), None)
            if existing is not None:
                return existing
            favorites.append(favorite)
            self._write(favorites)
            return favorite

    def remove(self, favorite_id: str) -> bool:
        with self._lock:
            favorites = self._read()
            kept = [f for f in favorites if f["id"] != favorite_id]
            if len(kept) == len(favorites):
                return False
            self._write(kept)
            return True

    def _read(self) -> list[dict]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return []
        except OSError as error:
            print(f"claude-chats: não consegui ler {self.path}: {error}", file=sys.stderr)
            return []
        try:
            favorites = json.loads(raw.decode("utf-8-sig"))["favorites"]
            if not isinstance(favorites, list) or not all(_valid(f) for f in favorites):
                raise ValueError
            return favorites
        except (ValueError, KeyError, TypeError):
            self._set_aside()
            return []

    def _set_aside(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = self.path.with_name(f"{self.path.stem}.corrupt-{stamp}.json")
        counter = 1
        while target.exists():
            target = self.path.with_name(f"{self.path.stem}.corrupt-{stamp}-{counter}.json")
            counter += 1
        os.replace(self.path, target)
        print(f"claude-chats: {self.path} estava ilegível e foi guardado como {target.name}", file=sys.stderr)

    def _write(self, favorites: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        data = {"version": FILE_VERSION, "favorites": favorites}
        try:
            content = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        except UnicodeEncodeError:
            content = json.dumps(data, indent=2).encode("utf-8")
        tmp.write_bytes(content)
        os.replace(tmp, self.path)


def _epoch(stamp) -> float:
    try:
        return datetime.fromisoformat(stamp).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _latest(favorites: list[dict]) -> float:
    return max((_epoch(f.get("favorited_at")) for f in favorites), default=0.0)


def _matches(favorites: list[dict], query: str) -> list[list[list[int]]]:
    if is_blank_query(query):
        return [[] for _ in favorites]
    return [[list(m) for m in find_matches(f.get("text", ""), query)] for f in favorites]


def _hits(matches: list[list[list[int]]], query: str) -> int | None:
    return None if is_blank_query(query) else sum(len(m) for m in matches)


def _block(favorite: dict, matches: list[list[int]]) -> dict:
    block = Block(str(favorite.get("kind", "assistant")), str(favorite.get("label", "")), str(favorite.get("text", "")),
                  favorite.get("timestamp"), uid=favorite.get("uid"))
    return {
        "kind": block.kind, "label": block.label, "text": block.text, "timestamp": block.timestamp,
        "group": None, "collapsed": block.collapsed, "markdown": bool(favorite.get("markdown")),
        "matches": matches, "uid": block.uid,
        "source": {
            "session_id": favorite.get("session_id"),
            "session_title": favorite.get("session_title"),
            "project_label": favorite.get("project_label"),
        },
    }


def favorites_entry(store: FavoriteStore, query: str) -> dict | None:
    favorites = store.all()
    hits = None
    if not is_blank_query(query):
        hits = count_matches(make_haystack(f.get("text", "") for f in favorites), query)
        if hits == 0:
            return None
    return {
        "id": FAVORITES_ID, "project": "", "project_label": "", "title": FAVORITES_TITLE,
        "mtime": _latest(favorites), "hits": hits, "count": len(favorites),
    }


def favorites_session(store: FavoriteStore, query: str) -> dict:
    favorites = store.all()
    matches = _matches(favorites, query)
    return {
        "id": FAVORITES_ID, "title": FAVORITES_TITLE, "project_label": "", "mtime": _latest(favorites),
        "hits": _hits(matches, query), "blocks": [_block(f, m) for f, m in zip(favorites, matches)],
    }


def favorites_matches(store: FavoriteStore, query: str) -> dict:
    matches = _matches(store.all(), query)
    return {"id": FAVORITES_ID, "hits": _hits(matches, query), "matches": matches}
