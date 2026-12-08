import json
import stat
import threading
from collections import OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path

from .matching import count_matches, find_matches, is_blank_query, make_haystack
from .transcript import Block, Transcript, parse_transcript

TRANSCRIPT_CACHE_SIZE = 4

StatKey = tuple[int, int]


@dataclass(frozen=True)
class ProjectInfo:
    key: str
    label: str
    sessions: int


@dataclass(frozen=True)
class SessionInfo:
    id: str
    project: str
    project_label: str
    title: str
    mtime: float
    hits: int | None


@dataclass(frozen=True)
class _FileIndex:
    title: str | None
    cwd: str | None
    haystack: bytes


@dataclass(frozen=True)
class _SessionFile:
    id: str
    project: str
    path: Path
    mtime: float


def _stat_key(path: Path) -> StatKey | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _subagent_group(path: Path) -> str:
    try:
        meta = json.loads(path.with_name(path.stem + ".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = None
    parts = []
    if isinstance(meta, dict):
        parts = [str(meta[k]) for k in ("agentType", "description") if meta.get(k)]
    return "Subagente · " + " · ".join(parts or [path.stem])


class Library:
    def __init__(self, projects_dir: Path, home: Path):
        self.projects_dir = projects_dir
        self.home = str(home).rstrip("/")
        self._lock = threading.Lock()
        self._index_lock = threading.Lock()
        self._index: dict[Path, tuple[StatKey, _FileIndex]] = {}
        self._transcripts: OrderedDict[tuple[Path, StatKey], Transcript] = OrderedDict()

    def projects(self) -> list[ProjectInfo]:
        files = self._scan()
        labels = self._project_labels(files)
        counts: dict[str, int] = {}
        for f in files:
            counts[f.project] = counts.get(f.project, 0) + 1
        projects = [ProjectInfo(key, labels[key], n) for key, n in counts.items()]
        return sorted(projects, key=lambda p: (p.label, p.key))

    def sessions(self, project: str | None = None, query: str = "") -> list[SessionInfo]:
        files = self._scan()
        labels = self._project_labels(files)
        searching = not is_blank_query(query)
        result = []
        for f in files:
            if project and f.project != project:
                continue
            index = self._file_index(f.path)
            if index is None:
                continue
            hits = None
            if searching:
                hits = count_matches(index.haystack, query)
                for path, _ in self._subagents(f.path):
                    sub = self._file_index(path)
                    hits += count_matches(sub.haystack, query) if sub else 0
                if hits == 0:
                    continue
            title = index.title or f.path.stem
            result.append(SessionInfo(f.id, f.project, labels[f.project], title, f.mtime, hits))
        return result

    def session(self, session_id: str, query: str = "") -> dict | None:
        files = self._scan()
        loaded = self._load_session(files, session_id)
        if loaded is None:
            return None
        found, transcript, blocks = loaded
        matches = self._block_matches(blocks, query)
        payload = [{
            "kind": b.kind, "label": b.label, "text": b.text, "timestamp": b.timestamp,
            "group": b.group, "collapsed": b.collapsed, "markdown": b.markdown, "matches": m,
            "uid": b.uid,
        } for b, m in zip(blocks, matches)]
        return {
            "id": found.id,
            "title": transcript.title or found.path.stem,
            "project_label": self._project_labels(files)[found.project],
            "mtime": found.mtime,
            "hits": self._hits(matches, query),
            "blocks": payload,
        }

    def matches(self, session_id: str, query: str = "") -> dict | None:
        loaded = self._load_session(self._scan(), session_id)
        if loaded is None:
            return None
        found, _, blocks = loaded
        matches = self._block_matches(blocks, query)
        return {"id": found.id, "hits": self._hits(matches, query), "matches": matches}

    def favorite_from(self, session_id: str, uid: str, now: str) -> dict | None:
        files = self._scan()
        loaded = self._load_session(files, session_id)
        if loaded is None:
            return None
        found, transcript, blocks = loaded
        block = next((b for b in blocks if b.uid and b.uid == uid), None)
        if block is None:
            return None
        return {
            "id": f"{found.id}/{uid}", "session_id": found.id, "uid": uid,
            "session_title": transcript.title or found.path.stem,
            "project_label": self._project_labels(files)[found.project],
            "kind": block.kind, "label": block.label, "text": block.text, "markdown": block.markdown,
            "timestamp": block.timestamp, "favorited_at": now,
        }

    def _load_session(self, files: list[_SessionFile], session_id: str):
        found = next((f for f in files if f.id == session_id), None)
        if found is None:
            return None
        transcript = self._transcript(found.path)
        if transcript is None:
            return None
        blocks: list[Block] = list(transcript.blocks)
        for path, group in self._subagents(found.path):
            sub = self._transcript(path)
            if sub:
                blocks.extend(replace(b, group=group, uid=b.uid and f"{path.stem}:{b.uid}") for b in sub.blocks)
        return found, transcript, blocks

    @staticmethod
    def _block_matches(blocks: list[Block], query: str) -> list[list[list[int]]]:
        if is_blank_query(query):
            return [[] for _ in blocks]
        return [[list(m) for m in find_matches(b.text, query)] for b in blocks]

    @staticmethod
    def _hits(matches: list[list[list[int]]], query: str) -> int | None:
        return None if is_blank_query(query) else sum(len(m) for m in matches)

    def warm(self) -> None:
        for f in self._scan():
            self._file_index(f.path)
            for path, _ in self._subagents(f.path):
                self._file_index(path)

    def _scan(self) -> list[_SessionFile]:
        files = []
        for path in self.projects_dir.glob("*/*.jsonl"):
            try:
                st = path.stat()
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            project = path.parent.name
            files.append(_SessionFile(f"{project}/{path.stem}", project, path, st.st_mtime))
        files.sort(key=lambda f: (-f.mtime, f.id))
        return files

    def _subagents(self, session_path: Path) -> list[tuple[Path, str]]:
        folder = session_path.parent / session_path.stem / "subagents"
        found = []
        for path in folder.glob("agent-*.jsonl"):
            key = _stat_key(path)
            if key is not None:
                found.append((key[0], path.name, path))
        return [(path, _subagent_group(path)) for _, _, path in sorted(found)]

    def _project_labels(self, files: list[_SessionFile]) -> dict[str, str]:
        labels: dict[str, str] = {}
        for f in files:
            if f.project in labels:
                continue
            index = self._file_index(f.path)
            if index and index.cwd:
                labels[f.project] = self._shorten(index.cwd)
        for f in files:
            labels.setdefault(f.project, f.project)
        return labels

    def _shorten(self, cwd: str) -> str:
        if cwd == self.home or cwd.startswith(self.home + "/"):
            return "~" + cwd[len(self.home):]
        return cwd

    def _transcript(self, path: Path) -> Transcript | None:
        key = _stat_key(path)
        if key is None:
            return None
        with self._lock:
            cached = self._transcripts.get((path, key))
            if cached is not None:
                self._transcripts.move_to_end((path, key))
                return cached
        try:
            transcript = parse_transcript(path)
        except OSError:
            return None
        with self._lock:
            self._transcripts[(path, key)] = transcript
            while len(self._transcripts) > TRANSCRIPT_CACHE_SIZE:
                self._transcripts.popitem(last=False)
        return transcript

    def _cached_index(self, path: Path, key: StatKey) -> _FileIndex | None:
        with self._lock:
            cached = self._index.get(path)
        return cached[1] if cached is not None and cached[0] == key else None

    def _file_index(self, path: Path) -> _FileIndex | None:
        key = _stat_key(path)
        if key is None:
            return None
        if (index := self._cached_index(path, key)) is not None:
            return index
        with self._index_lock:
            if (index := self._cached_index(path, key)) is not None:
                return index
            transcript = self._transcript(path)
            if transcript is None:
                return None
            index = _FileIndex(transcript.title, transcript.cwd, make_haystack(b.text for b in transcript.blocks))
            with self._lock:
                self._index[path] = (key, index)
        return index
