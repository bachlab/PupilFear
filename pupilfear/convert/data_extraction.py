# from mat4py import loadmat
import pandas as pd
import numpy as np
import pandas as pd
from typing import Dict, Any
from pupilfear.convert.utils import (
    get_data_from_keystring
)

from pupilfear.helpers import (
    process_trial_data, 
    ensure_timestamp,
    infer_recording_duration,
    print_msg,
    gaze_pixel_to_mm,
    fetch_gaze_info_from_mat,
    estimate_screen_dimensions,
    ENIGMA_EVENT_NAMES
)
# Data Extraction Functions


def get_blocks(
        dataset_info: dict,
        trial_data_mat: dict,
        ses_name: str,
        verbose:bool=False
    ) -> np.ndarray:
    """
    Returns number of blocks in given session file.

    Output format: numpy array of different block numbers

    Example: for two blocks, output: [1, 2]
    """

    column_names = get_data_from_keystring(
        trial_data_mat,
        dataset_info["trial_info"]["trial_data_keys"]["column_type"]
    )
    column_names = [c[0] for c in column_names]

    block_number_channel_name = "block_number"
    if dataset_info["dataset_name"] == "VC7B":
        block_number_channel_name = "block_numer"

    if not block_number_channel_name in column_names:
        print_msg("- Block number column not found", True)
        return [1]

    # Get trial data. Every row is actually one column like trial_index, block_number, cs_type, us_presence, cs_onset, us_onset, cs_offset, etc
    trial_data_datapoints = get_data_from_keystring(
        trial_data_mat,
        dataset_info["trial_info"]["trial_data"]
    ).T

    block_col_ind = column_names.index(block_number_channel_name)
    block_count = len(np.unique(trial_data_datapoints[block_col_ind]))
    print_msg(f"- Found {block_count} blocks in {ses_name}", verbose)
    return np.unique(trial_data_datapoints[block_col_ind])


def get_subject_data(
        subID: str,
        dataset_info: dict,
        sub_metadata_mat: dict
    ):
    """
    Gives subject metadata(participant_id, age, sex, handedness, ...)
    """
    sub_info_dict = dataset_info["subject_info"]
    column_names = sub_info_dict.keys()

    participant_id = subID

    subject_data = []
    for column in column_names:
        d = get_data_from_keystring(
            sub_metadata_mat,
            sub_info_dict[column]["location"]
        )

        if isinstance(d, np.ndarray):
            d = list(d)

        subject_data.append(d)

    return [participant_id, *subject_data]


