# PupilFear

<img src="docs/Logo_PupilFear.png" alt="PupilFear logo" align="right" height="150" hspace="10">
Continuous eyetracking data from N = 361 participants undergoing fear conditioning with different ISIs and different settings, combining data from 12 experiments.

## Description

PupilFear converts public fear-conditioning eyetracking datasets (including pupillometry) from the
[PsPM open data collection](https://bachlab.github.io/PsPM/opendata/) to the
[M-BIDS](https://github.com/bachlab/M-BIDS) format consistent with
[BIDS](https://bids.neuroimaging.io/), and can combine them into a single
corpus. The source datasets are downloaded from Zenodo.
Dataset-specific differences are defined in configuration. PupilFear also
includes tools to check and correct gaze data.

## Source datasets

| Dataset | Zenodo record | License |
|---|---|---|
| DoxMem2 | [10.5281/zenodo.3460921](https://doi.org/10.5281/zenodo.3460921) | CC-BY-4.0 |
| FER01 | [10.5281/zenodo.5650832](https://doi.org/10.5281/zenodo.5650832) | CC-BY-4.0 |
| FER02 | [10.5281/zenodo.5573760](https://doi.org/10.5281/zenodo.5573760) | CC-BY-4.0 |
| FSS6B | [10.5281/zenodo.7334479](https://doi.org/10.5281/zenodo.7334479) | CC-BY-4.0 |
| LI | [10.5281/zenodo.7477719](https://doi.org/10.5281/zenodo.7477719) | CC-BY-4.0 |
| LSOA | [10.5281/zenodo.3835557](https://doi.org/10.5281/zenodo.3835557) | CC-BY-4.0 |
| PIT1 | [10.5281/zenodo.2641734](https://doi.org/10.5281/zenodo.2641734) | CC-BY-4.0 |
| PIT2 | [10.5281/zenodo.2641738](https://doi.org/10.5281/zenodo.2641738) | CC-BY-4.0 |
| PubFe | [10.5281/zenodo.5573788](https://doi.org/10.5281/zenodo.5573788) | CC-BY-4.0 |
| SC4B | [10.5281/zenodo.5573810](https://doi.org/10.5281/zenodo.5573810) | CC-BY-SA-4.0 |
| VC7B | [10.5281/zenodo.5573833](https://doi.org/10.5281/zenodo.5573833) | CC-BY-4.0 |
| ViS | [10.5281/zenodo.4290767](https://doi.org/10.5281/zenodo.4290767) | CC-BY-4.0 |

## System requirements

1. Python 3.10 or newer
2. Enough disk space for the downloaded, converted and combined datasets

## Installation

Clone the repository and install the package:

```python
git clone https://github.com/bachlab/PupilFear.git
cd PupilFear
python -m pip install .
```

## Usage

Run the commands below from the repository root.
By default the data are
stored in `Datasets`, `Converted_Datasets` and `Corpus` in the current
directory.
Every location can be changed with command-line options.

### 1. Download the datasets

```python
pupilfear list
pupilfear download FER01

# or download every configured dataset
pupilfear download all
```

`--raw-dir` sets the directory in which the dataset folders are stored
(default: `Datasets`).

### 2. Convert to BIDS

```python
# convert them all
pupilfear convert all

# convert specific datasets
pupilfear convert DoxMem2 FER01 FER02 FSS6B LI LSOA PIT1 PIT2 PubFe SC4B VC7B ViS --verbose
```

3. Fix calibration issues

Calibration problems can make gaze data look shifted.
This can affect later preprocessing, for example with ``pspm_find_valid_fixations``.
To apply the correction to same participants as described in Heij, et al., (2027), use:

```python
# apply gaze fix to predefined participants (N=6)
pupilfear fix-gaze --input-dir "Z:\PupilFear\Converted Datasets"
```

To manually inspect gaze quality, run the QC command.
Do note that the estimator is rather conservative, so make sure to inspect manually.
```python
pupilfear gaze-gc --input-dir "Z:\PupilFear\Converted Datasets" --out "Z:\PupilFear\GazeQC"

```

Inspect the ``*.png`` images.
Replace or append recordings to ``pupilfear/gaze_fix_paths.py``:
```python
# files are relative to 'rootIn', e.g., 'Z:\PupilFear\Converted Datasets'
# wildcard extend to sessions, runs, eye-recording, etc.
GAZE_FIX_PATTERNS = {
    "DoxMem2": (
        "sub-15/ses-*/beh/sub-15_ses-*_physio.tsv.gz",
    ),
    "FER02": (
        "sub-48/ses-02/beh/sub-48_ses-02_task-fearconditioning_recording-eye1_physio.tsv.gz",
    ),
    "LSOA": (
        "sub-14/ses-*/beh/sub-14_ses-*_physio.tsv.gz",
        "sub-18/ses-*/beh/sub-18_ses-*_physio.tsv.gz",
    ),
    "SC4B": (
        "sub-09/ses-*/beh/sub-09_ses-*_physio.tsv.gz",
        "sub-10/ses-*/beh/sub-10_ses-*_physio.tsv.gz",
    ),
}
```

and run:
```python
pupilfear fix-gaze --input-dir "Z:\PupilFear\Converted Datasets"
```

Files are corrected in place. The JSON sidecar of each corrected file records the transformation, the script parameters and the shift values.

### 4. Create the Corpus

Optionally, first check the converted datasets with the
[BIDS validator](https://bids-standard.github.io/bids-validator/). Then
combine them:

```python
pupilfear combine --verbose
```

This creates the `Corpus` folder. Use `--force` only when an existing
non-empty Corpus should be replaced. Every folder in `Converted_Datasets` must
be one of the datasets listed above.

### Command help

```python
pupilfear download --help
pupilfear convert --help
pupilfear combine --help
pupilfear gaze-qc --help
pupilfear fix-gaze --help
```

## Source data and citation

PupilFear does not include any physiological data. Each dataset is downloaded
from its Zenodo record, and the record's license and citation apply to the
data. Every converted dataset lists its authors and Zenodo source in
`dataset_description.json`. Please cite the original datasets when you use
the converted data, and cite [Heij et al. (2026). preprint](https://osf.io/preprints/psyarxiv/nqwe5_v1) for the collection.

Converted datasets keep the license of their source dataset. A Corpus that
includes SC4B is licensed CC-BY-SA-4.0, because the ShareAlike terms of SC4B
apply to the combined data. A Corpus without SC4B is licensed CC-BY-4.0. The
`dataset_description.json` and `README` of the Corpus record this
automatically.

## Development

```python
python -m pip install -e ".[dev]"
python -m pytest
```

## License

PupilFear is licensed under the GNU Affero General Public License v3.0. See
[LICENSE](LICENSE).