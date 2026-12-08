import tempfile
import unittest
from pathlib import Path

from claude_chats.favorites import FavoriteStore, favorites_entry, favorites_matches, favorites_session
from claude_chats.library import Library
from tests.fixtures import make_projects_dir

A, B = "-home-u-www-alpha", "-home-u-www-beta"

FAV = {"id": "p/s1/u1#0", "session_id": "p/s1", "uid": "u1#0", "text": "oi", "favorited_at": "2026-12-07T20:00:00Z"}


class FavoriteStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "favorites.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_persists_and_is_idempotent(self):
        store = FavoriteStore(self.path)
        store.add(FAV)
        store.add(dict(FAV, text="outro"))
        self.assertEqual(FavoriteStore(self.path).all(), [FAV])
        self.assertEqual(FavoriteStore(self.path).ids(), ["p/s1/u1#0"])

    def test_remove(self):
        store = FavoriteStore(self.path)
        store.add(FAV)
        self.assertTrue(store.remove("p/s1/u1#0"))
        self.assertFalse(store.remove("p/s1/u1#0"))
        self.assertEqual(FavoriteStore(self.path).all(), [])

    def test_missing_file_is_empty_and_folder_is_created_on_write(self):
        path = Path(self.tmp.name) / "nova" / "favorites.json"
        store = FavoriteStore(path)
        self.assertEqual(store.all(), [])
        store.add(FAV)
        self.assertTrue(path.exists())
        self.assertEqual([p.name for p in path.parent.iterdir()], ["favorites.json"])

    def test_non_utf8_file_is_kept_aside(self):
        self.path.write_bytes('{"version": 1, "favorites": [{"id": "Sessão"}]}'.encode("latin-1"))
        store = FavoriteStore(self.path)
        self.assertEqual(store.all(), [])
        self.assertEqual(len(list(self.path.parent.glob("favorites.corrupt-*.json"))), 1)

    def test_utf8_bom_is_accepted(self):
        self.path.write_bytes(b"\xef\xbb\xbf" + '{"version": 1, "favorites": [{"id": "ção"}]}'.encode("utf-8"))
        self.assertEqual(FavoriteStore(self.path).ids(), ["ção"])
        self.assertEqual(list(self.path.parent.glob("favorites.corrupt-*.json")), [])

    def test_wrong_shapes_are_kept_aside(self):
        for content in ("[]", '{"favorites": [1]}', '{"favorites": [{"id": 1}]}', '{"favorites": [{"id": "x", "text": null}]}'):
            self.path.write_text(content, encoding="utf-8")
            self.assertEqual(FavoriteStore(self.path).all(), [], content)
        self.assertEqual(len(list(self.path.parent.glob("favorites.corrupt-*.json"))), 4)

    def test_unreadable_path_is_empty_without_crashing(self):
        self.path.mkdir()
        self.assertEqual(FavoriteStore(self.path).all(), [])
        self.assertTrue(self.path.is_dir())

    def test_lone_surrogate_text_persists(self):
        FavoriteStore(self.path).add(dict(FAV, text="a\ud83db"))
        self.assertEqual(FavoriteStore(self.path).all()[0]["text"], "a\ud83db")

    def test_corrupt_file_is_kept_aside(self):
        self.path.write_text("{quebrado", encoding="utf-8")
        store = FavoriteStore(self.path)
        self.assertEqual(store.all(), [])
        corrupt = list(self.path.parent.glob("favorites.corrupt-*.json"))
        self.assertEqual(len(corrupt), 1)
        self.assertEqual(corrupt[0].read_text(encoding="utf-8"), "{quebrado")
        store.add(FAV)
        self.assertEqual(FavoriteStore(self.path).all(), [FAV])


class FavoritesSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.projects = make_projects_dir(Path(self.tmp.name))
        self.lib = Library(self.projects, Path("/home/u"))
        self.store = FavoriteStore(Path(self.tmp.name) / "cache" / "favorites.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_favorite_from_copies_the_block(self):
        fav = self.lib.favorite_from(f"{A}/s1", "a1#0", "2026-12-07T20:00:00Z")
        keys = ("id", "session_title", "project_label", "kind", "label", "text", "markdown")
        self.assertEqual({k: fav[k] for k in keys},
                         {"id": f"{A}/s1/a1#0", "session_title": "Sessão alpha", "project_label": "~/www/alpha",
                          "kind": "assistant", "label": "Claude", "text": "Resposta 🤖 LARAVEL", "markdown": True})
        self.assertIsNone(self.lib.favorite_from(f"{A}/s1", "nao#0", "x"))
        self.assertIsNone(self.lib.favorite_from("../x", "a1#0", "x"))

    def test_favorites_session_and_search_agree(self):
        self.store.add(self.lib.favorite_from(f"{A}/s1", "a1#0", "2026-12-07T20:00:00Z"))
        self.store.add(self.lib.favorite_from(f"{B}/s2", "u2#0", "2026-12-07T20:01:00Z"))
        entry = favorites_entry(self.store, "laravel")
        session = favorites_session(self.store, "laravel")
        self.assertEqual((entry["hits"], entry["count"]), (2, 2))
        self.assertEqual(session["hits"], sum(len(b["matches"]) for b in session["blocks"]))
        self.assertEqual([b["source"]["session_title"] for b in session["blocks"]], ["Sessão alpha", "beta laravel"])
        self.assertEqual(favorites_matches(self.store, "laravel")["matches"], [b["matches"] for b in session["blocks"]])
        self.assertIsNone(favorites_entry(self.store, "nada-disso"))
        self.assertIsNone(favorites_entry(self.store, "")["hits"])

    def test_favorite_survives_session_removal(self):
        self.store.add(self.lib.favorite_from(f"{B}/s2", "u2#0", "2026-12-07T20:01:00Z"))
        (self.projects / B / "s2.jsonl").unlink()
        self.assertEqual(favorites_session(self.store, "")["blocks"][0]["text"], "beta laravel")


if __name__ == "__main__":
    unittest.main()
