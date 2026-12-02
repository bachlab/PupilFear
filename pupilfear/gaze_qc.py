#!/usr/bin/env python3
"""
gaze_qc_plot.py

CLI wrapper to generate a high-quality gaze QC plot from a BIDS-like physio.tsv.gz file.
Assumes project utilities already exist:
  - load_json
  - read_physio_tsv_headerless
  - qc_gaze_flag

Example:
  pupilfear gaze-qc "path/to/sub-03_ses-01_task-fearconditioning_recording-eye1_physio.tsv.gz" \
    --out "sub-03_ses-01_eye1_gaze_qc.png"
"""

from __future__ import annotations

import argparse
import os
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
        description="Generate gaze QC plot from physio.tsv.gz + sidecar json and events json."
    )
    ap.add_argument("in_file", help="Input physio TSV.GZ file (e.g., ..._recording-eye1_physio.tsv.gz)")
    ap.add_argument(
        "--out",
        default=None,
        help="Output image path (PNG). Default: alongside input with _gaze_qc.png suffix.",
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

    args = ap.parse_args(argv)

    in_file = args.in_file
    if not os.path.exists(in_file):
        raise FileNotFoundError(f"{in_file} does not exist.")

    # Sidecar JSON for physio file
    in_json = in_file.replace("tsv.gz", "json")
    if not os.path.exists(in_json):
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
    plt.close("all")
    plt.rcParams["savefig.dpi"] = args.dpi
    plt.rcParams["figure.dpi"] = args.dpi

    fig, ax = plt.subplots(figsize=tuple(args.figsize), dpi=args.dpi)

    # Run QC + plot
    out_path = args.out or _default_out_path(in_file)
    res = qc_gaze_flag(
        eye1,
        screen_size=screen_mm,
        margin_px=margin_px_equiv_mm,
        outside_frac_thresh=args.outside_frac_thresh,
        spread_iqr_frac_min=args.spread_iqr_frac_min,
        plot=True,
        ax=ax,
        title=title,
        save_path=out_path
    )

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
