"""Helpers for downloading, converting, validating, and repairing the corpus."""

from __future__ import annotations

import gzip
import io
import json
import math
import os
import re
from datetime import date
from pathlib import Path
from typing import List, Optional, Tuple, Union

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .convert.utils import get_data_from_keystring



zenodo_records = {
    "DoxMem2": "3460921",
    "FER01":   "5650832",
    "FER02":   "5573760",
    "FSS6B":   "7334479",
    "LI":      "7477719",
    "LSOA":    "3835557",
    "PIT1":    "2641734",
    "PIT2":    "2641738",
    "PubFe":   "5573788",
    "SC4B":    "5573810",
    "VC7B":    "5573833",
    "ViS":     "4290767",
    # "PsPM-FSS7B":   "6377103",
    # "PSPM-VC1F":    "3980838",
}



raw_datasets_download_links = {
    f"PsPM-{key}": f"https://zenodo.org/records/{val}/files/Data.zip?download=1"
    for key, val in zenodo_records.items()
}



readme_links = {
    f"PsPM-{key}": f"https://zenodo.org/records/{val}/files/README.txt?download=1"
    for key, val in zenodo_records.items()
}



BIDS_version = "1.1.0"



HED_Version = "8.2.0"



def print_msg(msg, verbose, flush=True, **kwargs):
    if verbose:
        print(msg, flush=flush, **kwargs)



def map_participants_tsv(input, filename=None):
    """
    Clean and map participants.tsv to valid BIDS format.
    - Renames 'gender' to 'sex'
    - Maps common gender values to BIDS-compliant values
    """
    
    if not isinstance(input, pd.DataFrame):
        if isinstance(input, str):
            input = Path(input)
        
        df = pd.read_csv(input, sep="\t")
    else:
        df = input.copy()

    # Rename gender -> sex (BIDS preferred)
    if "gender" in df.columns:
        df = df.rename(columns={"gender": "sex"})

    if "sex" not in df.columns:
        raise ValueError("No 'sex' or 'gender' column found.")

    # Mapping dictionary
    sex_mapper = {
        "male": "M",
        "m": "M",
        "M": "M",
        "1": "M",

        "female": "F",
        "f": "F",
        "w": "F",
        "F": "F",
        "2": "F",

        "other": "O",
        "o": "O",
        "nonbinary": "O",

        "na": "n/a",
        "n/a": "n/a",
        "nan": "n/a",
        "": "n/a"
    }

    df["sex"] = (
        df["sex"]
        .astype(str)
        .str.strip()
        .str.lower()
        .map(sex_mapper)
        .fillna("n/a")
    )

    if filename is not None:
        df.to_csv(filename, sep="\t", index=False)

    # check if json exists
    if isinstance(filename, (str, Path)):
        if isinstance(filename, str):
            filename = Path(filename)

        json_path = filename.with_suffix(".json")
        if json_path.exists():

            # load json
            metadata = load_json(json_path)

            # update metadata
            metadata["sex"] = {
                "Description": "Self-reported biological sex of the participant.",
                "Levels": {
                    "M": "Male",
                    "F": "Female",
                    "O": "Other",
                    "n/a": "Not available"
                }
            }

            # remove gender if present
            if "gender" in metadata:
                del metadata["gender"]

            save_json(json_path, metadata)
            
    return df



def create_bidsignore(
    bids_root,
    patterns=None,
    overwrite=False
):
    """
    Create or update a .bidsignore file in a BIDS dataset root.

    Parameters
    ----------
    bids_root : str or Path
        Path to the root of the BIDS dataset.
    patterns : list of str
        File names or glob patterns to ignore.
        Example: ["pupilbench_corpus_overview.csv", "*.log"]
    overwrite : bool
        If True, overwrite existing .bidsignore.
        If False, append new patterns only.
    """

    if patterns is None:
        patterns = []

    bids_root = Path(bids_root)
    bidsignore_path = bids_root / ".bidsignore"

    # Normalize patterns (remove leading slashes)
    patterns = [p.lstrip("/") for p in patterns]

    if overwrite or not bidsignore_path.exists():
        existing_patterns = set()
    else:
        with open(bidsignore_path, "r") as f:
            existing_patterns = set(
                line.strip() for line in f.readlines() if line.strip()
            )

    updated_patterns = existing_patterns.union(patterns)

    with open(bidsignore_path, "w") as f:
        for pattern in sorted(updated_patterns):
            f.write(pattern + "\n")

    print(f".bidsignore written to: {bidsignore_path}")



DESCRIPTORS_DIR = Path(__file__).resolve().parent / "descriptors"


def dataset_license(dataset: str) -> str:
    """Return the source licence recorded in a dataset descriptor."""
    descriptor = DESCRIPTORS_DIR / f"dataset_descriptor_{dataset}.json"
    if not descriptor.is_file():
        raise ValueError(f"No dataset descriptor for: {dataset}")
    license_id = load_json(descriptor).get("dataset_description", {}).get("License")
    if not license_id:
        raise ValueError(f"No licence recorded for dataset: {dataset}")
    return license_id


def corpus_license(datasets) -> str:
    """Return one licence that covers every dataset in a combined corpus."""
    licenses = {dataset_license(dataset) for dataset in datasets}
    if not licenses:
        raise ValueError("No datasets given")
    if len(licenses) == 1:
        return licenses.pop()
    # CC-BY material may be shared under CC-BY-SA, but not the reverse.
    if licenses <= {"CC-BY-4.0", "CC-BY-SA-4.0"}:
        return "CC-BY-SA-4.0"
    raise ValueError(
        "No single corpus licence covers: " + ", ".join(sorted(licenses))
    )


