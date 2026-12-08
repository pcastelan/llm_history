import tempfile
import unittest
from pathlib import Path

from claude_chats.transcript import Block, parse_transcript
from tests.fixtures import write_jsonl


def user(content):
    return {"type": "user", "message": {"role": "user", "content": content}}


def assistant(content):
    return {"type": "assistant", "message": {"role": "assistant", "content": content}}


class ParseTranscriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "s.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def blocks(self, records, tail=""):
        write_jsonl(self.path, records, tail)
        return [(b.kind, b.label, b.text) for b in parse_transcript(self.path).blocks]

    def title(self, records):
        write_jsonl(self.path, records)
        return parse_transcript(self.path).title

    def test_conversation_blocks_in_order(self):
        write_jsonl(self.path, [
            {"type": "custom-title", "customTitle": "Meu título"},
            {"type": "user", "timestamp": "2026-01-02T03:04:05.678Z", "cwd": "/home/u/www/alpha",
             "message": {"role": "user", "content": "Pergunta"}},
            assistant([
                {"type": "thinking", "thinking": "pensando"},
                {"type": "text", "text": "Resposta"},
                {"type": "tool_use", "id": "tu1", "name": "Bash", "input": {"command": "ls ção"}},
            ]),
            user([{"type": "tool_result", "tool_use_id": "tu1", "content": "saída"}]),
            {"type": "attachment", "attachment": {"type": "hook_success", "hookName": "SessionStart:startup",
                                                  "content": "", "stdout": "hook out"}},
            {"type": "system", "subtype": "turn_duration", "durationMs": 1200, "uuid": "x", "timestamp": "t"},
            {"type": "api-request-blob", "message": {"role": "user", "content": "não aparece"}},
            {"type": "file-history-snapshot", "snapshot": {}},
        ])
        t = parse_transcript(self.path)
        self.assertEqual([(b.kind, b.label, b.text) for b in t.blocks], [
            ("user", "Você", "Pergunta"),
            ("thinking", "Raciocínio", "pensando"),
            ("assistant", "Claude", "Resposta"),
            ("tool_use", "Bash", "command: ls ção"),
            ("tool_result", "Resultado: Bash", "saída"),
            ("attachment", "hook_success · SessionStart:startup", "hook out"),
            ("system", "turn_duration", '{\n  "durationMs": 1200\n}'),
        ])
        self.assertEqual(t.blocks[0].timestamp, "2026-01-02T03:04:05.678Z")
        self.assertEqual((t.title, t.cwd), ("Meu título", "/home/u/www/alpha"))

    def test_tool_use_input_is_shown_raw(self):
        code = '<?php\nnamespace App\\Models;\n$x = "y";'
        tool = {"type": "tool_use", "id": "t", "name": "Write",
                "input": {"file_path": "/app/Models/User.php", "content": code, "replace_all": False,
                          "tags": ["a", "b"]}}
        self.assertEqual(self.blocks([assistant([tool])]), [(
            "tool_use", "Write",
            "file_path: /app/Models/User.php\ncontent:\n" + code
            + '\nreplace_all: false\ntags: [\n  "a",\n  "b"\n]',
        )])

    def test_tool_use_without_input_still_shows(self):
        tool = {"type": "tool_use", "id": "t", "name": "TodoRead", "input": {}}
        self.assertEqual(self.blocks([assistant([tool])]), [("tool_use", "TodoRead", "{}")])

    def test_tool_result_list_content_and_error(self):
        result = {"type": "tool_result", "tool_use_id": "desconhecido", "is_error": True,
                  "content": [{"type": "text", "text": "linha"}, {"type": "image", "source": {}}]}
        self.assertEqual(self.blocks([user([result])]),
                         [("tool_result", "Resultado (erro)", "linha\n[imagem]")])

    def test_user_text_and_image_items(self):
        items = [{"type": "text", "text": "olha"}, {"type": "image", "source": {}}]
        self.assertEqual(self.blocks([user(items)]),
                         [("user", "Você", "olha"), ("user", "Você", "[imagem]")])

    def test_attachment_without_text_fields_dumps_json(self):
        record = {"type": "attachment", "attachment": {"type": "date", "date": "2026-12-07"}}
        self.assertEqual(self.blocks([record]),
                         [("attachment", "date", '{\n  "date": "2026-12-07"\n}')])

    def test_ignores_empty_blank_and_truncated_lines(self):
        records = [assistant([{"type": "text", "text": ""}, {"type": "thinking", "thinking": "  "}])]
        self.assertEqual(self.blocks(records, tail='\n\n{"type":"user","mess'), [])

    def test_title_precedence(self):
        self.assertEqual(self.title([
            {"type": "ai-title", "aiTitle": "A"},
            {"type": "custom-title", "customTitle": "C1"},
            {"type": "custom-title", "customTitle": "C2"},
        ]), "C2")
        self.assertEqual(self.title([
            {"type": "ai-title", "aiTitle": "A1"},
            {"type": "ai-title", "aiTitle": "A2"},
        ]), "A2")
        self.assertEqual(self.title([
            user("<command-name>/x</command-name>"),
            user("  primeira\n  pergunta "),
        ]), "primeira pergunta")
        self.assertEqual(self.title([user("x" * 200)]), "x" * 80)
        self.assertIsNone(self.title([]))

    def test_block_uids(self):
        write_jsonl(self.path, [
            {"type": "user", "uuid": "U", "message": {"role": "user", "content": "oi"}},
            {"type": "assistant", "uuid": "A", "message": {"role": "assistant", "content": [
                {"type": "thinking", "thinking": ""}, {"type": "text", "text": "um"},
                {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}]}},
            {"type": "user", "message": {"role": "user", "content": "sem uuid"}},
        ])
        self.assertEqual([b.uid for b in parse_transcript(self.path).blocks], ["U#0", "A#0", "A#1", None])

    def test_markdown_flag(self):
        self.assertTrue(Block("assistant", "Claude", "x").markdown)
        self.assertTrue(Block("thinking", "Raciocínio", "x").markdown)
        self.assertFalse(Block("assistant", "redacted_thinking", "x").markdown)
        for kind in ("user", "tool_use", "tool_result", "attachment", "system"):
            self.assertFalse(Block(kind, "Claude", "x").markdown, kind)

    def test_collapsed(self):
        for kind in ("thinking", "tool_result", "attachment", "system"):
            self.assertTrue(Block(kind, "l", "t").collapsed, kind)
        self.assertFalse(Block("assistant", "l", "x" * 5000).collapsed)
        self.assertFalse(Block("tool_use", "l", "x" * 3000).collapsed)
        self.assertTrue(Block("tool_use", "l", "x" * 3001).collapsed)


if __name__ == "__main__":
    unittest.main()