def get_marker_data(
    dataset_info: dict,
    pupil_data_mat: dict,
    trial_data_mat: dict,
    block_num: float,
    verbose: bool=False
) -> pd.DataFrame:

    # Gets marker data (onset) from pupil file
    # Gets marker info (duration, identifier, event_type) from cogent file.
    # Returns pd dataframe containing events data in 4 columms:
    #                 {onset, duration, event_type}

    split_trial_data_into_sessions = dataset_info["multiple_blocks_per_congent_file"]
    split_pupil_data_into_sessions = dataset_info["multiple_blocks_per_pupil_file"]

    column_names = get_data_from_keystring(
        trial_data_mat,
        dataset_info["trial_info"]["trial_data_keys"]["column_type"]
    )
    column_names = [c[0] for c in column_names]
    # we need at least these columns -  cs_onset, us_presence, block_number

    # Get names and types of CS in this session
    column_descriptions = get_data_from_keystring(
        trial_data_mat,
        dataset_info["trial_info"]["trial_data_keys"]["column_description"],
    )
    column_descriptions = [c[0] for c in column_descriptions]

    cs_type_ind = column_names.index("cs_type")
    cs_desc = column_descriptions[cs_type_ind]
    cs_type_dict = get_cs_types(cs_desc, dataset_info["dataset_name"])

    # Get trial data. Every row is actually one column like trial_index, block_number, cs_type, us_presence, cs_onset, us_onset, cs_offset, etc
    trial_data_datapoints = get_data_from_keystring(
        trial_data_mat,
        dataset_info["trial_info"]["trial_data"]
    ).T

    block_number_channel_name = "block_number"

    if dataset_info["dataset_name"] == "VC7B":
        block_number_channel_name = "block_numer"

    if block_number_channel_name in column_names:
        block_col_ind = column_names.index(block_number_channel_name)
        block_trial_indices = np.where(
            trial_data_datapoints[block_col_ind] == block_num
        )[0]
        block_trial_count = len(block_trial_indices)

        if block_trial_count > 0:
            block_trial_start = block_trial_indices[0]
        else:
            print_msg("- - - No trials found", verbose)
    else:
        print_msg(f"- - - Found {trial_data_datapoints.shape[1]} trials", verbose)
        block_col_ind = 0
        block_trial_indices = np.arange(trial_data_datapoints.shape[1])
        block_trial_count = len(block_trial_indices)
        block_trial_start = block_trial_indices[0]

    # ---------- get onsets data ----------
    pupil_data_datainfo = dataset_info["pupil_data"]["data"]
    num_channels = pupil_data_datainfo["num_channels"]
    pupil_data_raw = get_data_from_keystring(
        pupil_data_mat,
        pupil_data_datainfo["raw"]
    )

    onsets = []
    for chan_i in range(num_channels):
        chantype_loc_string = pupil_data_datainfo["chan_header"]["chantypes"].replace("chanIndex", str(chan_i))
        chantype = get_data_from_keystring(pupil_data_raw, chantype_loc_string)
        if chantype == "marker":
            marker_data_loc_string = pupil_data_datainfo["data"].replace(
                "chanIndex", str(chan_i)
            )
            onsets = get_data_from_keystring(pupil_data_raw, marker_data_loc_string)
            break  # Already found marker channel, no need to continue

    if block_number_channel_name in column_names:
        if len(trial_data_datapoints[block_col_ind]) != len(onsets):
            print_msg(
                f"- - - n_trials in 'Cogent'={len(trial_data_datapoints[block_col_ind])} does not match n_trials in 'Pupil'={len(onsets)}. Split required."
            , verbose)
            print_msg(
                f"- - - {block_trial_count} entries in block {block_num}, starting from trial {block_trial_start+1}"
            , verbose)
    else:
        # print_msg("No blocks found in trial data. Selecting all of it.")
        print_msg(
            f"- - - WARNING: {block_number_channel_name} channel not found! Perhaps it has a different name or session has no blocks. Selecting all data for now."
        , True)

    trial_data = {}
    for col_ind, col_name in enumerate(column_names):
        # print_msg(col_ind, col_name)
        trial_data[col_name] = trial_data_datapoints[col_ind]

    trial_data_df = pd.DataFrame(trial_data)
    # print_msg(trial_data_df.shape)

    # # if split_trial_data_into_sessions:
    if (
        split_trial_data_into_sessions and not split_pupil_data_into_sessions
    ):  # For dataset like - LI, PubFe - Multiple blocks in cogent file, one block in pupil file
        # print_msg("Split Into Sessions :", split_trial_data_into_sessions)
        prev_trial_data_size = trial_data_df.shape[0]
        if block_number_channel_name in column_names:
            trial_data_df = trial_data_df[trial_data_df[block_number_channel_name] == block_num].reset_index(drop=True)
        new_trial_data_size = trial_data_df.shape[0]
        print_msg(
            f"- - - Split combined trial_data({prev_trial_data_size}) into session-specific trial data({new_trial_data_size})"
        , verbose)
    elif (
        split_trial_data_into_sessions and split_pupil_data_into_sessions
    ):  # For dataset like - ViS - Multiple blocks in both cogent and pupil files
        prev_trial_data_size = trial_data_df.shape[0]

        if block_number_channel_name in column_names:
            trimmed_trial_data_df = trial_data_df[trial_data_df[block_number_channel_name] == block_num].reset_index(drop=True)

        new_trial_data_size = trimmed_trial_data_df.shape[0]
        prev_marker_data_size = len(onsets)

        if dataset_info["dataset_name"] == "VC1F":
            onsets = prune_marker_onsets(onsets, trial_data_df, block_num)
        else:
            onsets = onsets[block_trial_start : block_trial_start + block_trial_count]
        
        trial_data_df = trimmed_trial_data_df
        new_marker_data_size = len(onsets)
        print_msg(
            f"- - - Split combined trial_data({prev_trial_data_size}) and pupil_marker_data({prev_marker_data_size}) into session-specific data({new_trial_data_size, new_marker_data_size})"
        , verbose)
    elif (
        not split_trial_data_into_sessions and not split_pupil_data_into_sessions
    ):  # For dataset like - DoxMem2 - Single block in both cogent and pupil files
        # print_msg(f"Trial Data and Pupil Data need not be split into sessions")
        if block_number_channel_name in column_names:
            trial_data_df = trial_data_df[trial_data_df[block_number_channel_name] == block_num].reset_index(drop=True)
        onsets = onsets[block_trial_start : block_trial_start + block_trial_count]

    trial_data_df = trial_data_df.drop(columns=["trial_index"])

    if block_number_channel_name in column_names:
        trial_data_df = trial_data_df.drop(columns=[block_number_channel_name])

    if "cs_onset" in trial_data_df.columns:
        # trial_data_df.rename(columns={'cs_onset': 'onset'}, inplace=True)
        # if cs_onset column exists, just drop it as we are not going to use it. We get our onsets from pupil file
        trial_data_df.drop(columns=["cs_onset"])

    trial_data_df["onset"] = onsets

    if "cs_offset" in trial_data_df.columns:
        trial_data_df["duration"] = trial_data_df["cs_offset"] - trial_data_df["onset"]
        trial_data_df = trial_data_df.drop(columns=["cs_offset"])
    else:
        # print_msg('No cs_offset')
        trial_data_df["duration"] = dataset_info["experiment_setup"]["CSDuration"]

    # trial_data_df['stimulus_name'] = np.nan
    trial_data_df.rename(columns={"cs_type": "stimulus_name"}, inplace=True)

    trial_data_df["event_type"] = np.nan

    # Function to determine event_type based on stimulus_name
    def map_event_type(stimulus_name):
        # return f'CS{stimulus_name}'
        return cs_type_dict[stimulus_name]

    trial_data_df["event_type"] = trial_data_df["stimulus_name"].apply(map_event_type)

    # Let 'stimulus_name' be a copy of 'event_type' for now as we don't know about the square and rhombus thing.
    trial_data_df["stimulus_name"] = trial_data_df["event_type"]

    # handle US
    us_df = trial_data_df[trial_data_df["us_presence"] != 0]

    us_df.loc[:, "stimulus_name"] = "shock"
    us_df.loc[:, "event_type"] = "US"
    us_df.loc[:, "duration"] = dataset_info["experiment_setup"]["USDuration"]

    if "us_onset" in us_df.columns:
        us_df = us_df.drop(columns=["us_onset"])

    soa = dataset_info["experiment_setup"]["SOA"]
    us_df.loc[:, "onset"] = us_df["onset"] + soa
    us_df = us_df.drop(columns=["us_presence"])

    # US handled 
    trial_data_df = trial_data_df.drop(columns=["us_presence"])
    trial_data_df = pd.concat([trial_data_df, us_df], ignore_index=True)
    trial_data_df = trial_data_df.sort_values(by="onset").reset_index(drop=True)

    print_msg(f"- - - Adding {us_df.shape[0]} US trials (total={trial_data_df.shape[0]})", verbose)
    
    # Reorder columns according to BIDS format.
    trial_data_df = trial_data_df.reindex(columns=["onset", "duration", "event_type", "stimulus_name"])

    trial_data_df = trial_data_df.drop(columns=["stimulus_name"])
    
    # rename to ENIGMA convention
    print_msg(f"- - - Renaming events to ENIGMA Fear-Conditioning convention & add HED codes", verbose)
    trial_data_df, levels_dict = process_trial_data(
        trial_data_df,
        CS_type=dataset_info["CS_type"],
        US_type=dataset_info["US_type"],
        soa=soa,
        insert_usm=True
    )


    tsv_keys = set(trial_data_df["event_type"].unique())
    if ENIGMA_EVENT_NAMES != tsv_keys:
        print_msg(f"- - - WARNING: only {tsv_keys} is/are present (full list={ENIGMA_EVENT_NAMES})", verbose)
    
    print_msg(f"- - - n_trials={len(trial_data_df)} {trial_data_df['event_type'].unique()}", verbose)

    return trial_data_df, levels_dict