def _included_datasets(datasets=None) -> list[str]:
    if datasets is None:
        return [name.removeprefix("PsPM-") for name in raw_datasets_download_links]
    return list(datasets)


def create_dataset_description(
    bids_root: str,
    bids_version: str = "1.1.0",
    datasets=None,
):
    """
    Create a BIDS-compliant dataset_description.json for a consolidated
    pupillometry dataset following BEP020/BEP045.

    Parameters
    ----------
    bids_root : str or Path
        Path to the root folder of the final BIDS dataset.
    datasets : list of str, optional
        Names of the datasets in the corpus. Used for the source list and
        the corpus licence. Defaults to every downloadable dataset.
    """
    bids_root = Path(bids_root)
    bids_root.mkdir(parents=True, exist_ok=True)
    datasets = _included_datasets(datasets)

    dataset_description = {
        "Name": "BIDS Pupillometry Dataset (Consolidated from PsPM Public Datasets)",
        "BIDSVersion": str(bids_version),
        "DatasetType": "raw",

        # BIDS extensions for eye tracking and pupillometry
        "BIDSVersionExtension": ["BEP020", "BEP045"],

        "Authors": [
            "S. Kulkarni",
            "D.R. Bach",
            "J. Heij"
        ],

        "Acknowledgements": (
            "This dataset aggregates and converts multiple publicly "
            "available PsPM eye-tracking and pupillometry datasets "
            "into BIDS format following BEP020 and BEP045."
        ),

        "HowToAcknowledge": (
            "Please cite the original PsPM dataset creators and this "
            "consolidated BIDS dataset if used for research."
        ),

        "Funding": ["Add funding information here"],

        "GeneratedBy": [
            {
                "Name": "PsPM-to-BIDS Converter",
                "Version": "1.0.0",
                "CodeURL": "https://github.com/bachlab/PupilFear"
            }
        ],

        # Include all original PsPM datasets that were merged
        "SourceDatasets": [
            {
                "Name": name,
                "URL": url
            }
            for name, url in raw_datasets_download_links.items()
            if name.removeprefix("PsPM-") in datasets
        ],

        "License": corpus_license(datasets),

        "GeneratedDate": str(date.today()),

        "HEDVersion": HED_Version
    }

    output_file = bids_root / "dataset_description.json"
    with open(output_file, "w") as f:
        json.dump(dataset_description, f, indent=4)

    print(f"Created: {output_file}")



def create_readme(bids_root: str, bids_version: str = "1.1.0", datasets=None):
    """
    Create a human-readable README file for the consolidated
    BIDS pupillometry dataset.

    Parameters
    ----------
    bids_root : str or Path
        Path to the root folder of the final BIDS dataset.
    datasets : list of str, optional
        Names of the datasets in the corpus, used for the licence statement.
        Defaults to every downloadable dataset.
    """
    bids_root = Path(bids_root)
    bids_root.mkdir(parents=True, exist_ok=True)
    datasets = _included_datasets(datasets)
    license_id = corpus_license(datasets)
    license_lines = "\n".join(
        f"- {dataset}: {dataset_license(dataset)}" for dataset in sorted(datasets)
    )

    readme_text = f"""
BIDS Pupillometry Dataset
==========================

Overview
--------
This dataset consolidates multiple publicly available PsPM eye-tracking
and pupillometry datasets into a unified BIDS-compliant structure.

The dataset follows:
- BIDS Version {bids_version}
- BEP020 (Eye Tracking Extension)

Purpose
-------
The purpose of this dataset is to standardize previously published
PsPM datasets into a consistent format that supports interoperability,
reproducibility, and large-scale benchmarking.

Data Structure
--------------
- Raw eye-tracking data are stored in /sub-*/ses-*/eyetrack/
- Events files follow BIDS conventions
- Metadata are provided in JSON sidecars
- Participant-level metadata are stored in participants.tsv

Source Datasets
---------------
This dataset aggregates multiple publicly available PsPM datasets.
Please consult dataset_description.json for full provenance information,
including original download URLs.

Acknowledgement
---------------
If you use this dataset in research, please:
1. Cite the original PsPM dataset authors.
2. Cite this consolidated BIDS dataset.
3. Follow licensing terms of the original datasets.

License
-------
This consolidated dataset is distributed under {license_id}.
Each source dataset keeps its own licence:
{license_lines}

Generated On
------------
{date.today()}

"""

    output_file = bids_root / "README"
    output_file.write_text(readme_text.strip() + "\n", encoding="utf-8")

    print(f"Created: {output_file}")



def infer_recording_duration(df: pd.DataFrame, sampling_frequency: float) -> float:
    """
    Infer per-run RecordingDuration from timestamps.

    Rules:
    - Use max(timestamp) - min(timestamp) + 1/fs
      so duration reflects the full span including the last sample interval.
    - Ignore non-finite timestamps if present.
    """
    ts = pd.to_numeric(df["timestamp"], errors="coerce")
    ts = ts[np.isfinite(ts)]

    if ts.empty:
        raise ValueError("Cannot infer RecordingDuration: timestamp column has no finite values.")

    t0 = float(ts.iloc[0])
    t1 = float(ts.iloc[-1])

    # Prefer using the timestamp span; add one sample interval to include the last sample's coverage.
    dt = 1.0 / float(sampling_frequency)
    duration = (t1 - t0) + dt

    # Guard against negative/zero due to weird ordering
    return float(max(duration, 0.0))



ENIGMA_EVENT_NAMES = {"CSpr", "CSpu", "CSm", "USp", "USm", "USo"}



