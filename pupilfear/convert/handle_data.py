import os
import json
import shutil
import pandas as pd
from scipy.io import loadmat

from pupilfear.convert.data_extraction import (
    get_blocks,
    get_subject_data,
    extract_pupil_data,
    get_marker_data,
    fill_event_json,
)
from pupilfear.convert.templates import (
    participant_json_template,
    events_json_template,
    eyetrack_json_template,
)
from pupilfear.convert.utils import get_data_from_keystring, clean_list

from pupilfear.convert.exclude import (
    exclude_participants_dict,
)

from pupilfear.helpers import (
    save_json,
    HED_Version,
    write_physio_tsv_gz_headerless,
    raw_datasets_download_links,
    map_participants_tsv,
    BIDS_version,
    print_msg,
    estimate_screen_dimensions
)

# ---------------------------------------------------------------------
# Other functions
def populate_eyetrack_json(
    eyetrack_json_template: dict,
    dataset_info: dict,
    pupil_data_mat: dict,
    sampling_rate: int,
    duration: float,
    gaze_range: list
):

    eye_json = eyetrack_json_template.copy()

    eye_json["SamplingFrequency"] = sampling_rate
    eye_src = dataset_info["pupil_data"]["infos"]["source"]

    # Things we extract from dataset_descriptor.json
    eye_json["BestEye"] = get_data_from_keystring(
        pupil_data_mat,
        eye_src["best_eye"]
    )
    
    # pupilfitmethod -> fails for VC1F
    try:
        eye_json["PupilFitMethod"] = get_data_from_keystring(
            pupil_data_mat,
            eye_src["elcl_proc"]
        )
    except:
        eye_json["PupilFitMethod"] = "n/a"
    
    # gaze is in millimeter
    for i in ["x", "y"]:
        eye_json[f"{i}_coordinate"]["Units"] = "mm"

    # gazerange
    eye_json["GazeRange"] = {
        "xmin": 0,
        "xmax": gaze_range[0],
        "ymin": 0,
        "ymax": gaze_range[1]
    }

    # duration (from timestamp)
    eye_json["RecordingDuration"] = duration
    return eye_json


