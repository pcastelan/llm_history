import http.client
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from claude_chats.config import Config
from claude_chats.favorites import FavoriteStore
from claude_chats.library import Library
from claude_chats.server import make_server
from tests.fixtures import make_projects_dir

A, B, G = "-home-u-www-alpha", "-home-u-www-beta", "-home-u-www-gamma"


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.projects = make_projects_dir(Path(self.tmp.name))
        library = Library(self.projects, Path("/home/u"))
        self.store = FavoriteStore(Path(self.tmp.name) / "cache" / "favorites.json")
        self.server = make_server(Config(self.projects, "127.0.0.1", 0), library, self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def get(self, path: str) -> tuple[int, str, str]:
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", ""), e.read().decode("utf-8")

    def send(self, method: str, path: str, body, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        payload = body if isinstance(body, str) else json.dumps(body)
        conn.request(method, path, body=payload.encode("utf-8"),
                     headers={"Content-Type": "application/json", **(headers or {})})
        response = conn.getresponse()
        raw = response.read().decode("utf-8")
        conn.close()
        try:
            return response.status, json.loads(raw)
        except ValueError:
            return response.status, raw

    def test_add_list_and_remove_favorite(self):
        status, body = self.send("POST", "/api/favorites", {"session_id": f"{A}/s1", "uid": "a1#0"})
        self.assertEqual((status, body["id"]), (201, f"{A}/s1/a1#0"))
        self.assertEqual(json.loads(self.get("/api/favorites")[2])["ids"], [f"{A}/s1/a1#0"])
        sessions = json.loads(self.get("/api/sessions?q=laravel")[2])
        self.assertEqual((sessions[0]["id"], sessions[0]["hits"], sessions[0]["count"]), ("__favoritas__", 1, 1))
        fav = json.loads(self.get("/api/session?id=__favoritas__&q=laravel")[2])
        self.assertEqual((fav["hits"], fav["blocks"][0]["source"]["session_id"]), (1, f"{A}/s1"))
        self.assertEqual(json.loads(self.get("/api/matches?id=__favoritas__&q=laravel")[2])["hits"], 1)
        self.assertEqual(self.send("DELETE", "/api/favorites", {"id": f"{A}/s1/a1#0"}), (200, {"removed": True}))
        self.assertEqual(json.loads(self.get("/api/favorites")[2])["ids"], [])

    def test_unknown_block_is_404_and_bad_body_is_400(self):
        self.assertEqual(self.send("POST", "/api/favorites", {"session_id": f"{A}/s1", "uid": "x#0"})[0], 404)
        self.assertEqual(self.send("POST", "/api/favorites", "não é json")[0], 400)

    def test_session_list_survives_a_broken_favorites_path(self):
        broken = make_server(Config(self.projects, "127.0.0.1", 0), Library(self.projects, Path("/home/u")),
                             FavoriteStore(Path(self.tmp.name)))
        thread = threading.Thread(target=broken.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{broken.server_address[1]}/api/sessions") as r:
                items = json.loads(r.read())
                self.assertEqual((r.status, items[0]["count"], len(items)), (200, 0, 5))
        finally:
            broken.shutdown()
            broken.server_close()

    def test_writes_from_other_sites_are_refused(self):
        body = {"session_id": f"{A}/s1", "uid": "a1#0"}
        self.assertEqual(self.send("POST", "/api/favorites", body, {"Content-Type": "text/plain"})[0], 403)
        self.assertEqual(self.send("POST", "/api/favorites", body, {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.send("POST", "/api/favorites", body, {"Origin": f"http://127.0.0.1:{self.port}"})[0], 201)
        self.assertEqual(json.loads(self.get("/api/favorites")[2])["ids"], [f"{A}/s1/a1#0"])

    def test_index_served(self):
        status, ctype, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn('type="module" src="/app.js"', body)
        self.assertIn('id="order"', body)

    def test_markdown_module_served(self):
        status, ctype, body = self.get("/markdown.js")
        self.assertEqual((status, ctype), (200, "text/javascript; charset=utf-8"))
        self.assertIn("export function parseMarkdown", body)

    def test_projects_endpoint(self):
        status, ctype, body = self.get("/api/projects")
        self.assertEqual((status, ctype), (200, "application/json; charset=utf-8"))
        self.assertEqual([p["label"] for p in json.loads(body)], [G, "/opt/beta", "~/www/alpha"])

    def test_sessions_endpoint(self):
        data = json.loads(self.get(f"/api/sessions?project={A}&q=laravel")[2])
        self.assertEqual([(s["id"], s["hits"]) for s in data], [(f"{A}/s1", 3)])
        self.assertEqual(set(data[0]), {"id", "project", "project_label", "title", "mtime", "hits"})
        everything = json.loads(self.get("/api/sessions")[2])
        self.assertEqual((everything[0]["id"], everything[0]["count"], len(everything)), ("__favoritas__", 0, 5))

    def test_session_endpoint_with_unicode_query(self):
        d = json.loads(self.get(f"/api/session?id={quote(A + '/s1')}&q={quote('🤖')}")[2])
        self.assertEqual((d["hits"], len(d["blocks"])), (1, 4))

    def test_lone_surrogate_text_is_served(self):
        (self.projects / B / "s5.jsonl").write_text(
            '{"type":"user","message":{"role":"user","content":"a\\ud83db"}}\n', encoding="utf-8")
        status, _, body = self.get(f"/api/session?id={quote(B + '/s5')}&q=b")
        self.assertEqual(status, 200)
        block = json.loads(body)["blocks"][0]
        self.assertEqual((block["text"], block["matches"]), ("a\ud83db", [[2, 3]]))

    def test_matches_endpoint(self):
        status, ctype, body = self.get(f"/api/matches?id={quote(A + '/s1')}&q=laravel")
        self.assertEqual((status, ctype), (200, "application/json; charset=utf-8"))
        data = json.loads(body)
        self.assertEqual((data["hits"], len(data["matches"])), (3, 4))
        self.assertEqual(self.get(f"/api/matches?id={quote(A + '/nope')}&q=x")[0], 404)

    def test_forged_ids_are_404(self):
        for bad in ["../../../etc/passwd", "%2Fetc%2Fpasswd", f"{A}/nope", ""]:
            self.assertEqual(self.get(f"/api/session?id={bad}")[0], 404, bad)
        self.assertEqual(self.get("/api/session")[0], 404)

    def request_with_host(self, host: str) -> int:
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1])
        conn.putrequest("GET", "/api/projects", skip_host=True)
        conn.putheader("Host", host)
        conn.endheaders()
        status = conn.getresponse().status
        conn.close()
        return status

    def test_rejects_foreign_host_header(self):
        port = self.server.server_address[1]
        self.assertEqual(self.request_with_host(f"evil.example:{port}"), 403)
        self.assertEqual(self.request_with_host("localhost.evil.example"), 403)
        self.assertEqual(self.request_with_host(f"localhost:{port}"), 200)
        self.assertEqual(self.request_with_host(f"127.0.0.1:{port}"), 200)
        self.assertEqual(self.request_with_host(f"192.168.0.10:{port}"), 200)

    def test_unknown_paths_are_404(self):
        for p in ["/chats.py", "/.env", "/static/../chats.py", "/static/app.js", "/api/nada"]:
            self.assertEqual(self.get(p)[0], 404, p)


if __name__ == "__main__":
    unittest.main()