def add_event(
        df,
        ref_event=None,
        new_event=None,
        soa=None,
        duration=0.0,
        time_column="onset",
        duration_column="duration",
        event_column="event_type",
        hed_map=None,
    ):

    out = df.copy()
    if new_event not in set(out[event_column].astype(str).unique()):
        csm_rows = out.loc[out[event_column].astype(str) == ref_event].copy()
        if not csm_rows.empty:
            usm_rows = csm_rows.copy()
            usm_rows[time_column] = pd.to_numeric(usm_rows[time_column], errors="coerce") + float(soa)
            usm_rows[event_column] = new_event
            usm_rows["HED"] = hed_map.get(new_event, "n/a")

            if duration_column is not None and duration_column in usm_rows.columns:
                usm_rows[duration_column] = duration

            out = pd.concat([out, usm_rows], ignore_index=True)
            out = out.sort_values(by=[time_column], kind="mergesort").reset_index(drop=True)

    return out



def process_trial_data(
    df: pd.DataFrame,
    CS_type: str = "auditory",
    US_type: str = "electrical",
    event_column: str = "event_type",
    soa: Optional[Union[float, int]] = None,
    time_column: str = "onset",
    duration_column: Optional[str] = "duration",
    insert_usm: bool = True,
    insert_uso: bool = True
):
    if event_column not in df.columns:
        raise ValueError(f"Input df must contain '{event_column}'.")

    if insert_usm or insert_uso:
        if soa is None:
            raise ValueError("soa must be provided when insert_usm=True or insert_uso=True.")
        if time_column not in df.columns:
            raise ValueError(f"'{time_column}' is required to insert USm/USo events.")

    hed_map = build_hed_map(CS_type, US_type)

    out = df.copy()
    existing_labels = set(out[event_column].astype(str).unique())

    # Remap ONLY if data is not already in processed label space
    already_remapped = existing_labels.issubset(ENIGMA_EVENT_NAMES)
    if not already_remapped:
        ev = out[event_column].astype(str).tolist()
        remapped = ["n/a"] * len(ev)

        for i, event in enumerate(ev):
            e = event.strip()

            # US events (raw or already suffixed)
            if e == "US" or e.startswith("US"):
                remapped[i] = "USp"
                continue

            # CS events like CS1m, CS2p, CSm, CSp, etc.
            if e.startswith("CS"):
                # "m" anywhere at end => CS-
                if e.endswith(("m", "-")):
                    remapped[i] = "CSm"
                    continue

                # "p" at end => CS+
                if e.endswith(("p", "+")):
                    # reinforced if next event is US or USp
                    if i < len(ev) - 1 and str(ev[i + 1]).strip().startswith("US"):
                        remapped[i] = "CSpr"
                    else:
                        remapped[i] = "CSpu"
                    continue

            # otherwise leave as-is
            remapped[i] = e

        out[event_column] = remapped

    # Ensure HED is present/updated (works for both raw-remapped and already-remapped)
    out["HED"] = [hed_map.get(str(lbl), "n/a") for lbl in out[event_column].astype(str)]

    # Insert USm rows only if requested and not already present
    if insert_usm:
        out = add_event(
            out,
            ref_event="CSm",
            new_event="USm",
            soa=soa,
            time_column=time_column,
            duration_column=duration_column,
            hed_map=hed_map,
            duration=0.0
        )

    if insert_uso:
        out = add_event(
            out,
            ref_event="CSpu",
            new_event="USo",
            soa=soa,
            time_column=time_column,
            duration_column=duration_column,
            hed_map=hed_map,
            duration=0.0
        )

    # Levels dict for events.json
    levels_dict = {
        "CSpr": {
            "Description": "Conditioned stimulus (CS+) followed by US (reinforced)",
            "HED": hed_map.get("CSpr", "n/a"),
        },
        "CSpu": {
            "Description": "Conditioned stimulus (CS+) not followed by US (unreinforced)",
            "HED": hed_map.get("CSpu", "n/a"),
        },
        "CSm": {
            "Description": "Conditioned stimulus (CS-) never paired with US",
            "HED": hed_map.get("CSm", "n/a"),
        },
        "USp": {
            "Description": "Unconditioned aversive stimulus",
            "HED": hed_map.get("USp", "n/a"),
        },
        "USm": {
            "Description": "Timepoint where US would have occurred during CS- trials (no US delivered)",
            "HED": hed_map.get("USm", "n/a"),
        },
        "USo": {
            "Description": "Timepoint where US would have occurred during CS+ trials (no US delivered)",
            "HED": hed_map.get("USo", "n/a"),
        },        
    }
    
    return out, levels_dict



def infer_modalities_from_hed(levels_dict: dict):
    """
    Infer CS and US modalities from an existing levels_dict
    (like the one you printed).

    Returns
    -------
    cs_modality : str
    us_modality : str
    """

    # Reverse maps
    cs_reverse_map = {
        "Visual-presentation": "visual",
        "Auditory-presentation": "auditory",
        "Somatosensory-stimulation": "somatosensory",
    }

    us_reverse_map = {
        "Auditory-presentation": "auditory",
        "Somatosensory-stimulation": "electrical", 
    }

    # Infer CS modality
    cs_hed = levels_dict.get("CSm", {}).get("HED", "")
    cs_modality = None
    for hed_tag, mod_name in cs_reverse_map.items():
        if hed_tag in cs_hed:
            cs_modality = mod_name
            break

    if cs_modality is None:
        raise ValueError("Could not infer CS modality from HED.")

    # Infer US modality
    us_hed = (
        levels_dict.get("USp", {}).get("HED", "") or
        levels_dict.get("USm", {}).get("HED", "")
    )

    us_modality = None
    for hed_tag, mod_name in us_reverse_map.items():
        if hed_tag in us_hed:
            us_modality = mod_name
            break

    if us_modality is None:
        raise ValueError(f"Could not infer US modality from HED levels: {levels_dict.keys()}.")

    return cs_modality, us_modality



