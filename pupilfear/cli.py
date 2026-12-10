"""Command-line interface for building the PupilFear corpus."""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from . import DESCRIPTORS_ROOT
from .convert.combine_datasets import combine_datasets, convert_dataset
from .convert.corpus_overview import get_corpus_overview
from .download import DOWNLOADABLE_DATASETS, download_dataset
from .helpers import create_bidsignore


SUPPORTED_DATASETS = tuple(
    sorted(
        path.stem.removeprefix("dataset_descriptor_")
        for path in DESCRIPTORS_ROOT.glob("dataset_descriptor_*.json")
    )
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pupilfear",
        description="Download, convert, quality-check, and combine PupilFear datasets.",
        epilog="Run 'pupilfear <command> --help' for command-specific options.",
    )
    commands = parser.add_subparsers(dest="command", required=True, title="commands")

    commands.add_parser("list", help="list supported dataset names")

    download = commands.add_parser(
        "download",
        help="download source datasets from Zenodo",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    download.add_argument(
        "datasets", nargs="+", choices=["all", *DOWNLOADABLE_DATASETS]
    )
    download.add_argument("--raw-dir", type=Path, default=Path("Datasets"))
    download.add_argument("--force", action="store_true")

    convert = commands.add_parser(
        "convert",
        help="convert downloaded datasets to BIDS",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    convert.add_argument("datasets", nargs="+", choices=["all", *SUPPORTED_DATASETS])
    convert.add_argument("--raw-dir", type=Path, default=Path("Datasets"))
    convert.add_argument(
        "--output-dir", type=Path, default=Path("Converted_Datasets")
    )
    convert.add_argument("--overwrite", action="store_true")
    convert.add_argument("--serial", action="store_true")
    convert.add_argument("--verbose", action="store_true")

    combine = commands.add_parser(
        "combine",
        help="combine converted datasets into a BIDS corpus",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    combine.add_argument("datasets", nargs="*", metavar="DATASET")
    combine.add_argument(
        "--input-dir", type=Path, default=Path("Converted_Datasets")
    )
    combine.add_argument("--output-dir", type=Path, default=Path("Corpus"))
    combine.add_argument("--force", action="store_true")
    combine.add_argument("--verbose", action="store_true")

    commands.add_parser("gaze-qc", help="generate gaze quality-control plots for a file or datasets")
    commands.add_parser("fix-gaze", help="recenter gaze coordinates")
    return parser


def _requested(values: list[str], available: tuple[str, ...]) -> list[str]:
    if values == ["all"]:
        return list(available)
    if "all" in values:
        raise ValueError("'all' cannot be combined with dataset names")
    if len(values) != len(set(values)):
        raise ValueError("Dataset names must not be repeated")
    unknown = sorted(set(values) - set(available))
    if unknown:
        raise ValueError("Unknown dataset(s): " + ", ".join(unknown))
    return values


def _convert_one(dataset: str, args: argparse.Namespace) -> None:
    convert_dataset(
        dataset,
        str(args.raw_dir.expanduser().resolve()),
        str(DESCRIPTORS_ROOT),
        str(args.output_dir.expanduser().resolve()),
        args.verbose,
        args.overwrite,
    )


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["gaze-qc"]:
        from .gaze_qc import main as gaze_qc_main

        return gaze_qc_main(argv[1:])
    if argv[:1] == ["fix-gaze"]:
        from .gaze_fix import main as gaze_fix_main

        return gaze_fix_main(argv[1:])

    args = _parser().parse_args(argv)
    try:
        if args.command == "list":
            for dataset in SUPPORTED_DATASETS:
                suffix = "" if dataset in DOWNLOADABLE_DATASETS else " (manual download)"
                print(dataset + suffix)
            return 0

        if args.command == "download":
            failed: list[str] = []
            for dataset in _requested(args.datasets, DOWNLOADABLE_DATASETS):
                try:
                    summary = download_dataset(dataset, args.raw_dir, args.force)
                    print(f"[{dataset}] {summary['status']}: {summary['output']}")
                except Exception as error:
                    failed.append(dataset)
                    print(f"[{dataset}] Failed: {error}", file=sys.stderr)
            return 1 if failed else 0

        if args.command == "convert":
            datasets = _requested(args.datasets, SUPPORTED_DATASETS)
            args.output_dir.mkdir(parents=True, exist_ok=True)
            failed: list[str] = []
            if args.serial or len(datasets) == 1:
                for dataset in datasets:
                    try:
                        _convert_one(dataset, args)
                    except Exception as error:
                        failed.append(dataset)
                        print(f"[{dataset}] Failed: {error}", file=sys.stderr)
            else:
                with ProcessPoolExecutor() as executor:
                    futures = {
                        executor.submit(_convert_one, dataset, args): dataset
                        for dataset in datasets
                    }
                    for future in as_completed(futures):
                        dataset = futures[future]
                        try:
                            future.result()
                        except Exception as error:
                            failed.append(dataset)
                            print(f"[{dataset}] Failed: {error}", file=sys.stderr)
            return 1 if failed else 0

        datasets = _requested(args.datasets, SUPPORTED_DATASETS) if args.datasets else None
        summary = combine_datasets(
            str(args.input_dir.expanduser().resolve()),
            str(args.output_dir.expanduser().resolve()),
            verbose=args.verbose,
            datasets=datasets,
            force=args.force,
        )
        overview = args.output_dir.expanduser().resolve() / "pupilbench_corpus_overview.csv"
        get_corpus_overview(str(args.output_dir.expanduser().resolve()), str(overview))
        create_bidsignore(args.output_dir, patterns=[overview.name])
        print(
            f"[Corpus] Complete: {summary['participants']} participants "
            f"from {summary['datasets']} datasets"
        )
        print(f"[Corpus] Output: {summary['output']}")
        return 0
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
