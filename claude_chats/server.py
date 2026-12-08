import ipaddress
import json
import traceback
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .config import Config
from .favorites import FAVORITES_ID, FavoriteStore, favorites_entry, favorites_matches, favorites_session
from .library import Library

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/markdown.js": ("markdown.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
NOT_FOUND = {"error": "não encontrado"}
SESSION_NOT_FOUND = {"error": "sessão não encontrada"}
MAX_BODY = 64 * 1024


def _host_allowed(header: str | None, configured_host: str) -> bool:
    try:
        hostname = urlsplit(f"//{header}").hostname if header else None
    except ValueError:
        return False
    if not hostname:
        return False
    if hostname in ("localhost", configured_host.lower()):
        return True
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return True


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def make_server(config: Config, library: Library, store: FavoriteStore) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.handle_request(self.route_get)

        def do_POST(self):
            self.handle_request(self.route_write, write=True)

        def do_DELETE(self):
            self.handle_request(self.route_write, write=True)

        def handle_request(self, route, write: bool = False) -> None:
            if not _host_allowed(self.headers.get("Host"), config.host):
                self.send_json({"error": "host não permitido"}, 403)
                return
            if write and not self.write_allowed():
                self.send_json({"error": "escrita não permitida"}, 403)
                return
            url = urlsplit(self.path)
            params = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                route(url.path, params)
            except ConnectionError:
                pass
            except Exception:
                traceback.print_exc()
                self.send_json({"error": "erro interno"}, 500)

        def write_allowed(self) -> bool:
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin == f"http://{self.headers.get('Host')}"

        def read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                return None
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return None
            return data if isinstance(data, dict) else None

        def route_get(self, path: str, params: dict[str, str]) -> None:
            query = params.get("q", "")
            session_id = params.get("id", "")
            if path in STATIC_FILES:
                name, content_type = STATIC_FILES[path]
                self.send_body((STATIC_DIR / name).read_bytes(), content_type)
            elif path == "/api/projects":
                self.send_json([asdict(p) for p in library.projects()])
            elif path == "/api/sessions":
                sessions = [asdict(s) for s in library.sessions(project=params.get("project") or None, query=query)]
                try:
                    entry = favorites_entry(store, query)
                except OSError:
                    traceback.print_exc()
                    entry = None
                self.send_json(([entry] if entry else []) + sessions)
            elif path == "/api/favorites":
                self.send_json({"ids": store.ids()})
            elif path == "/api/matches":
                if session_id == FAVORITES_ID:
                    self.send_json(favorites_matches(store, query))
                else:
                    self.send_optional(library.matches(session_id, query))
            elif path == "/api/session":
                if session_id == FAVORITES_ID:
                    self.send_json(favorites_session(store, query))
                else:
                    self.send_optional(library.session(session_id, query))
            else:
                self.send_json(NOT_FOUND, 404)

        def route_write(self, path: str, params: dict[str, str]) -> None:
            if path != "/api/favorites":
                self.send_json(NOT_FOUND, 404)
                return
            body = self.read_json()
            if body is None:
                self.send_json({"error": "corpo inválido"}, 400)
            elif self.command == "POST":
                session_id, uid = body.get("session_id"), body.get("uid")
                if not isinstance(session_id, str) or not isinstance(uid, str):
                    self.send_json({"error": "corpo inválido"}, 400)
                    return
                favorite = library.favorite_from(session_id, uid, _now())
                if favorite is None:
                    self.send_json({"error": "mensagem não encontrada"}, 404)
                else:
                    self.send_json(store.add(favorite), 201)
            else:
                favorite_id = body.get("id")
                if not isinstance(favorite_id, str):
                    self.send_json({"error": "corpo inválido"}, 400)
                    return
                self.send_json({"removed": store.remove(favorite_id)})

        def send_optional(self, data) -> None:
            if data is None:
                self.send_json(SESSION_NOT_FOUND, 404)
            else:
                self.send_json(data)

        def send_json(self, data, status: int = 200) -> None:
            self.send_body(json.dumps(data).encode("ascii"), "application/json; charset=utf-8", status)

        def send_body(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    return ThreadingHTTPServer((config.host, config.port), Handler)