def build_hed_map(cs_modality: str, us_modality: str) -> dict:
    cs_mod = cs_modality.lower()
    us_mod = us_modality.lower()

    cs_mod_map = {
        "visual": "Visual-presentation",
        "auditory": "Auditory-presentation",
        "somatosensory": "Somatosensory-stimulation",
    }

    us_mod_map = {
        "auditory": "Auditory-presentation",
        "electrical": "Somatosensory-stimulation",
    }

    if cs_mod not in cs_mod_map:
        raise ValueError("CS modality must be visual, auditory, or somatosensory")

    if us_mod not in us_mod_map:
        raise ValueError("US modality must be auditory or electrical")

    cs_tag = cs_mod_map[cs_mod]
    us_tag = us_mod_map[us_mod]

    hed_map = {
        "CSpr": f"Sensory-event,{cs_tag},Experimental-condition/CS-plus,Experimental-condition/Reinforced",
        "CSpu": f"Sensory-event,{cs_tag},Experimental-condition/CS-plus,Experimental-condition/Unreinforced",
        "CSm":  f"Sensory-event,{cs_tag},Experimental-condition/CS-minus",
        "USp":  f"Sensory-event,{us_tag},Aversive-stimulus",
        "USm":  f"Experimental-condition/CS-minus,Experimental-condition/Expectation-violation,{us_tag}",
        "USo":  f"Experimental-condition/CS-plus,Experimental-condition/Unreinforced,Experimental-condition/Expectation-violation"
    }

    return hed_map



def _json_converter(obj):
    import numpy as np

    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.ndarray,)):
        return obj.tolist()
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return str(obj)



def ensure_timestamp(
        df: pd.DataFrame,
        fs: float,
        force: bool
    ) -> Tuple[pd.DataFrame, bool]:
    n = len(df)
    ts = np.arange(n, dtype=float) / fs

    if not force:
        col0 = pd.to_numeric(df.iloc[:, 0], errors="coerce")
        if col0.notna().all():
            diffs = col0.diff().dropna()
            if len(diffs) > 0 and abs(float(diffs.median()) - (1.0 / fs)) < 1e-6:
                return df, False

    df2 = df.copy()
    df2.insert(0, "__timestamp__", ts)
    df2 = df2[["__timestamp__"] + [c for c in df2.columns if c != "__timestamp__"]]
    df2.columns = range(df2.shape[1])
    return df2, True



def load_json(path) -> dict:
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8"))



def save_json(path, data: dict) -> None:
    path = Path(path)
    path.write_text(
        json.dumps(data, indent=4, default=_json_converter) + "\n",
        encoding="utf-8",
    )



def read_physio_tsv_headerless(path: Path) -> pd.DataFrame:
    return pd.read_csv(
        path,
        sep="\t",
        compression="infer",
        header=None,
        na_values=["n/a"],
        keep_default_na=True,
    )



def write_physio_tsv_gz_headerless(df: pd.DataFrame, out_path: Path) -> None:
    """
    Always writes .tsv.gz with:
      - headerless
      - na_rep='n/a'
      - gzip mtime=0
      - empty filename in gzip header
    """
    tmp = str(out_path) + ".tmp"

    with open(tmp, "wb") as raw:
        with gzip.GzipFile(
            fileobj=raw,
            mode="wb",
            mtime=0,
            filename="",  # removes GZIP_HEADER_FILENAME warning
        ) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as enc:
                df.to_csv(
                    enc,
                    sep="\t",
                    index=False,
                    header=False,
                    lineterminator="\n",
                    na_rep="n/a",
                )

    os.replace(tmp, out_path)



def infer_json_sidecar(tsv_path: Path) -> Path:
    name = tsv_path.name
    if name.endswith(".tsv.gz"):
        return tsv_path.with_name(name.replace(".tsv.gz", ".json"))
    if name.endswith(".tsv"):
        return tsv_path.with_name(name.replace(".tsv", ".json"))
    raise ValueError("Input must be .tsv or .tsv.gz")



def infer_output_tsv_gz(tsv_path: Path) -> Path:
    """
    Always return .tsv.gz path.
    """
    name = tsv_path.name
    if name.endswith(".tsv.gz"):
        return tsv_path
    if name.endswith(".tsv"):
        return tsv_path.with_name(name + ".gz")
    raise ValueError("Input must be .tsv or .tsv.gz")



def update_json_timestamp(meta: dict) -> None:
    if meta["Columns"][0] != "timestamp":
        meta["Columns"] = ["timestamp"] + meta["Columns"]

    meta.setdefault(
        "timestamp",
        {
            "LongName": "Time",
            "Description": "Time since start of recording",
            "Units": "s",
        },
    )



def reorder_columns(df: pd.DataFrame, meta: dict, desired: List[str]) -> pd.DataFrame:
    current = meta["Columns"]

    if sorted(current) != sorted(desired):
        raise ValueError(
            f"--reorder must be permutation of JSON Columns.\n"
            f"Current: {current}\nRequested: {desired}"
        )

    idx = [current.index(name) for name in desired]
    df2 = df.iloc[:, idx].copy()
    meta["Columns"] = desired
    return df2



