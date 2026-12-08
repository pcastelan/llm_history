import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from claude_chats import library as library_module
from claude_chats.library import Library
from tests.fixtures import make_projects_dir

A, B, G = "-home-u-www-alpha", "-home-u-www-beta", "-home-u-www-gamma"


def snapshot(root: Path) -> dict:
    state = {}
    for path in sorted(root.rglob("*")):
        st = path.stat()
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        state[str(path.relative_to(root))] = (st.st_size if path.is_file() else None, st.st_mtime_ns, digest)
    return state


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.projects = make_projects_dir(self.root)
        self.lib = Library(self.projects, Path("/home/u"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_projects(self):
        self.assertEqual([(p.key, p.label, p.sessions) for p in self.lib.projects()],
                         [(G, G, 1), (B, "/opt/beta", 1), (A, "~/www/alpha", 2)])

    def test_sessions_sorted_by_mtime_desc(self):
        s = self.lib.sessions()
        self.assertEqual([x.id for x in s], [f"{B}/s2", f"{A}/s3", f"{A}/s1", f"{G}/s4"])
        self.assertEqual([x.title for x in s], ["beta laravel", "Outra alpha", "Sessão alpha", "s4"])
        self.assertEqual([x.hits for x in s], [None] * 4)
        self.assertEqual((s[2].project, s[2].project_label, s[2].mtime), (A, "~/www/alpha", 1000.0))

    def test_project_filter(self):
        self.assertEqual([x.id for x in self.lib.sessions(project=A)], [f"{A}/s3", f"{A}/s1"])
        self.assertEqual(self.lib.sessions(project="nao-existe"), [])

    def test_search_counts_subagents_and_skips_internal_records(self):
        self.assertEqual([(x.id, x.hits) for x in self.lib.sessions(query="laravel")],
                         [(f"{B}/s2", 1), (f"{A}/s1", 3)])
        self.assertEqual([(x.id, x.hits) for x in self.lib.sessions(project=A, query="LARAVEL")],
                         [(f"{A}/s1", 3)])

    def test_session_payload(self):
        d = self.lib.session(f"{A}/s1", "laravel")
        self.assertEqual((d["id"], d["title"], d["project_label"], d["mtime"], d["hits"]),
                         (f"{A}/s1", "Sessão alpha", "~/www/alpha", 1000.0, 3))
        self.assertEqual([(b["kind"], b["group"]) for b in d["blocks"]], [
            ("user", None), ("assistant", None),
            ("user", "Subagente · Explore · procura coisas"), ("user", "Subagente · agent-def")])
        self.assertEqual(d["blocks"][1]["matches"], [[12, 19]])
        self.assertEqual(sum(len(b["matches"]) for b in d["blocks"]), d["hits"])
        self.assertEqual(set(d["blocks"][0]),
                         {"kind", "label", "text", "timestamp", "group", "collapsed", "markdown", "matches", "uid"})
        self.assertEqual([b["uid"] for b in d["blocks"]], ["u1#0", "a1#0", "agent-abc:sa1#0", "agent-def:sd1#0"])
        self.assertEqual([b["markdown"] for b in d["blocks"]], [False, True, False, False])

    def test_matches_align_with_session_blocks(self):
        full = self.lib.session(f"{A}/s1", "laravel")
        only = self.lib.matches(f"{A}/s1", "laravel")
        self.assertEqual((only["id"], only["hits"]), (f"{A}/s1", 3))
        self.assertEqual(only["matches"], [b["matches"] for b in full["blocks"]])

    def test_matches_without_query_or_unknown_id(self):
        empty = self.lib.matches(f"{A}/s1")
        self.assertEqual((empty["hits"], empty["matches"]), (None, [[], [], [], []]))
        self.assertIsNone(self.lib.matches("../../etc/passwd", "a"))

    def test_session_without_query(self):
        d = self.lib.session(f"{A}/s1")
        self.assertIsNone(d["hits"])
        self.assertTrue(all(b["matches"] == [] for b in d["blocks"]))

    def test_unknown_or_forged_ids(self):
        for bad in ["../../etc/passwd", "/etc/passwd", f"{A}/nope", f"{A}/s1/subagents/agent-abc", ""]:
            self.assertIsNone(self.lib.session(bad), bad)

    def test_reflects_file_changes(self):
        self.lib.sessions(query="laravel")
        s1 = self.projects / A / "s1.jsonl"
        new_line = json.dumps({"type": "user", "message": {"role": "user", "content": "laravel novo"}})
        with open(s1, "a", encoding="utf-8") as f:
            f.write("\n" + new_line + "\n")
        os.utime(s1, (4000, 4000))
        s = self.lib.sessions(query="laravel")
        self.assertEqual([(x.id, x.hits) for x in s], [(f"{A}/s1", 4), (f"{B}/s2", 1)])

    def test_concurrent_indexing_parses_each_file_once(self):
        calls = Counter()
        real_parse = library_module.parse_transcript

        def slow_parse(path):
            calls[path] += 1
            time.sleep(0.05)
            return real_parse(path)

        with mock.patch.object(library_module, "parse_transcript", slow_parse):
            warmer = threading.Thread(target=self.lib.warm)
            warmer.start()
            self.lib.sessions(query="laravel")
            warmer.join()
        self.assertEqual(len(calls), 6)
        self.assertEqual(set(calls.values()), {1})

    def test_never_writes(self):
        before = snapshot(self.root)
        self.lib.warm()
        self.lib.projects()
        self.lib.sessions()
        self.lib.sessions(query="laravel")
        self.lib.session(f"{A}/s1", "laravel")
        self.assertEqual(snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
