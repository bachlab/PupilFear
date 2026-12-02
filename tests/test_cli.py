import contextlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from pupilfear import DESCRIPTORS_ROOT
from pupilfear.cli import SUPPORTED_DATASETS, _requested, main
from pupilfear.download import DOWNLOADABLE_DATASETS, _safe_extract, download_dataset


class CliTests(unittest.TestCase):
    def test_descriptors_are_packaged(self):
        self.assertTrue(DESCRIPTORS_ROOT.is_dir())
        self.assertIn("FER02", SUPPORTED_DATASETS)

    def test_all_selector_expands_without_duplicates(self):
        self.assertEqual(_requested(["all"], ("A", "B")), ["A", "B"])
        with self.assertRaisesRegex(ValueError, "cannot be combined"):
            _requested(["all", "A"], ("A", "B"))

    def test_downloadable_datasets_are_supported(self):
        self.assertLessEqual(set(DOWNLOADABLE_DATASETS), set(SUPPORTED_DATASETS))

    def test_list_command(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["list"]), 0)
        self.assertIn("FER02", output.getvalue())

    def test_safe_extract_rejects_parent_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as zip_file:
                zip_file.writestr("../outside.txt", "bad")

            with self.assertRaisesRegex(ValueError, "Unsafe path"):
                _safe_extract(archive, root / "output")
            self.assertFalse((root / "outside.txt").exists())

    @mock.patch("pupilfear.download._safe_extract")
    @mock.patch("pupilfear.download._download_file")
    @mock.patch("pupilfear.download.requests.get")
    def test_download_writes_converter_compatible_readme(
        self, requests_get, _download_file, _safe_extract
    ):
        response = requests_get.return_value
        response.text = "Dataset documentation"

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(download_dataset("FER01", tmp)["output"])

            self.assertEqual((output / "README").read_text(), response.text)
            self.assertFalse((output / "README.txt").exists())
        response.raise_for_status.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