def qc_gaze_flag(
    df: pd.DataFrame,
    screen_size,
    x_col="x_coordinate",
    y_col="y_coordinate",
    valid_mask=None,
    margin_px=10,
    # core thresholds
    outside_frac_thresh=0.05,          # >5% outside = suspicious
    central_q=0.95,                    # central 95% interval
    central_outside_thresh=0.0,        # allow no central spill (set >0 to relax)
    min_valid_samples=2000,
    # extra QC checks
    center_offset_frac_thresh=0.25,    # median too far from center (fraction of min(w,h))
    spread_iqr_frac_min=0.05,          # IQR too small (compressed)
    spread_iqr_frac_max=0.95,          # IQR too large (nearly full screen -> often bad mapping)
    swap_axes_check=True,
    flip_y_check=True,
    normalized_check=True,
    degrees_check=True,
    # plotting
    plot=False,
    gridsize=70,
    title=None,
    save_path=None,
    ax=None
):
    """
    Hardened gaze QC:
      - outside-of-bounds fraction
      - central mass interval outside
      - center-of-mass (median) offset
      - spread/IQR compression or overexpansion
      - detect likely normalized (0..1) coordinates
      - detect likely degrees units (small range)
      - heuristic swap-axes / flipped-Y checks (diagnostic, not always definitive)
    Returns diagnostics dict. Optionally plots.
    """
    w, h = map(float, screen_size)

    x = df[x_col].to_numpy(dtype=float)
    y = df[y_col].to_numpy(dtype=float)

    finite = np.isfinite(x) & np.isfinite(y)
    if valid_mask is None:
        valid = finite
    else:
        valid_mask = np.asarray(valid_mask).astype(bool)
        valid = finite & valid_mask

    n_valid = int(valid.sum())
    if n_valid < min_valid_samples:
        out = {"flag": False, "reason": ["insufficient_data"], "n_valid": n_valid}
        if plot:
            print("Not enough valid samples to plot reliably.")
        return out

    xv = x[valid]
    yv = y[valid]

    # --- bounds checks ---
    xmin, xmax = 0 - margin_px, (w - 1) + margin_px
    ymin, ymax = 0 - margin_px, (h - 1) + margin_px

    outside = (xv < xmin) | (xv > xmax) | (yv < ymin) | (yv > ymax)
    outside_frac = float(outside.mean())

    # --- central mass interval ---
    lo = (1.0 - central_q) / 2.0
    hi = 1.0 - lo
    x_lo, x_hi = np.quantile(xv, [lo, hi])
    y_lo, y_hi = np.quantile(yv, [lo, hi])

    central_outside = (
        (x_lo < xmin - central_outside_thresh) or
        (x_hi > xmax + central_outside_thresh) or
        (y_lo < ymin - central_outside_thresh) or
        (y_hi > ymax + central_outside_thresh)
    )

    # --- center offset check ---
    cx, cy = w / 2.0, h / 2.0
    medx, medy = float(np.median(xv)), float(np.median(yv))
    center_offset = float(np.hypot(medx - cx, medy - cy))
    center_offset_thresh = center_offset_frac_thresh * min(w, h)
    center_far = center_offset > center_offset_thresh

    # --- spread checks (IQR) ---
    iqr_x = float(np.quantile(xv, 0.75) - np.quantile(xv, 0.25))
    iqr_y = float(np.quantile(yv, 0.75) - np.quantile(yv, 0.25))
    iqr_x_frac = iqr_x / w
    iqr_y_frac = iqr_y / h

    spread_too_small = (iqr_x_frac < spread_iqr_frac_min) or (iqr_y_frac < spread_iqr_frac_min)
    spread_too_large = (iqr_x_frac > spread_iqr_frac_max) or (iqr_y_frac > spread_iqr_frac_max)

    # --- unit/scale heuristics ---
    # normalized: most samples in [0,1] or [0,1] +/- tiny noise
    norm_like = False
    if normalized_check:
        in01 = ((xv >= -0.05) & (xv <= 1.05) & (yv >= -0.05) & (yv <= 1.05)).mean()
        norm_like = in01 > 0.95

    # degrees-like: ranges of only a few tens (common for degrees)
    deg_like = False
    if degrees_check:
        xr = float(np.nanpercentile(xv, 99) - np.nanpercentile(xv, 1))
        yr = float(np.nanpercentile(yv, 99) - np.nanpercentile(yv, 1))
        deg_like = (xr < 100.0 and yr < 100.0 and (w > 300 and h > 300))

    # --- swap / flip diagnostics ---
    swap_axes_suspect = False
    flip_y_suspect = False

    if swap_axes_check:
        # if x range fits height better and y fits width better (common swap signature)
        x_range = float(np.nanpercentile(xv, 99.5) - np.nanpercentile(xv, 0.5))
        y_range = float(np.nanpercentile(yv, 99.5) - np.nanpercentile(yv, 0.5))
        # compare normalized by respective screen dims
        x_fit_w = abs((x_range / w) - 0.5)
        x_fit_h = abs((x_range / h) - 0.5)
        y_fit_h = abs((y_range / h) - 0.5)
        y_fit_w = abs((y_range / w) - 0.5)
        # heuristic: x "fits" height better and y "fits" width better
        swap_axes_suspect = (x_fit_h + y_fit_w) < (x_fit_w + y_fit_h) - 0.2

    if flip_y_check:
        # If median y is very close to top edge while task expects center-ish.
        # This is only a weak heuristic; keep it as "suspect", not definitive.
        flip_y_suspect = (abs(medy - (h - 1 - cy)) < abs(medy - cy)) and center_far

    # --- decide flag ---
    reasons = []
    if outside_frac > outside_frac_thresh:
        reasons.append(f"outside_frac>{outside_frac_thresh:.3f}")
    if central_outside:
        reasons.append(f"central_{int(central_q*100)}%_outside")
    if center_far:
        reasons.append(f"median_far_from_center>{center_offset_thresh:.1f}px")
    if spread_too_small:
        reasons.append(f"spread_iqr_too_small<{spread_iqr_frac_min:.2f}")
    if spread_too_large:
        reasons.append(f"spread_iqr_too_large>{spread_iqr_frac_max:.2f}")
    if norm_like:
        reasons.append("coords_look_normalized_0to1")
    if deg_like:
        reasons.append("coords_look_like_degrees")
    if swap_axes_suspect:
        reasons.append("swap_axes_suspect")
    if flip_y_suspect:
        reasons.append("flip_y_suspect")

    flag = len(reasons) > 0

    # --- plotting ---
    if plot:
        if ax is None:
            _, ax = plt.subplots(figsize=(7, 5))

        hb = ax.hexbin(
            xv, yv,
            gridsize=gridsize,
            extent=[0, w, 0, h],
            mincnt=1
        )

        # screen bounds
        ax.add_patch(plt.Rectangle((0, 0), w, h, fill=False, linewidth=2))

        # central interval rectangle
        ax.add_patch(
            plt.Rectangle(
                (x_lo, y_lo),
                max(1e-6, x_hi - x_lo),
                max(1e-6, y_hi - y_lo),
                fill=False,
                linestyle="--",
                linewidth=2
            )
        )

        # median point
        ax.scatter([medx], [medy], s=40, marker="x")

        ax.set_xlim(0, w)
        ax.set_ylim(0, h)
        ax.set_xlabel("X (px)")
        ax.set_ylabel("Y (px)")

        main_title = title if title is not None else "Gaze QC"
        subtitle = (
            f"outside={outside_frac:.3f} | "
            f"center_offset={center_offset:.1f}px | "
            f"IQRx={iqr_x_frac:.3f}, IQRy={iqr_y_frac:.3f}"
        )
        ax.set_title(main_title + ("\n" + subtitle), color=("red" if flag else "black"))

        # reason box
        txt = "OK" if not reasons else "FLAG:\n- " + "\n- ".join(reasons)
        ax.text(
            0.02, 0.98, txt,
            transform=ax.transAxes,
            va="top", ha="left",
            bbox=dict(boxstyle="round", alpha=0.15)
        )

        plt.colorbar(hb, ax=ax, label="Count")
        plt.tight_layout()

        if save_path is not None:
            plt.savefig(save_path, dpi=150)
            plt.close()

    return {
        "flag": bool(flag),
        "reason": reasons if reasons else ["ok"],
        "n_valid": n_valid,
        "outside_frac": outside_frac,
        "bounds_used": {"xmin": xmin, "xmax": xmax, "ymin": ymin, "ymax": ymax},
        "central_interval_x": (float(x_lo), float(x_hi)),
        "central_interval_y": (float(y_lo), float(y_hi)),
        "median_xy": (medx, medy),
        "center_xy": (cx, cy),
        "center_offset_px": center_offset,
        "iqr_frac_xy": (iqr_x_frac, iqr_y_frac),
        "normalized_like": bool(norm_like),
        "degrees_like": bool(deg_like),
        "swap_axes_suspect": bool(swap_axes_suspect),
        "flip_y_suspect": bool(flip_y_suspect),
        "minmax_x": (float(np.min(xv)), float(np.max(xv))),
        "minmax_y": (float(np.min(yv)), float(np.max(yv))),
    }



