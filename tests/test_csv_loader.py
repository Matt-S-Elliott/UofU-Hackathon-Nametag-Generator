from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nametag_generator.csv_loader import load_csv, load_csv_text_with_source


class CsvLoaderTests(unittest.TestCase):
    def test_load_csv_resolves_relative_image_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "logo.png"
            image.write_bytes(b"fake")
            csv_path = root / "people.csv"
            csv_path.write_text(
                "name,title,image_path\nAlice,Engineer,logo.png\n",
                encoding="utf-8",
            )
            result = load_csv(str(csv_path))
            self.assertEqual(len(result.rows), 1)
            self.assertEqual(result.rows[0].resolved_image_path, str(image.resolve()))
            self.assertEqual(result.rows[0].errors, [])

    def test_duplicate_names_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "people.csv"
            csv_path.write_text(
                "name,title,image_path\nAlice,Engineer,\nalice,Manager,\n",
                encoding="utf-8",
            )
            result = load_csv(str(csv_path))
            self.assertIn("Duplicate name.", result.rows[1].errors[0])

    def test_load_csv_text_with_source_resolves_folder_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "badge-logo.svg"
            image.write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8")

            result = load_csv_text_with_source(
                "name,title,image_path\nAlice,RN,badge-logo.svg\n",
                file_name="people.csv",
                source_dir=root,
            )

            self.assertEqual(len(result.rows), 1)
            self.assertEqual(result.rows[0].resolved_image_path, str(image.resolve()))
            self.assertEqual(result.rows[0].errors, [])


if __name__ == "__main__":
    unittest.main()
