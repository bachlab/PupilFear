"""Build the PupilFear BIDS corpus from public source datasets."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


try:
    __version__ = version("pupilfear")
except PackageNotFoundError:  # Allow imports directly from a source checkout.
    __version__ = "0+unknown"


PACKAGE_ROOT = Path(__file__).resolve().parent
DESCRIPTORS_ROOT = PACKAGE_ROOT / "descriptors"

__all__ = ["DESCRIPTORS_ROOT", "PACKAGE_ROOT", "__version__"]