def gaze_pixel_to_mm(
        df: pd.DataFrame,
        screen_size_mm=(311.25, 249.09),
        screen_resolution_px=(1152, 864),
        center=False,
        overwrite=True
    ) -> pd.DataFrame:

    """
    Convert gaze coordinates from pixel units to millimeters using the physical screen size.

    This function performs a linear pixel-to-metric conversion for 2D gaze coordinates.
    It assumes that the gaze coordinates in `df[x_coordinate, y_coordinate]` are defined
    in a screen coordinate system where pixel (0,0) corresponds to the top-left of the
    active display area, and pixel values increase rightward (x) and downward (y).

    The conversion is performed by computing mm-per-pixel scaling factors separately
    for x and y based on the provided physical screen dimensions and the pixel
    resolution:

        mm_per_px_x = screen_width_mm  / screen_width_px
        mm_per_px_y = screen_height_mm / screen_height_px

    Then:

        x_mm = x_px * mm_per_px_x
        y_mm = y_px * mm_per_px_y

    Optionally, the function can also translate the coordinate system so that the
    origin is at the screen center instead of the top-left corner:

        x_mm_centered = x_mm - screen_width_mm/2
        y_mm_centered = y_mm - screen_height_mm/2

    This produces coordinates in a “centered mm” frame where (0,0) corresponds to
    the geometric center of the screen.

    Parameters
    ----------
    df : pandas.DataFrame
        Input data containing gaze coordinates in pixel units in columns:
        `x_coordinate` and `y_coordinate` (unless you adapt the column names).
    screen_size_mm : tuple(float, float)
        Physical screen size in millimeters as (width_mm, height_mm). This should
        reflect the actual active display area corresponding to the pixel coordinates.
    screen_resolution_px : tuple(int, int)
        Pixel resolution as (width_px, height_px) corresponding to the coordinate
        system of the gaze data (e.g., from EyeLink GAZE_COORDS).
    center : bool
        If True, recenter the converted mm coordinates so the screen center is (0,0).
        If False (default), the origin remains the top-left corner of the screen.
    overwrite : bool
        If True (default), overwrite `x_coordinate` and `y_coordinate` with the
        millimeter coordinates, and drop the temporary `x_mm`, `y_mm` columns.
        If False, keep `x_coordinate`/`y_coordinate` unchanged and add `x_mm`, `y_mm`.

    Returns
    -------
    pandas.DataFrame
        A copy of the input dataframe with gaze coordinates converted to millimeters.

    Notes
    -----
    - This conversion is a pure linear scaling (+ optional translation). It does not
      correct calibration drift, rotation, or non-linear distortions.
    - X/Y scaling are computed independently; if pixels are square and the physical
      dimensions are consistent with the resolution, mm_per_px_x ≈ mm_per_px_y.
    - The function does not clip values to screen bounds; it assumes the input data
      are valid within the pixel coordinate range.

    Comparison to PsPM (pspm_convert_gaze) in "millimeter mode"
    -----------------------------------------------------------
    When `pspm_convert_gaze` is used with:
        conversion.from   = 'pixel'
        conversion.target = 'mm'
        conversion.screen_width / screen_height set (mm)

    PsPM calls `pspm_convert_pixel2unit_core`, which:
      1) scales pixel coordinates to metric units using the provided screen lengths, and
      2) also converts/updates the *channel range* metadata accordingly.

    This Python function matches the essential *numerical scaling* step (pixel→mm),
    but differs in two ways:

      - Metadata/range handling:
        PsPM updates channel header.range consistently; this function does not update
        any external metadata unless you do so elsewhere.

      - Centering behavior:
        In PsPM, centering is primarily relevant when converting to degrees (visual
        angle), because degrees are defined relative to screen center. Your `center=True`
        option provides a centered-mm coordinate frame (useful, but not strictly the
        same as PsPM’s degree conversion pathway).

    If you want strict PsPM equivalence for pixel→mm, use:
      - center=False
      - consistent screen_size_mm and screen_resolution_px derived from the EyeLink
        coordinate system (GAZE_COORDS / DISPLAY_COORDS).
    """

    w_mm = screen_size_mm[0]
    h_mm = screen_size_mm[1]
    w_px, h_px = screen_resolution_px

    mm_per_px_x = w_mm / float(w_px)
    mm_per_px_y = h_mm / float(h_px)

    out = df.copy()
    
    out["x_mm"] = out["x_coordinate"].astype(float) * mm_per_px_x
    out["y_mm"] = out["y_coordinate"].astype(float) * mm_per_px_y

    if center:
        out["x_mm"] = out["x_mm"] - (w_mm / 2.0)
        out["y_mm"] = out["y_mm"] - (h_mm / 2.0)

    if overwrite:
        out["x_coordinate"] = out["x_mm"]
        out["y_coordinate"] = out["y_mm"]
        out.drop(["x_mm", "y_mm"], axis=1, inplace=True)

    return out



