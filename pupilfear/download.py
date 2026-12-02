"""Download and safely extract configured PupilFear source datasets."""

from __future__ import annotations

import os
import shutil
import tempfile
import zipfile
from pathlib import Path

import requests

from .helpers import raw_datasets_download_links, readme_links


DOWNLOADABLE_DATASETS = tuple(
    sorted(name.removeprefix("PsPM-") for name in raw_datasets_download_links)
)


def _safe_extract(archive: Path, output_dir: Path) -> None:
    """Extract an archive after rejecting paths outside the destination."""
    root = output_dir.resolve()
    with zipfile.ZipFile(archive) as zip_file:
        for member in zip_file.infolist():
            destination = (root / member.filename).resolve()
            if destination != root and root not in destination.parents:
                raise ValueError(f"Unsafe path in ZIP archive: {member.filename}")
        zip_file.extractall(root)


def _flatten_data_directory(dataset_dir: Path) -> None:
    inner = dataset_dir / "Data"
    if not inner.is_dir():
        return
    for source in inner.iterdir():
        destination = dataset_dir / source.name
        if destination.exists():
            raise FileExistsError(
                f"Cannot flatten Data directory; destination exists: {destination}"
            )
        shutil.move(str(source), destination)
    inner.rmdir()


def _download_file(url: str, destination: Path) -> None:
    with requests.get(url, stream=True, timeout=120) as response:
        response.raise_for_status()
        with destination.open("wb") as output:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    output.write(chunk)


def download_dataset(
    dataset: str,
    raw_root: Path | str = Path("Datasets"),
    force: bool = False,
) -> dict[str, str]:
    """Download one dataset into ``raw_root/dataset``."""
    if dataset not in DOWNLOADABLE_DATASETS:
        raise ValueError(f"Dataset is not configured for download: {dataset}")

    raw_root = Path(raw_root).expanduser().resolve()
    raw_root.mkdir(parents=True, exist_ok=True)
    target = raw_root / dataset
    if target.exists() and any(target.iterdir()) and not force:
        return {"dataset": dataset, "status": "skipped", "output": str(target)}

    key = f"PsPM-{dataset}"
    staging_parent = Path(tempfile.mkdtemp(prefix=f".{dataset}-", dir=raw_root))
    payload = staging_parent / dataset
    payload.mkdir()

    try:
        archive = payload / "Data.zip"
        _download_file(raw_datasets_download_links[key], archive)
        _safe_extract(archive, payload)
        _flatten_data_directory(payload)

        readme_url = readme_links.get(key)
        if readme_url:
            response = requests.get(readme_url, timeout=30)
            response.raise_for_status()
            # The conversion pipeline consumes the extensionless BIDS README.
            (payload / "README").write_text(response.text, encoding="utf-8")

        if target.exists():
            shutil.rmtree(target)
        os.replace(payload, target)
    finally:
        shutil.rmtree(staging_parent, ignore_errors=True)

    return {"dataset": dataset, "status": "downloaded", "output": str(target)}