def get_cs_types(cs_desc: str, dataset_name: str) -> dict:
    # Returns dict where
    # key = cs_index (1,2,3,...)
    # value = cs_type (CS1m, CS2p, CS3p,...)
    cs_types_str = cs_desc.strip().split(":")[1].strip()

    cs_types = cs_types_str.split(",")

    cs_types_dict = {}
    if dataset_name == "LSOA":
        # LSOA has auditory CS, 135Hz = CS+, 300Hz = CS-
        for cs in cs_types:
            cs_identifier = int(cs.split("=")[0].strip())
            cs_type = cs.split("=")[1].strip()
            if "135" in cs_type:
                cs_type = f"CS{cs_identifier}p"
            else:
                if "300" in cs_type:
                    cs_type = f"CS{cs_identifier}m"

            cs_types_dict[cs_identifier] = cs_type
    else:
        for cs in cs_types:
            cs_identifier = int(cs.split("=")[0].strip())
            cs_type = cs.split("=")[1].strip()
            if "+" in cs_type:
                cs_type = f"CS{cs_identifier}p"
            else:
                if "-" in cs_type:
                    cs_type = f"CS{cs_identifier}m"

            cs_types_dict[cs_identifier] = cs_type
    return cs_types_dict


def prune_marker_onsets(
    marker_onsets: np.array,
    full_trial_data: pd.DataFrame,
    block_num: float
) -> np.array:
    # VC1F has extra entries in pupil_data/marker_onsets as compared to cogent_data/marker_onsets due to US recordings
    # This needs to be sorted out by removing US recordings

    block_number_channel_name = "block_number"

    block_start_trial_index = full_trial_data[full_trial_data[block_number_channel_name] == block_num].index[0]
    block_end_trial_index = full_trial_data[full_trial_data[block_number_channel_name] == block_num].index[-1]
    block_length = block_end_trial_index + 1 - block_start_trial_index
    
    prev_blocks_trial_data = full_trial_data[:block_start_trial_index]
    current_block_trial_data = full_trial_data[block_start_trial_index : block_end_trial_index + 1]
    
    us_trials_before_block = int(prev_blocks_trial_data["us_presence"].sum())
    us_trials_in_block = int(current_block_trial_data["us_presence"].sum())

    onsets_start_index = block_start_trial_index + us_trials_before_block
    onsets_end_index = onsets_start_index + block_length + us_trials_in_block

    curr_block_onsets = marker_onsets[onsets_start_index:onsets_end_index]
    current_block_us_presence = current_block_trial_data["us_presence"].tolist()

    offset = 0
    for i in range(len(current_block_us_presence)):
        if current_block_us_presence[i] == 1.0:
            curr_block_onsets[i + 1 + offset] = np.nan
            offset += 1

    pruned_marker_onsets = curr_block_onsets[~np.isnan(curr_block_onsets)]
    return pruned_marker_onsets