def fetch_gaze_info_from_mat(
        dataset_info: dict,
        pupil_data_mat:dict
    ):

    eye_src = dataset_info["pupil_data"]["infos"]["source"]
    if dataset_info["dataset_name"] != "VC1F":

        gaze_x_min = get_data_from_keystring(
            pupil_data_mat,
            eye_src["gaze_coords"]["xmin"],
        )
        gaze_x_max = get_data_from_keystring(
            pupil_data_mat,
            eye_src["gaze_coords"]["xmax"],
        )
        gaze_y_min = get_data_from_keystring(
            pupil_data_mat,
            eye_src["gaze_coords"]["ymin"],
        )
        gaze_y_max = get_data_from_keystring(
            pupil_data_mat,
            eye_src["gaze_coords"]["ymax"],
        )

        # this is in EyeLink's coordinate system, which may be different from the defined
        # ScreenResolution (Cogent & Eyelink don't talk to one another, it seems)
        GazeRange = {
            "xmin": int(gaze_x_min),
            "ymin": int(gaze_y_min),
            "xmax": int(gaze_x_max),
            "ymax": int(gaze_y_max),
        }

        # add +1 for pixel-based tracking
        screen_resolution = [int(gaze_x_max+1), int(gaze_y_max+1)]

    else:

        gaze_x_min = 0
        gaze_x_max = dataset_info["experiment_setup"]["ScreenSize"][0]
        gaze_y_min = 0
        gaze_y_max = dataset_info["experiment_setup"]["ScreenSize"][1]

        GazeRange = {
            "xmin": 0,
            "ymin": 0,
            "xmax": gaze_x_max,
            "ymax": gaze_y_max,
        }

        # define in millimeters
        screen_resolution = [gaze_x_max, gaze_y_max]

    return GazeRange, screen_resolution



def correct_to_fixation(
    df,
    screen_mm,
    x_col="x_coordinate",
    y_col="y_coordinate",
    radius_mm=30,
    return_shift=True,
):
    """
    Robustly recenters gaze coordinates to screen fixation.

    Parameters
    ----------
    df : pandas.DataFrame
        Dataframe containing gaze coordinates in mm.
    screen_mm : tuple(float, float)
        Physical screen size in mm (W, H).
    x_col, y_col : str
        Column names for gaze coordinates.
    radius_mm : float
        Radius (in mm) used to select central fixation cluster.
    return_shift : bool
        Whether to return (dx, dy) along with dataframe.

    Returns
    -------
    df_corr : pandas.DataFrame
        Corrected dataframe.
    (dx, dy) : tuple (optional)
        Estimated correction shift in mm.
    """

    W, H = screen_mm
    cx, cy = W / 2.0, H / 2.0

    df_corr = df.copy()

    x = df_corr[x_col].to_numpy(dtype=float)
    y = df_corr[y_col].to_numpy(dtype=float)

    # Robust overall center estimate
    mx = np.nanmedian(x)
    my = np.nanmedian(y)

    # Select points within radius of cluster center
    mask = (
        np.isfinite(x)
        & np.isfinite(y)
        & ((x - mx) ** 2 + (y - my) ** 2 <= radius_mm**2)
    )

    if np.sum(mask) < 10:
        raise ValueError("Not enough fixation samples inside radius.")

    # Compute shift
    dx = np.nanmedian(x[mask]) - cx
    dy = np.nanmedian(y[mask]) - cy

    # Apply correction
    x_corr = x - dx
    y_corr = y - dy

    # Clip to screen bounds
    x_corr = np.clip(x_corr, 0, W)
    y_corr = np.clip(y_corr, 0, H)

    df_corr[x_col] = x_corr
    df_corr[y_col] = y_corr

    if return_shift:
        return df_corr, (dx, dy)
    else:
        return df_corr



