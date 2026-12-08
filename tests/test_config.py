import tempfile
import unittest
from pathlib import Path

from claude_chats.config import load_config


class LoadConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env_file = Path(self.tmp.name) / ".env"

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_without_env_file(self):
        cfg = load_config(Path("/nao/existe/.env"), {})
        self.assertEqual(cfg.projects_dir, Path.home() / ".claude" / "projects")
        self.assertEqual((cfg.host, cfg.port), ("127.0.0.1", 8765))

    def test_reads_env_file(self):
        self.env_file.write_text(
            '# comentário\n\nCLAUDE_PROJECTS_DIR="~/outro/projects"\nHOST=0.0.0.0\nPORT=9000\n',
            encoding="utf-8",
        )
        cfg = load_config(self.env_file, {})
        self.assertEqual(cfg.projects_dir, Path.home() / "outro" / "projects")
        self.assertEqual((cfg.host, cfg.port), ("0.0.0.0", 9000))

    def test_environment_overrides_env_file(self):
        self.env_file.write_text("PORT=9000\n", encoding="utf-8")
        self.assertEqual(load_config(self.env_file, {"PORT": "9100"}).port, 9100)

    def test_favorites_file_default_and_relative(self):
        self.assertEqual(load_config(self.env_file, {}).favorites_file,
                         self.env_file.parent / "cache" / "favorites.json")
        self.env_file.write_text("FAVORITES_FILE=dados/fav.json\n", encoding="utf-8")
        self.assertEqual(load_config(self.env_file, {}).favorites_file, self.env_file.parent / "dados" / "fav.json")
        self.assertEqual(load_config(self.env_file, {"FAVORITES_FILE": "/abs/f.json"}).favorites_file,
                         Path("/abs/f.json"))

    def test_invalid_port_raises(self):
        with self.assertRaises(ValueError):
            load_config(Path("/nao/existe/.env"), {"PORT": "abc"})


if __name__ == "__main__":
    unittest.main()