def reset_marker_onsets(
    marker_data: pd.DataFrame,
    start_point: int,
    marker_data_offset: int
) -> pd.DataFrame:
    # Resets the marker onsets
    #   marker_data: array of marker event timestamps
    #   start_point: new start point
    #   marker_data_offset: offset between physio recording and event recording. Usually 0.

    first_onset = marker_data["onset"].min()
    marker_data["onset"] = (marker_data["onset"] - first_onset + start_point + marker_data_offset)
    return marker_data


def extract_pupil_data(
    dataset_info: dict,
    pupil_data_mat: dict,
    marker_data: pd.DataFrame,
    block_num: float,
    verbose: bool=False,
    vc1f_factor: float=8.79
) -> tuple:
    """
    Provides trimmed eyetracker data in BIDS format.
    Modifies marker data to suit corresponding eyetracking data
    """
    # Get information about data stored in pupil_data.data
    pupil_data_datainfo = dataset_info["pupil_data"]["data"]

    channels = []
    first_marker = marker_data["onset"].min()
    last_marker = marker_data["onset"].max()

    left_offset = 10  # seconds before the first marker
    right_offset = 60  # seconds after the last marker

    # if block_num > 1:
    if block_num > 0:
        start_point = left_offset
        marker_data = reset_marker_onsets(
            marker_data,
            start_point,
            dataset_info["marker_data_offset"]
        )

    # Read pupil.mat
    pupil_data_raw = get_data_from_keystring(
        pupil_data_mat,
        pupil_data_datainfo["raw"]
    )

    num_channels = len(pupil_data_raw)
    print_msg(f"- - - Number of channels: {len(pupil_data_raw)}", verbose)

    pupil_data_datapoints = {}
    pupil_data_column_info = {"Columns": []}

    sampling_rates = []
    
    for chan_i in range(num_channels):
        # Rest is common to all
        chantype_loc_string = pupil_data_datainfo["chan_header"]["chantypes"].replace("chanIndex", str(chan_i))
        chantype = get_data_from_keystring(
            pupil_data_raw,
            chantype_loc_string
        )

        channels.append(chantype)
        if chantype == "marker":
            continue  # Ignore marker channel as it's already handled in get_trial_data()

        else:
            chanunits_loc_string = pupil_data_datainfo["chan_header"]["chan_units"].replace("chanIndex", str(chan_i))
            chan_units = get_data_from_keystring(
                pupil_data_raw,
                chanunits_loc_string
            )

            chansr_loc_string = pupil_data_datainfo["chan_header"]["chan_sr"].replace(
                "chanIndex",
                str(chan_i)
            )

            chan_sr = get_data_from_keystring(
                pupil_data_raw,
                chansr_loc_string
            )

            chan_sr = int(chan_sr)
            sampling_rates.append(chan_sr)

            if not (chantype in pupil_data_column_info["Columns"]):
                pupil_data_column_info["Columns"].append(chantype)
                pupil_data_column_info[chantype] = {
                    "LongName": "",  # TODO: Fill correct longname
                    "Units": str(chan_units),
                    "SamplingRate": chan_sr,
                }

            # print_msg(chantype, chan_sr, chan_units)

            chan_data_loc_string = pupil_data_datainfo["data"].replace(
                "chanIndex",
                str(chan_i)
            )

            chan_data = get_data_from_keystring(
                pupil_data_raw,
                chan_data_loc_string
            )

            chan_data = [d[0] for d in chan_data]
            chan_data = trim_pupil_chan_data(
                chan_data,
                chan_sr,
                first_marker,
                last_marker,
                left_offset,
                right_offset
            )

            pupil_data_datapoints[chantype] = chan_data

            # print_msg(chan_i, chantype, len(chan_data))

    pupil_data_tsv = pd.DataFrame(pupil_data_datapoints)

    sampling_rate = sampling_rates[0]
    if not all(i == sampling_rates[0] for i in sampling_rates):
        print_msg(f"- - - WARNING: Unequal samping rates found", verbose)
        print_msg(f"- - - - {sampling_rates}", verbose)
    else:
        print_msg(f"- - - Sampling Rate: {sampling_rate}", verbose)

    convert_to_mm = True
    if dataset_info["dataset_name"] == "VC1F":
        # VC1F needs data to be converted from ratio units to mm
        # Apply transformation to columns starting with 'pupil'
        # see notebooks/pupil_rescale.ipynb to get multiplication
        # factor
        convert_to_mm = False
        print_msg(f"- - - Dataset = VC1F; correcting pupil with factor {vc1f_factor}", verbose)
        for col in pupil_data_tsv.columns:
            if col.startswith("pupil"):
                pupil_data_tsv[col] = pupil_data_tsv[col].apply(
                    lambda x: np.sqrt(x) * vc1f_factor if pd.notnull(x) else x
                )

    pupil_data = separate_eyes(
        pupil_data_tsv,
        sampling_rate
    )

    # derive duration from timestamp column
    ref_eye = list(pupil_data.keys())[0]
    duration = infer_recording_duration(
        pupil_data[ref_eye]["tsv"],
        sampling_rate
    )

    print_msg(f"- - - Duration (from timestamp column): {round(duration, 3)}s", verbose)

    if convert_to_mm:
        print_msg(f"- - - Converting gaze from pixel to mm (mimicks pspm_convert_gaze)", verbose)
        GazeRange, screen_resolution = fetch_gaze_info_from_mat(
            dataset_info,
            pupil_data_mat
        )

        # estimate screen dimensions from screen_resolution give a fixed 20" screen
        screen_mm = estimate_screen_dimensions(
            20,
            *screen_resolution
        )

        print_msg(f"- - - Derived screen size: {screen_mm} (20 inch screen with {screen_resolution})", verbose)

        # feed into scaler
        for _, val in pupil_data.items():
            df_mm = gaze_pixel_to_mm(
                val["tsv"],
                screen_mm,
                screen_resolution,
                overwrite=False
            )

            # Overwrite pixel coordinates with mm values
            val["tsv"]["x_coordinate"] = df_mm["x_mm"]
            val["tsv"]["y_coordinate"] = df_mm["y_mm"]

    return (
        pupil_data,
        marker_data,
        sampling_rate,
        duration,
        GazeRange,
        screen_resolution
    )


