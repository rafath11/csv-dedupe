import csv
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import csv_dedupe


class CsvDedupeTests(unittest.TestCase):
    def run_tool(self, content, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "rows.csv")
            with open(path, "w", newline="", encoding="utf-8") as fh:
                fh.write(content)

            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                result = csv_dedupe.main([path, *args])

            clean_path = os.path.join(directory, "rows.clean.csv")
            clean_rows = None
            if os.path.exists(clean_path):
                with open(clean_path, newline="", encoding="utf-8") as fh:
                    clean_rows = list(csv.reader(fh))

            return result, stdout.getvalue(), stderr.getvalue(), clean_rows

    def test_exact_duplicates_can_be_cleaned(self):
        result, _, _, clean_rows = self.run_tool(
            "name,status\nAlpha,active\nAlpha,active\nBeta,active\n",
            "--write-clean",
        )

        self.assertEqual(result, 1)
        self.assertEqual(
            clean_rows,
            [
                ["name", "status"],
                ["Alpha", "active"],
                ["Beta", "active"],
            ],
        )

    def test_identical_key_duplicates_can_be_cleaned(self):
        result, _, _, clean_rows = self.run_tool(
            "name,status\nAlpha,active\nAlpha,active\nBeta,active\n",
            "--key",
            "name",
            "--write-clean",
        )

        self.assertEqual(result, 1)
        self.assertEqual(
            clean_rows,
            [
                ["name", "status"],
                ["Alpha", "active"],
                ["Beta", "active"],
            ],
        )

    def test_conflicting_key_duplicates_block_cleaning_by_default(self):
        result, stdout, stderr, clean_rows = self.run_tool(
            "name,status\nAlpha,active\nAlpha,retired\nBeta,active\n",
            "--key",
            "name",
            "--write-clean",
        )

        self.assertEqual(result, 2)
        self.assertIn("[conflicting row versions]", stdout)
        self.assertIn("refusing to write cleaned output", stderr)
        self.assertIsNone(clean_rows)

    def test_conflicting_key_duplicates_can_be_cleaned_explicitly(self):
        result, _, _, clean_rows = self.run_tool(
            "name,status\nAlpha,active\nAlpha,retired\nBeta,active\n",
            "--key",
            "name",
            "--keep",
            "last",
            "--write-clean",
            "--allow-conflicting-key-clean",
        )

        self.assertEqual(result, 1)
        self.assertEqual(
            clean_rows,
            [
                ["name", "status"],
                ["Alpha", "retired"],
                ["Beta", "active"],
            ],
        )


if __name__ == "__main__":
    unittest.main()
