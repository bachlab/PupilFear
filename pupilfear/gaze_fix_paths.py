"""Recording patterns for the targeted gaze correction."""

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