# ---------------------------------------------------------------------
# Load all data
def load_dataset(
        dataset_info:dict,
        data_path: str,
        verbose:bool=False
    ):

    dataset = {}

    dataset_name = dataset_info["dataset_name"]
    num_subjects = dataset_info["num_subjects"]
    num_sessions = dataset_info["num_sessions"]
    print_msg(f"Number of Subjects: {num_subjects}", verbose)
    print_msg(f"Number of Sessions: {num_sessions}", verbose)
    print_msg("-----------------------------------", verbose)

    dataset["dataset_name"] = dataset_name
    dataset["num_subjects"] = num_subjects
    dataset["num_sessions"] = num_sessions
    dataset["README"] = os.path.join(data_path, "README")
    dataset["description"] = dataset_info["dataset_description"]
    dataset_exclude_subjects_list = exclude_participants_dict[dataset_name]

    # Get subject metadata
    subject_metadata_filename_format = dataset_info["files"]["subject_metadata_file"].replace("DatasetName", dataset_name)
    subject_trial_data_filename_format = dataset_info["files"]["trial_info_file"].replace("DatasetName", dataset_name)
    subject_pupil_data_filename_format = dataset_info["files"]["subject_pupil_data_file"].replace("DatasetName", dataset_name)

    subIndex_start = int(dataset_info["in_subIndex_style"])
    dataset["subIndex_start"] = dataset_info["in_subIndex_style"]
    in_subind_zfill_len = len(dataset_info["in_subIndex_style"])
    out_subind_zfill_len = len(dataset_info["out_subIndex_style"])

    sesIndex_start = int(dataset_info["in_sesIndex_style"])
    dataset["sesIndex_start"] = dataset_info["in_sesIndex_style"]
    in_sesind_zfill_len = len(dataset_info["in_sesIndex_style"])
    out_sesind_zfill_len = len(dataset_info["out_sesIndex_style"])

    subject_metadata_colnames = list(dataset_info["subject_info"].keys())
    participants_tsv = [["participant_id", *subject_metadata_colnames]]

    dataset["subject_data"] = {}

    participants_list = []
    participants_dict = {}
    for i in ["control", "experimental"]:
        participants_dict[i] = []

    for sub_ind in range(subIndex_start, subIndex_start + num_subjects):  # ACTUAL
        # for sub_ind in range(subIndex_start, subIndex_start + 1): # FOR DEBUGGING
        if sub_ind in dataset_exclude_subjects_list:
            print_msg(f"Excluding sub-{sub_ind}", verbose)
            continue

        print_msg(f"Reading data for sub-{sub_ind}", verbose)

        curr_subIndex = str(sub_ind).zfill(in_subind_zfill_len)
        curr_sub_name = f"sub-{str(sub_ind).zfill(out_subind_zfill_len)}"

        dataset["subject_data"][curr_sub_name] = {}

        output_ses_ind = 1
        for ses_ind in range(sesIndex_start, sesIndex_start + num_sessions):  # ACTUAL
            # for ses_ind in range(sesIndex_start, sesIndex_start + 1): # FOR DEBUGGING
            curr_sesIndex = str(ses_ind).zfill(in_sesind_zfill_len)
            curr_ses_name = f"ses-{str(ses_ind).zfill(out_sesind_zfill_len)}"

            # Files are only named for subjects and sessions, so we might as well fetch filenames and data now.
            # Filenames
            curr_sub_metadata_file = subject_metadata_filename_format.replace("subIndex", curr_subIndex).replace("sesIndex", curr_sesIndex)
            curr_sub_trialdata_file = subject_trial_data_filename_format.replace("subIndex", curr_subIndex).replace("sesIndex", curr_sesIndex)
            curr_sub_pupil_data_file = subject_pupil_data_filename_format.replace("subIndex", curr_subIndex).replace("sesIndex", curr_sesIndex)

            # Data
            file_dict = {
                "pupil": os.path.join(data_path, curr_sub_pupil_data_file),
                "trial": os.path.join(data_path, curr_sub_trialdata_file),
                "meta": os.path.join(data_path, curr_sub_metadata_file)
            }

            missing = [path for path in file_dict.values() if not os.path.exists(path)]
            if missing:
                for p in missing:
                    print_msg(f"Skipping {curr_sub_name}: missing file '{p}'", True)
                # skip this subject entirely
                continue
            
            print_msg(f"- Input files:", verbose)
            for key, val in file_dict.items():
                print_msg(f"- - '{key}'\t{val}", verbose)

            sub_metadata_mat = loadmat(file_dict['meta'])
            trial_data_mat = loadmat(file_dict['trial'])
            pupil_data_mat = loadmat(file_dict['pupil'])

            # -------- Get number of blocks --------
            # We can find how many blocks are stored per session based on the trial data file (cogent file)

            blocks = get_blocks(
                dataset_info,
                trial_data_mat,
                curr_ses_name,
                verbose=verbose
            )

            if dataset_name == "ViS":
                # For ViS, use only first two blocks 
                blocks = blocks[:2]

            # For FSS7B, use only control group subjects
            if dataset_name == "FSS7B":
                sub_data = clean_list(
                    get_subject_data(
                        curr_subIndex,
                        dataset_info,
                        sub_metadata_mat
                    )
                )

                print_msg(f"- subject info: {sub_data} | group = '{sub_data[-1]}'", verbose)
        
                # why this?
                if sub_ind in [62]:
                    is_control_group = False

                # exclude experimental group
                if sub_data[-1] != "control":
                    continue
                
            for block_num in blocks:
                if dataset_name in ["PubFe", "LI"]:
                    if ses_ind != block_num:
                        continue

                if dataset_name == "VC7B":
                    # ignore no-reinforcement blocks
                    if block_num in [2, 4, 6, 8, 10]:
                        continue

                block_name = f"block-{str(block_num).zfill(2)}"
                output_ses_name = f"ses-{str(output_ses_ind).zfill(out_sesind_zfill_len)}"
                print_msg(f"- - Getting data for {curr_ses_name} {block_name}. Saving as {output_ses_name}", verbose)

                dataset["subject_data"][curr_sub_name][output_ses_name] = {
                    "events_data": {"json": {}, "tsv": None},
                    "eyetrack_data": {"json": {}, "tsv": None},
                }
                curr_sub_ses = dataset["subject_data"][curr_sub_name][output_ses_name]

                # Subject Metadata (participants.tsv)
                if not curr_subIndex in participants_list:
                    sub_data = get_subject_data(
                        curr_subIndex,
                        dataset_info,
                        sub_metadata_mat
                    )
                    participants_tsv.append(sub_data)
                    participants_list.append(curr_subIndex)

                # -------------------------------------------------
                # marker data
                marker_data, levels_dict = get_marker_data(
                    dataset_info,
                    pupil_data_mat,
                    trial_data_mat,
                    block_num,
                    verbose=verbose
                )

                # eyetracking data
                eyetrack_data, marker_data, sampling_rate, duration, gaze_range, screen_resolution_px = extract_pupil_data(
                    dataset_info,
                    pupil_data_mat,
                    marker_data,
                    block_num,
                    verbose=verbose
                )
                curr_sub_ses["eyetrack_data"]["eyes"] = eyetrack_data

                # estimate screen dimensions
                screen_mm = estimate_screen_dimensions(
                    20,
                    *screen_resolution_px
                )
                # -------------------------------------------------
                # update pupil json (add timestamp, order properly etc)
                print_msg(f"- - - Updating GazeRange: {screen_mm}", verbose)
                for eye in curr_sub_ses["eyetrack_data"]["eyes"].keys():

                    populate_json = populate_eyetrack_json(
                        eyetrack_json_template.copy(),
                        dataset_info,
                        pupil_data_mat,
                        sampling_rate,
                        duration,
                        screen_mm
                    )
                    
                    eyetrack_data_cols = eyetrack_data[eye]["data_columns"]
                    curr_sub_ses["eyetrack_data"]["eyes"][eye]["json"] = populate_json
                    curr_sub_ses["eyetrack_data"]["eyes"][eye]["json"]["Columns"] = eyetrack_data_cols

                # -------------------------------------------------
                # update events json
                events_json = fill_event_json(
                    dataset_info,
                    events_json_template,
                    screen_resolution=screen_resolution_px,
                    screen_dimensions=screen_mm,
                    levels_dict=levels_dict,
                    verbose=verbose
                )

                # -------------------------------------------------
                # store in dict
                curr_sub_ses["events_data"]["json"] = events_json
                curr_sub_ses["events_data"]["tsv"] = marker_data

                # update counter
                output_ses_ind += 1

    participants_tsv_df = pd.DataFrame(participants_tsv[1:], columns=participants_tsv[0])
    participants_tsv_df.drop_duplicates(subset=["participant_id"])
    participants_tsv_df["participant_id"] = participants_tsv_df["participant_id"].apply(lambda x: f"sub-{x}")
    dataset["participants_tsv"] = participants_tsv_df

    return dataset


