import json
import tempfile
import unittest
from pathlib import Path

import tutorial


class TutorialDataTests(unittest.TestCase):
    def test_load_data_reads_chapters(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tutorial.json"
            path.write_text(json.dumps({
                "title": "テスト",
                "intro": "説明",
                "note": "補足",
                "chapters": [{"id": "a", "title": "章A", "description": "説明A"}],
            }, ensure_ascii=False), encoding="utf-8")
            data = tutorial.load_data(path)
        self.assertEqual(data["title"], "テスト")
        self.assertEqual(len(data["chapters"]), 1)
        self.assertEqual(data["chapters"][0]["title"], "章A")
        self.assertEqual(data["chapters"][0]["status"], "coming_soon")

    def test_load_data_falls_back_when_missing(self):
        data = tutorial.load_data(Path("no_such_tutorial_file.json"))
        self.assertTrue(data["title"])
        self.assertEqual(len(data["chapters"]), 3)


if __name__ == "__main__":
    unittest.main()
