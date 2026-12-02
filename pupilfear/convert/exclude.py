extra_exclusions = {
    "DoxMem2": [],
    "FER01": [12],
}

exclude_participants_dict = {
    "DoxMem2": [6, 14, 19, 30, 40, 69, 79], # excludes.txt
    "FER01": [12], # all sessions/eyes empty | not in data_pp.zip
    "FER02": [7, 47, 52, 54], # excludes.txt | 52 not in data_pp.zip
    "FSS6B": [],
    "FSS7B": [
        1, 3, 5, 6, 9, 11, 12, 14, 16, 20,
        21, 25, 29, 30, 32, 33, 34, 35, 36, 38,
        40, 42, 44, 45, 46, 48, 49, 51, 52, 53,
        54, 55, 56, 58, 59, 61, 62, 63, 67
    ], # exclude entire study.. numbers do not add up between paper and excludes.txt
    "LI": [4, 6, 10, 12, 16, 18], # excludes from Korn & Castagnetti
    "LSOA": [], 
    "PIT1": [22], # excludes.txt
    "PIT2": [19, 33, 37], # excludes.txt
    "PubFe": [10, 19, 20, 21], # excludes.txt Korn & Tzovara
    "SC4B": [
        5, # excludes.txt
        13, # Exclusion of participant 13 not found in dataset exclusion file, but we foudn that it has no data. So we exclude. Also not in data_pp.zip
    ],
    "VC1F": [16], # actually crashes #[1, 2, 4, 10, 16], # these are based on 'psych'..?
    "VC7B": [3, 5, 14, 18], # excludes.txt
    "ViS": [1, 9, 16], # excludes.txt
}

# On checking conv erted data, we found these data files with no recorded entries.
found_empty_data = [
    "FER01_BIDS, sub-12, ses-01, eye-l",
    "FER01_BIDS, sub-12, ses-01, eye-r",
    "FER01_BIDS, sub-30, ses-02, eye-r",
    "FSS7B_BIDS, sub-45, ses-07, eye-r",
    "FSS7B_BIDS, sub-45, ses-08, eye-r",
    "LSOA_BIDS, sub-15, ses-03, eye-l",
    "LSOA_BIDS, sub-15, ses-04, eye-l",
    "LSOA_BIDS, sub-15, ses-05, eye-l",
    "PubFe_BIDS, sub-07, ses-01, eye-l",
    "PubFe_BIDS, sub-07, ses-02, eye-l",
    "SC4B_BIDS, sub-19, ses-07, eye-l",
    "SC4B_BIDS, sub-19, ses-08, eye-l",
    "SC4B_BIDS, sub-20, ses-08, eye-l",
    "SC4B_BIDS, sub-20, ses-08, eye-r",
]

def exclude_fss7b(excl_file):
    text = open(excl_file).read().splitlines()
    ids = set()
    for line in text:
        if "pupil" in line and ("session 1" in line or "sn1" in line or "session1" in line):
            import re
            m = re.search(r"Subject '(\d+)'", line)
            if m:
                ids.add(m.group(1))
    sorted_ids = sorted(ids, key=lambda x:int(x))
    return sorted_ids