# Export all data
def export_as_BIDS(
        dataset,
        output_path,
        verbose:bool=False,
    ):

    dataset_name = dataset["dataset_name"]
    
    print_msg(f"Dataset name: {dataset['dataset_name']}", verbose)
    print_msg(f"Number of Subjects: {dataset['num_subjects']}", verbose)
    print_msg(f"Number of Sessions: {dataset['num_sessions']}", verbose)
    print_msg("-----------------------------------", verbose)

    print_msg(f"Creating project root metadata/info files", verbose)
    
    # ----------------------------------------------------------------------
    # LEVEL 0 | Create parent BIDS folder
    output_dataset_dirname = dataset["dataset_name"]
    output_dataset_path = os.path.join(output_path, output_dataset_dirname)
    if not os.path.exists(output_dataset_path):
        os.makedirs(output_dataset_path)

    # write dataset_description.json
    dataset_description_json_template = dataset["description"]
    dataset_description_json_template["SourceDatasets"] = [
        {
            "URL": raw_datasets_download_links[f"PsPM-{dataset['dataset_name']}"]
        }
    ]

    dataset_description_json_template["BIDSVersion"] = BIDS_version
    dataset_description_json_template["GeneratedBy"] = [
        {
            "Name": "PsPM-to-BIDS Converter",
            "Version": "1.0.0",
            "CodeURL": "https://gitlab.com/bachlab/methods/PupilFear"
        }
    ]

    dataset_description_json_template["Name"] = dataset['dataset_name']
    dataset_description_json_template["HEDVersion"] = HED_Version
    dataset_description_json_filepath = os.path.join(
        output_dataset_path,
        "dataset_description.json"
    )

    save_json(
        dataset_description_json_filepath,
        dataset_description_json_template
    )

    # copy readme.txt
    src_readme = dataset["README"]
    trg_readme = os.path.join(output_dataset_path, "README")
    shutil.copy2(src_readme, trg_readme)

    # Define participants.tsv
    participants_tsv_filepath = os.path.join(
        output_dataset_path,
        "participants.tsv"
    )

    # fetch dataframe from loaded dict
    participants_tsv_df = dataset["participants_tsv"]

    # write participant json | will be updated by map_participants_tsv if needed
    participant_json_filepath = participants_tsv_filepath.replace("tsv", "json")
    participant_json_content = participant_json_template.copy()
    save_json(
        participant_json_filepath,
        participant_json_content
    )

    # update 'sex' labels and write to file
    participants_tsv_df = map_participants_tsv(
        participants_tsv_df,
        filename=participants_tsv_filepath
    )

    # ----------------------------------------------------------------------
    # LEVEL 1 | subject-wise data
        
    # Create and fill subject specific folders
    for sub_name in dataset["subject_data"].keys():
        print_msg(f"- Exporting {sub_name}", verbose)
        subject_folder_path = os.path.join(output_dataset_path, sub_name)
        if not os.path.exists(subject_folder_path):
            os.makedirs(subject_folder_path)

        # ----------------------------------------------------------------------
        # LEVEL 2 | session-wise data
        for ses_name in dataset["subject_data"][sub_name].keys():
            
            # fetch session-relevant dict
            ses_dict = dataset["subject_data"][sub_name][ses_name]
            ses_base = f"{sub_name}_{ses_name}_task-fearconditioning"
            
            print_msg(f"- - '{ses_name}' (base={ses_base})", verbose)
            # create bunch of directories
            session_folder_path = os.path.join(subject_folder_path, ses_name)
            if not os.path.exists(session_folder_path):
                os.makedirs(session_folder_path)

            beh_folder_path = os.path.join(session_folder_path, "beh")
            if not os.path.exists(beh_folder_path):
                os.makedirs(beh_folder_path)

            # --------------- events ---------------
            # tsv file
            events_tsv_filepath = os.path.join(
                beh_folder_path,
                f"{ses_base}_events.tsv",
            )

            print_msg(f"- - - Write event file '{os.path.basename(events_tsv_filepath)}'", verbose)
            events_tsv_df = ses_dict["events_data"]["tsv"]
            events_tsv_df.fillna("n/a").to_csv(
                events_tsv_filepath,
                sep="\t",
                index=False
            )

            # json sidecar
            event_json_filepath = events_tsv_filepath.replace("tsv", "json")
            event_json_contents = ses_dict["events_data"]["json"]
            event_json_contents["DataSource"] = f"{dataset_name}, {sub_name}"
            save_json(event_json_filepath, event_json_contents)

            # --------------- eyetrack ---------------
            # eyetrack.json
            eyes_dict = ses_dict["eyetrack_data"]["eyes"]
            for eye, eye_val in eyes_dict.items():

                eye_name = eye_val["name"]
                eyetrack_json_filepath = os.path.join(
                    beh_folder_path,
                    f"{ses_base}_recording-{eye_name}_physio.json",
                )
                
                eyetrack_json_contents = eye_val["json"]
                eyetrack_json_contents["Columns"] = eyes_dict[eye]["data_columns"]
                eyetrack_json_contents["RecordedEye"] = eyes_dict[eye]["RecordedEye"]
                save_json(eyetrack_json_filepath, eyetrack_json_contents)

                # physio.tsv.gz
                eyetrack_tsv_filepath = eyetrack_json_filepath.replace("json", "tsv.gz")

                print_msg(f"- - - Write '{eye}' file '{os.path.basename(eyetrack_tsv_filepath)}'", verbose)

                eyetrack_tsv_df = eyes_dict[eye]["tsv"]
                write_physio_tsv_gz_headerless(
                    eyetrack_tsv_df,
                    eyetrack_tsv_filepath
                )
