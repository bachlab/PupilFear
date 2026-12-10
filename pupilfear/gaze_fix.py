#!/usr/bin/env python3
"""
pf_fix_gaze.py

Fix gaze coordinates by shifting the densest (histogram-peak) fixation cluster
to screen center, using ScreenSize from the paired *_events.json.

Input:  a BIDS-like ..._physio.tsv.gz or a root of converted datasets
Output: corrected ..._physio.tsv.gz (default: in place)
        and optionally a small JSON sidecar with the applied shift.
"""

from __future__ import annotations

import os
import copy
import argparse
import sys
from pathlib import Path

from pupilfear.gaze_fix_paths import GAZE_FIX_PATTERNS
from pupilfear.helpers import (
    load_json,
    save_json,
    _find_events_json,
    read_physio_tsv_headerless,
    correct_to_fixation_hist_peak,
    write_physio_tsv_gz_headerless
)

def _same_path(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except Exception:
        # Windows/network paths sometimes fail samefile; fallback
        return os.path.abspath(a) == os.path.abspath(b)


def _append_processing_step(sidecar: dict, step: dict) -> dict:
    """
    Add a BIDS-friendly processing step record to a sidecar JSON dict.
    """
    if "Processing" not in sidecar or sidecar["Processing"] is None:
        sidecar["Processing"] = []
    if not isinstance(sidecar["Processing"], list):
        # If someone stored it as a dict/string, normalize to list
        sidecar["Processing"] = [sidecar["Processing"]]
    sidecar["Processing"].append(step)
    return sidecar


def default_out_path(in_file: str) -> str:
    p = Path(in_file)
    name = p.name
    if name.endswith(".tsv.gz"):
        base = name[:-7]
        return str(p.with_name(base + "_fixcorr.tsv.gz"))
    return str(p.with_name(p.stem + "_fixcorr.tsv.gz"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fix gaze coordinates by histogram-peak fixation centering.")
    inputs = ap.add_mutually_exclusive_group(required=True)
    inputs.add_argument("in_file", nargs="?", help="Input physio TSV.GZ")
    inputs.add_argument(
        "--input-dir", type=Path,
        help="Root containing converted dataset folders. Correct configured files in place.",
    )
    ap.add_argument("--out", help="Output TSV.GZ for single-file mode (default: correct in place)")
    ap.add_argument("--bin-size-mm", type=float, default=2.0, help="2D histogram bin size in mm (default: 2.0)")
    ap.add_argument("--x-col", default="x_coordinate", help="X column name (default: x_coordinate)")
    ap.add_argument("--y-col", default="y_coordinate", help="Y column name (default: y_coordinate)")
    ap.add_argument("--write-shift-json", action="store_true", help="Write <out>.shift.json with dx/dy info")
    ap.add_argument("--dry-run", action="store_true", help="List selected recordings without applying corrections")
    args = ap.parse_args(argv)

    if args.input_dir is None:
        return _fix_file(args.in_file, args)
    if args.out is not None:
        ap.error("--out requires a single input file")
    return _fix_batch(args.input_dir.expanduser(), args)


def _fix_batch(root: Path, args: argparse.Namespace) -> int:
    if not root.is_dir():
        print(f"Input directory does not exist: {root}", file=sys.stderr)
        return 1

    files = set()
    for dataset, patterns in GAZE_FIX_PATTERNS.items():
        for pattern in patterns:
            relative_pattern = f"{dataset}/{pattern}"
            matches = {path for path in root.glob(relative_pattern) if path.is_file()}
            if not matches:
                print(f"No match: {relative_pattern}", file=sys.stderr)
            files.update(matches)

    if not files:
        print(f"No configured recordings found under {root}", file=sys.stderr)
        return 1

    failed = 0
    for path in sorted(files):
        try:
            _fix_file(str(path), args)
        except (OSError, ValueError, KeyError) as error:
            failed += 1
            print(f"Failed to correct {path}: {error}", file=sys.stderr)

    action = "Would correct" if args.dry_run else "Corrected"
    print(f"{action} {len(files) - failed} of {len(files)} matched recordings.")
    return int(failed > 0)


def _fix_file(in_file: str, args: argparse.Namespace) -> int:
    if not os.path.exists(in_file):
        raise FileNotFoundError(f"Input does not exist: {in_file}")

    out_file = args.out or in_file
    if args.dry_run:
        if args.out:
            print(f"Would correct {in_file} and write {out_file}")
        else:
            print(f"Would correct in place: {in_file}")
        return 0

    # Sidecar with Columns
    in_json = str(Path(in_file).with_suffix("").with_suffix(".json"))
    if not os.path.exists(in_json):
        raise FileNotFoundError(f"Sidecar json does not exist: {in_json}")

    # Read TSV + set columns
    meta = load_json(in_json)
    df = read_physio_tsv_headerless(in_file)
    cols = meta.get("Columns")
    if not cols:
        raise KeyError(f"Sidecar json missing Columns: {in_json}")
    df.columns = cols

    # Find events json and get screen size
    events_json = _find_events_json(in_file)
    ev = load_json(events_json)

    # find screen representation
    stim = ev.get("StimulusPresentation", {})
    screen_mm = stim.get("ScreenSize")
    if not screen_mm or len(screen_mm) != 2:
        raise KeyError(f"Missing/invalid StimulusPresentation.ScreenSize in {events_json}")

    screen_mm = (float(screen_mm[0]), float(screen_mm[1]))

    # correct with histogram matching
    df_corr, (dx, dy) = correct_to_fixation_hist_peak(
        df,
        screen_mm=screen_mm,
        bin_size_mm=args.bin_size_mm,
        x_col=args.x_col,
        y_col=args.y_col,
    )

    write_physio_tsv_gz_headerless(df_corr, out_file)

    print(f"Saved corrected TSV: {out_file}")
    print(f"Applied shift (mm): dx={dx:.4f}, dy={dy:.4f} (subtracting these from x/y)")

    # Update the sidecar JSON that corresponds to the physio file
    if not _same_path(in_file, out_file):
        out_json = str(Path(out_file).with_suffix("").with_suffix(".json"))
    else:
        out_json = in_json

    sidecar = copy.deepcopy(meta)  # already loaded from in_json
    processing_step = {
        "Name": "FixationRecentering",
        "Description": (
            "Gaze coordinates were shifted so the densest (2D histogram peak) fixation cluster "
            "aligns with the center of the physical screen."
        ),
        "Method": "HistogramPeakTranslation",
        "Software": {
            "Name": "pupilfear",
            "Script": "pf_fix_gaze.py",
        },
        "Parameters": {
            "BinSizeMm": float(args.bin_size_mm),
            "ScreenSizeMm": [float(screen_mm[0]), float(screen_mm[1])],
            "XColumn": args.x_col,
            "YColumn": args.y_col,
        },
        "Transform": {
            # Explicit BIDS-friendly fields
            "Type": "Translation",
            "Units": "mm",
            "dx": float(dx),
            "dy": float(dy),
            "Formula": "x' = clip(x - dx, 0, W); y' = clip(y - dy, 0, H)"
        },
        "SourceEventsJson": events_json,
    }

    sidecar = _append_processing_step(sidecar, processing_step)
    save_json(out_json, sidecar)
    print(f"Updated sidecar with processing step: {out_json}")

    if args.write_shift_json:
        save_json(f"{out_file}.shift.json", {"dx": float(dx), "dy": float(dy)})

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