def trim_pupil_chan_data(
    chan_data: list,
    sr: int,
    first_marker: int,
    last_marker: int,
    left_offset: int,
    right_offset: int,
) -> list:
    
    left_index = int((first_marker - left_offset) * sr)
    right_index = int((last_marker + right_offset) * sr)

    # If left_index is negative, pad with None
    if left_index < 0:
        padding = [None] * abs(left_index)
        left_index = 0  # Reset left_index to 0 since we'll pad up to this point
    else:
        padding = []

    # Ensure right_index does not exceed the length of chan_data
    right_index = min(right_index, len(chan_data))

    # Return the padded data with the actual sliced data
    return padding + chan_data[left_index:right_index]


def separate_eyes(
    pupil_data_tsv: pd.DataFrame,
    sampling_rate: float,
    force_timestamp: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """
    Split combined pupil dataframe into left/right eyes,
    normalize column names, add timestamp column, and enforce column order.
    """

    rename_map = {
        "pupil": "pupil_size",
        "gaze_x": "x_coordinate",
        "gaze_y": "y_coordinate",
    }

    required_order = ["timestamp", "x_coordinate", "y_coordinate", "pupil_size"]

    def build_eye(df: pd.DataFrame, suffix: str, key: str, recorded_eye: str):
        cols = [c for c in df.columns if c.endswith(suffix)]
        if not cols:
            return None

        eye_df = df.loc[:, cols].copy()

        # Drop suffix (_l / _r)
        eye_df.columns = [c[:-len(suffix)] for c in eye_df.columns]

        # Standardize column names
        eye_df.rename(columns=rename_map, inplace=True)

        if eye_df.empty:
            return None

        # Add timestamp using ensure_timestamp
        eye_df_ts, _ = ensure_timestamp(
            eye_df,
            fs=sampling_rate,
            force=force_timestamp
        )

        # Rename timestamp column properly
        eye_df_ts.rename(columns={0: "timestamp"}, inplace=True)

        # Ensure correct column order
        eye_df_ts.columns = ["timestamp"] + list(eye_df.columns)
        eye_df_ts = eye_df_ts[required_order]

        return {
            "name": key,
            "RecordedEye": recorded_eye,
            "data_columns": list(eye_df_ts.columns),
            "tsv": eye_df_ts,
        }

    result: Dict[str, Dict[str, Any]] = {}

    left_eye = build_eye(
        pupil_data_tsv,
        "_l",
        "eye1",
        "left"
    )
    
    if left_eye:
        result["eye1"] = left_eye

    right_eye = build_eye(
        pupil_data_tsv,
        "_r",
        "eye2",
        "right"
    )

    if right_eye:
        result["eye2"] = right_eye

    return result


def fill_event_json(
        dataset_info: dict,
        events_json_template: dict,
        screen_resolution:list=None,
        screen_dimensions:list=None,
        levels_dict:dict=None,
        verbose:bool=False
    ) -> dict:

    # Fill the beh_json_template with the information from dataset_info
    event_json = events_json_template.copy()

    # Fill in the SOA value
    exp_setup = dataset_info["experiment_setup"]

    # add full dictionary for SOA
    print_msg("- - - Updating event settings", verbose)
    event_json["SOA"] = {
        "LongName": "Stimulus Onset Asynchrony",
        "Description": (
            "Time interval between onset of the conditioned stimulus (CS) "
            "and onset of the unconditioned stimulus (US)."
        ),
        "Units": "s",
        "Value": exp_setup["SOA"]
    }

    print_msg(f"- - - - SOA: {exp_setup['SOA']}", verbose)

    # add event level descriptions + HED from get_marker_data
    event_json["event_type"] = {}
    event_json["event_type"]["Levels"] = levels_dict

    # build a completely new StimulusPresentation block
    stimulus_presentation_block = {
        "ScreenDistance": (
            exp_setup["EyetrackingGeometry"]["distances"]["EyeToScreenTopLeftZ"]
        ),
        "ScreenOrigin": ["top", "left"],
        "ScreenRefreshRate": exp_setup["ScreenRefreshRate"],
        "ScreenResolution": (
            [int(x) for x in screen_resolution]
            if screen_resolution is not None
            else [1024, 768]
        ),
        "ScreenSize": (
            [round(float(x), 2) for x in screen_dimensions]
            if screen_dimensions is not None
            else exp_setup["ScreenSizeMillimeters"]
        )
    }

    # overwrite the whole block
    event_json["StimulusPresentation"] = stimulus_presentation_block

    print_msg(f"- - - - ScreenRefreshRate: {stimulus_presentation_block['ScreenRefreshRate']}", verbose)
    print_msg(f"- - - - ScreenSize: {stimulus_presentation_block['ScreenSize']}", verbose)
    print_msg(f"- - - - ScreenDistance: {stimulus_presentation_block['ScreenDistance']}", verbose)
    print_msg(f"- - - - ScreenResolution: {stimulus_presentation_block['ScreenResolution']}", verbose)

    return event_json
