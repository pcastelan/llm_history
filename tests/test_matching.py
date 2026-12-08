import unittest

from claude_chats.matching import count_matches, find_matches, make_haystack


class FindMatchesTest(unittest.TestCase):
    def test_case_insensitive_literal(self):
        self.assertEqual(find_matches("Laravel e LARAVEL", "laravel"), [(0, 7), (10, 17)])

    def test_regex_characters_are_literal(self):
        self.assertEqual(find_matches("x = $request->user() .*", "$request->user()"), [(4, 20)])
        self.assertEqual(find_matches("abc", ".*"), [])

    def test_accented_uppercase(self):
        self.assertEqual(find_matches("AÇÃO e ação", "ação"), [(0, 4), (7, 11)])

    def test_offsets_are_utf16_after_emoji(self):
        self.assertEqual(find_matches("🤖 laravel", "laravel"), [(3, 10)])

    def test_non_overlapping(self):
        self.assertEqual(find_matches("aaaa", "aa"), [(0, 2), (2, 4)])

    def test_blank_query(self):
        self.assertEqual(find_matches("abc", ""), [])
        self.assertEqual(find_matches("abc", "   "), [])

    def test_length_changing_lowercase_keeps_offsets(self):
        self.assertEqual(find_matches("İstanbul x", "x"), [(9, 10)])

    def test_lone_surrogate(self):
        self.assertEqual(find_matches("a\ud83db", "b"), [(2, 3)])
        self.assertEqual(count_matches(make_haystack(["a\ud83db"]), "a"), 1)


class CountMatchesTest(unittest.TestCase):
    def test_agrees_with_find_matches(self):
        texts = ["🤖 Laravel laravel", "AÇÃO", "İ x LARAVEL", "aaaa"]
        for q in ["laravel", "ação", "aa", "x", "🤖", "  "]:
            expected = sum(len(find_matches(t, q)) for t in texts)
            self.assertEqual(count_matches(make_haystack(texts), q), expected, q)

    def test_match_never_crosses_blocks(self):
        self.assertEqual(count_matches(make_haystack(["lara", "vel"]), "laravel"), 0)


if __name__ == "__main__":
    unittest.main()
