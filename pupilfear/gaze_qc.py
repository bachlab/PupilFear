#!/usr/bin/env python3
"""
gaze_qc.py

Generate gaze QC plots for a BIDS-like physio file or a directory of datasets.
Assumes project utilities already exist:
  - load_json
  - read_physio_tsv_headerless
  - qc_gaze_flag

Example:
  pupilfear gaze-qc sub-03_ses-01_task-fearconditioning_recording-eye1_physio.tsv.gz
  pupilfear gaze-qc --input-dir Converted_Datasets
  pupilfear gaze-qc --input-dir Converted_Datasets DatasetA DatasetB --out Gaze_QC
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt

def _default_out_path(in_file: str) -> str:
    p = Path(in_file)
    # Put output next to input by default, change suffix
    base = p.name
    if base.endswith(".tsv.gz"):
        base = base[:-7]
    return str(p.with_name(base + "_gaze_qc.png"))



def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Generate gaze QC plots for a recording or converted datasets."
    )
    ap.add_argument(
        "inputs", nargs="*", metavar="FILE_OR_DATASET",
        help="One physio TSV.GZ file, or dataset folder names when using --input-dir.",
    )
    ap.add_argument(
        "--input-dir", type=Path,
        help="Search this directory recursively for eye recordings. Dataset names restrict the search to matching subfolders.",
    )
    ap.add_argument(
        "--out",
        type=Path,
        help=(
            "Output directory in batch mode, with one folder per dataset when scanning a dataset root. "
            "In single-file mode, use an image path or an existing directory. "
            "Defaults to saving plots alongside recordings."
        ),
    )
    ap.add_argument("--dpi", type=int, default=300, help="Output DPI (default: 300)")
    ap.add_argument("--figsize", type=float, nargs=2, default=(7.5, 6.0),
                    metavar=("W", "H"), help="Figure size in inches (default: 7.5 6.0)")
    ap.add_argument("--title", default=None, help="Plot title override")
    ap.add_argument("--outside-frac-thresh", type=float, default=0.05)
    ap.add_argument("--spread-iqr-frac-min", type=float, default=0.01)
    ap.add_argument(
        "--margin-mm",
        type=float,
        default=None,
        help="Override margin in mm (otherwise uses 10px converted to mm).",
    )
    ap.add_argument(
        "--margin-px",
        type=float,
        default=None,
        help="Override margin in px (otherwise uses 10px). Ignored if --margin-mm is set.",
    )

    args = ap.parse_intermixed_args(argv)
    out = args.out.expanduser() if args.out is not None else None

    if args.input_dir is None:
        if len(args.inputs) != 1:
            ap.error("provide one physio TSV.GZ file or use --input-dir")
        in_file = args.inputs[0]
        if out is not None and out.is_dir():
            out = out / Path(_default_out_path(in_file)).name
        return _plot_file(in_file, args, str(out) if out is not None else None)

    root = args.input_dir.expanduser()
    if not root.is_dir():
        ap.error(f"Input directory does not exist: {root}")
    if out is not None and out.exists() and not out.is_dir():
        ap.error(f"Batch output must be a directory: {out}")

    if args.inputs and args.inputs != ["all"]:
        if "all" in args.inputs:
            ap.error("'all' cannot be combined with dataset names")
        subdirs = {path.name: path for path in root.iterdir() if path.is_dir()}
        unknown = sorted(set(args.inputs) - subdirs.keys())
        if unknown:
            ap.error(f"Unknown dataset folder(s) under {root}: {', '.join(unknown)}")
        dataset_dirs = [subdirs[name] for name in dict.fromkeys(args.inputs)]
    else:
        dataset_dirs = [root]
    return _plot_datasets(root, dataset_dirs, out, args)


def _plot_datasets(
    root: Path, dataset_dirs: list[Path], out: Path | None, args: argparse.Namespace
) -> int:
    plotted = 0
    failed = 0
    empty = 0
    has_dataset_description = (root / "dataset_description.json").is_file()
    output_counts: Counter[Path] = Counter()
    for dataset_dir in dataset_dirs:
        recordings = sorted(
            path for path in dataset_dir.rglob("*_recording-eye*_physio.tsv.gz")
            if path.is_file()
        )
        if not recordings:
            print(f"No eye recordings found under {dataset_dir}", file=sys.stderr)
            empty += 1
        for path in recordings:
            try:
                out_path = None
                if out is not None:
                    output_dir = out
                    if dataset_dir != root:
                        output_dir = out / dataset_dir.name
                    elif not has_dataset_description:
                        relative = path.relative_to(root)
                        first = relative.parts[0]
                        if len(relative.parts) > 1 and not (
                            first.startswith(("sub-", "ses-")) or first == "physio"
                        ):
                            output_dir = out / first

                    output_dir.mkdir(parents=True, exist_ok=True)
                    output = output_dir / Path(_default_out_path(str(path))).name
                    output_counts[output] += 1
                    duplicate = output_counts[output]
                    if duplicate > 1:
                        output = output.with_name(f"{output.stem}.{duplicate}{output.suffix}")
                    out_path = str(output)
                _plot_file(str(path), args, out_path)
            except (OSError, ValueError, KeyError) as error:
                print(f"Failed to plot {path}: {error}", file=sys.stderr)
                failed += 1
            else:
                plotted += 1

    print(f"Plotted {plotted} of {plotted + failed} eye recordings.")
    return int(bool(failed or empty))


def _plot_file(in_file: str, args: argparse.Namespace, out_path: str | None = None) -> int:
    in_path = Path(in_file)
    if not in_path.is_file():
        raise FileNotFoundError(f"{in_file} does not exist.")

    # Sidecar JSON for physio file
    in_json = str(in_path.with_name(in_path.name.removesuffix(".tsv.gz") + ".json"))
    if not Path(in_json).is_file():
        raise FileNotFoundError(f"Sidecar json does not exist: {in_json}")

    # Import your project utilities (assumed to exist)
    # If they live in a local module, replace these imports accordingly.
    from pupilfear.helpers import (
        load_json,
        read_physio_tsv_headerless,  # noqa: F401
        qc_gaze_flag,
        _find_events_json
    )

    json_data = load_json(in_json)
    eye1 = read_physio_tsv_headerless(in_file)

    # Set columns from sidecar json
    cols = json_data.get("Columns")
    if not cols:
        raise KeyError(f"No 'Columns' field found in sidecar json: {in_json}")
    eye1.columns = cols

    # Events json holds screen info
    events_json = _find_events_json(in_file)
    ev = load_json(events_json)

    stim = ev.get("StimulusPresentation", {})
    screen_mm = stim.get("ScreenSize")
    screen_px = stim.get("ScreenResolution")

    if not screen_mm or not screen_px:
        raise KeyError(
            f"Missing StimulusPresentation.ScreenSize/ScreenResolution in {events_json}"
        )

    # Margin: default mimics your logic (10 px converted to mm via mm/px on x-axis)
    if args.margin_mm is not None:
        margin_px_equiv_mm = args.margin_mm
    else:
        margin_px = args.margin_px if args.margin_px is not None else 10.0
        mm_per_px_x = float(screen_mm[0]) / float(screen_px[0])
        margin_px_equiv_mm = margin_px * mm_per_px_x

    # Title
    title = args.title
    if title is None:
        # Try to parse sub/ses/recording quickly; fallback to filename
        title = Path(in_file).stem.replace("_physio", "")

    # Ensure high-quality output
    plt.rcParams["savefig.dpi"] = args.dpi
    plt.rcParams["figure.dpi"] = args.dpi

    fig, ax = plt.subplots(figsize=tuple(args.figsize), dpi=args.dpi)

    # Run QC + plot
    out_path = out_path or _default_out_path(in_file)
    try:
        res = qc_gaze_flag(
            eye1,
            screen_size=screen_mm,
            margin_px=margin_px_equiv_mm,
            outside_frac_thresh=args.outside_frac_thresh,
            spread_iqr_frac_min=args.spread_iqr_frac_min,
            plot=True,
            ax=ax,
            title=title,
            save_path=out_path,
        )
    finally:
        plt.close(fig)

    # Print result summary to stdout
    flag = res.get("flag")
    reason = res.get("reason")

    print(f"Saved: {out_path}")

    # ANSI styles
    BOLD = "\033[1m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    RESET = "\033[0m"

    if not flag:
        print(f"{BOLD}{GREEN}QC flag: {flag} | reason: {reason}{RESET}")
    else:
        print(f"{BOLD}{RED}QC flag: {flag} | reason: {reason}{RESET}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