def _find_events_json(in_file: str) -> str:
    """
    Given ..._recording-eye1_physio.tsv.gz, find the sibling events json:
      <prefix up to _task-...>_events.json
    """
    import re
    p = Path(in_file)
    m = re.search(r"^(.*?_task-[^_./\\]+)", p.as_posix())
    if not m:
        raise ValueError("Could not find task stem in filename (expected ..._task-<name>...).")
    stem = m.group(1)
    events_json = stem + "_events.json"
    if not os.path.exists(events_json):
        raise FileNotFoundError(f"Event json does not exist: {events_json}")
    return events_json



def correct_to_fixation_hist_peak(
    df,
    screen_mm,
    x_col="x_coordinate",
    y_col="y_coordinate",
    bin_size_mm=2.0,
    return_shift=True,
):
    """
    Recenters gaze coordinates to screen fixation using a 2D histogram-peak (mode) estimator.

    This method estimates the fixation location as the densest region of gaze samples
    in physical screen space (millimeters) and applies a rigid translation so that
    this fixation cluster aligns with the geometric center of the screen.

    Rationale
    ---------
    During fixation tasks, the majority of gaze samples cluster around a central
    fixation target. However, global statistics such as the mean or median can be
    biased by:
        - saccades to stimuli
        - asymmetric exploration
        - blinks or signal dropouts
        - drift or calibration offsets

    Instead of using a global median, this method estimates the fixation location
    as the statistical *mode* of the 2D gaze distribution using a coarse spatial
    histogram. The bin with the highest sample count is taken as the fixation
    cluster center.

    Method
    ------
    1. Extract valid (finite) gaze samples in millimeters.
    2. Construct a 2D histogram over the full physical screen extent with
       square bins of size `bin_size_mm`.
    3. Identify the histogram bin with the maximum count (density peak).
    4. Compute the center of that bin (fx, fy).
    5. Compute the geometric screen center (cx, cy) = (W/2, H/2).
    6. Compute translation shift:
           dx = fx - cx
           dy = fy - cy
    7. Apply rigid translation:
           x' = clip(x - dx, 0, W)
           y' = clip(y - dy, 0, H)

    This is a pure translational correction (no rotation or scaling).

    Parameters
    ----------
    df : pandas.DataFrame
        Gaze dataframe with coordinates in millimeters.
    screen_mm : tuple(float, float)
        Physical screen size in millimeters as (width_mm, height_mm).
    x_col : str
        Column name containing horizontal gaze coordinates (mm).
    y_col : str
        Column name containing vertical gaze coordinates (mm).
    bin_size_mm : float
        Size of square bins used in histogram estimation (mm).
        Typical values: 2–5 mm.
        Smaller bins increase spatial precision but may increase noise sensitivity.
    return_shift : bool
        If True, also return the applied translation (dx, dy).

    Returns
    -------
    df_corr : pandas.DataFrame
        Copy of input dataframe with corrected gaze coordinates.
    (dx, dy) : tuple of float
        Translation shift applied in millimeters (optional).

    Assumptions
    -----------
    - Gaze coordinates are already expressed in physical screen space (mm).
    - The dominant cluster corresponds to fixation.
    - The physical screen size is correctly specified.
    - No rotation or scaling errors are present (only translation drift).

    Limitations
    -----------
    - If fixation is not the dominant gaze state, the method may center
      on a task-relevant stimulus instead.
    - Very small bin sizes can overfit noise.
    - Does not correct non-linear distortions or gain errors.

    Notes
    -----
    This method is robust to asymmetric outliers and saccadic excursions
    because it relies on the distribution mode rather than mean/median.
    It is particularly suitable for large fixation-heavy datasets.
    """

    W, H = screen_mm
    cx, cy = W / 2.0, H / 2.0

    df_corr = df.copy()

    x = df_corr[x_col].to_numpy()
    y = df_corr[y_col].to_numpy()

    # Remove invalid samples
    mask = np.isfinite(x) & np.isfinite(y)
    x = x[mask]
    y = y[mask]

    # Define histogram bins
    x_bins = np.arange(0, W + bin_size_mm, bin_size_mm)
    y_bins = np.arange(0, H + bin_size_mm, bin_size_mm)

    H2d, x_edges, y_edges = np.histogram2d(x, y, bins=[x_bins, y_bins])

    # Find peak bin
    peak_idx = np.unravel_index(np.argmax(H2d), H2d.shape)

    # Convert bin index to center coordinate
    fx = (x_edges[peak_idx[0]] + x_edges[peak_idx[0] + 1]) / 2
    fy = (y_edges[peak_idx[1]] + y_edges[peak_idx[1] + 1]) / 2

    # Compute shift
    dx = fx - cx
    dy = fy - cy

    # Apply correction
    df_corr[x_col] = np.clip(df_corr[x_col] - dx, 0, W)
    df_corr[y_col] = np.clip(df_corr[y_col] - dy, 0, H)

    if return_shift:
        return df_corr, (dx, dy)
    else:
        return df_corr



def estimate_screen_dimensions(diagonal_inch, width_px, height_px):
    """
    Estimate physical screen width and height (in mm)
    from true diagonal (inches) and resolution (pixels).
    """

    # Convert diagonal to mm
    diagonal_mm = diagonal_inch * 25.4

    # Aspect ratio
    r = width_px / height_px

    # Compute height in mm
    height_mm = diagonal_mm / math.sqrt(r**2 + 1)

    # Compute width in mm
    width_mm = r * height_mm

    return width_mm, height_mm
