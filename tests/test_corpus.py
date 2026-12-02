import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from pupilfear.convert.combine_datasets import combine_datasets
from pupilfear.convert.corpus_overview import get_corpus_overview
from pupilfear.helpers import corpus_license, dataset_license


class CorpusTests(unittest.TestCase):
    def _converted_dataset(self, root: Path) -> Path:
        converted = root / "Converted_Datasets"
        dataset = converted / "FER02"
        behavior = dataset / "sub-01" / "ses-01" / "beh"
        behavior.mkdir(parents=True)
        pd.DataFrame(
            [{"participant_id": "sub-01", "age": 27, "sex": "F"}]
        ).to_csv(dataset / "participants.tsv", sep="\t", index=False)
        events = behavior / "sub-01_ses-01_task-fear_events.json"
        events.write_text(json.dumps({"DataSource": "FER02, sub-01"}), encoding="utf-8")
        return converted

    def test_combine_and_overview(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            converted = self._converted_dataset(root)
            corpus = root / "Corpus"

            summary = combine_datasets(
                str(converted), str(corpus), datasets=["FER02"]
            )
            self.assertEqual(summary["participants"], 1)
            self.assertTrue((corpus / "sub-001").is_dir())
            self.assertTrue((corpus / "participants.tsv").is_file())

            overview = corpus / "pupilbench_corpus_overview.csv"
            get_corpus_overview(str(corpus), str(overview))
            mapping = pd.read_csv(overview)
            self.assertEqual(mapping.loc[0, "Corpus_ID"], "sub-001")
            self.assertEqual(mapping.loc[0, "Orig_ID"], "sub-01")

            with self.assertRaisesRegex(FileExistsError, "--force"):
                combine_datasets(str(converted), str(corpus), datasets=["FER02"])

            description = json.loads(
                (corpus / "dataset_description.json").read_text(encoding="utf-8")
            )
            self.assertEqual(description["License"], "CC-BY-4.0")
            self.assertEqual(
                [source["Name"] for source in description["SourceDatasets"]],
                ["PsPM-FER02"],
            )
            self.assertIn("distributed under CC-BY-4.0", (corpus / "README").read_text())

    def test_unknown_license_keeps_existing_corpus(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            converted = self._converted_dataset(root)
            (converted / "Unknown").mkdir()
            corpus = root / "Corpus"
            corpus.mkdir()
            (corpus / "keep.txt").write_text("existing", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Unknown"):
                combine_datasets(str(converted), str(corpus), force=True)
            self.assertEqual([p.name for p in corpus.iterdir()], ["keep.txt"])


class LicenseTests(unittest.TestCase):
    # Licences as listed on each dataset's Zenodo record.
    ZENODO_LICENSES = {
        "DoxMem2": "CC-BY-4.0",
        "FER01": "CC-BY-4.0",
        "FER02": "CC-BY-4.0",
        "FSS6B": "CC-BY-4.0",
        "LI": "CC-BY-4.0",
        "LSOA": "CC-BY-4.0",
        "PIT1": "CC-BY-4.0",
        "PIT2": "CC-BY-4.0",
        "PubFe": "CC-BY-4.0",
        "SC4B": "CC-BY-SA-4.0",
        "VC1F": "CC-BY-4.0",
        "VC7B": "CC-BY-4.0",
        "ViS": "CC-BY-4.0",
    }

    def test_descriptor_licenses_match_zenodo(self):
        for dataset, expected in self.ZENODO_LICENSES.items():
            self.assertEqual(dataset_license(dataset), expected, dataset)

    def test_corpus_license(self):
        self.assertEqual(corpus_license(["FER01", "FER02"]), "CC-BY-4.0")
        self.assertEqual(corpus_license(["FER01", "SC4B"]), "CC-BY-SA-4.0")
        self.assertEqual(corpus_license(["SC4B"]), "CC-BY-SA-4.0")


if __name__ == "__main__":
    unittest.main()
