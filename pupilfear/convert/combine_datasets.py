import re
import os
import shutil
import pandas as pd
from pupilfear.convert.templates import participant_json_template
from pupilfear.convert.utils import (
    list_folders,
    delete_folder_contents,
)
from pupilfear.convert.handle_data import load_dataset, export_as_BIDS
from pupilfear.convert.utils import (
    load_json_from_file,
    list_folders,
    delete_folder_contents,
    clean_exported_dataset,
)

from pupilfear.helpers import (
    save_json,
    corpus_license,
    create_dataset_description,
    create_readme,
    BIDS_version,
    map_participants_tsv,
    print_msg
)

def convert_dataset(
    raw_dataset_name: str,
    datasets_folder: str,
    data_descriptors_path: str,
    conversion_output_path: str,
    verbose: bool,
    overwrite:bool=False
):

    # define dataset_descriptor
    dataset_descriptor_file_name = f"dataset_descriptor_{raw_dataset_name}.json"
    dataset_descriptor_file_path = os.path.join(
        data_descriptors_path,
        dataset_descriptor_file_name
    )

    # load json
    print_msg(f"Loading {dataset_descriptor_file_path}", verbose)
    dataset_info = load_json_from_file(dataset_descriptor_file_path)

    dataset_name = dataset_info["dataset_name"]
    data_path = os.path.join(datasets_folder, dataset_name)

    # delete previous version
    converted_dataset_path = os.path.join(conversion_output_path, dataset_name)
    if os.path.exists(converted_dataset_path):
        if overwrite:
            print_msg(f"Cleaning up old folder", True)
            delete_folder_contents(converted_dataset_path)
        else:
            print_msg(f"Skipping {dataset_name}: folder already exists and is not empty.", True)
            return

    print_msg(f"Loading {raw_dataset_name} (this may take a few mins.. use '--verbose' to see what is happening)", True)
    dataset = load_dataset(
        dataset_info,
        data_path,
        verbose
    )
    print_msg(f"{raw_dataset_name} loading complete.\n", True)

    export_as_BIDS(
        dataset,
        conversion_output_path,
        verbose,
    )

    clean_exported_dataset(conversion_output_path)


def rename_file_subid_prefixes(sub_folder_path: str, new_sub_id: str):
    # For all files in given folder, rename the old sub-xx prefix to new sub-xxx prefix.

    pattern = re.compile(r"sub-[A-Za-z0-9]+")

    for dirpath, _, filenames in os.walk(sub_folder_path):
        # Rename files
        for filename in filenames:
            if pattern.search(filename):
                old_file_path = os.path.join(dirpath, filename)
                new_file_name = pattern.sub(new_sub_id, filename)
                new_file_path = os.path.join(dirpath, new_file_name)
                os.rename(old_file_path, new_file_path)
                # print_msg(f'Renamed file: {old_file_path} to {new_file_path}')


def combine_datasets(
    converted_datasets_path: str,
    pupilbench_output_path: str,
    verbose: bool=False,
    datasets: list[str] | None = None,
    force: bool = False,
):

    converted_datasets_path = os.path.join(converted_datasets_path)
    if not os.path.isdir(converted_datasets_path):
        raise FileNotFoundError(
            f"Converted datasets directory does not exist: {converted_datasets_path}"
        )

    available_datasets = list_folders(converted_datasets_path)
    available_datasets = [d for d in available_datasets if d != "BACKUP"]
    if datasets is None:
        datasets = available_datasets
    else:
        missing = sorted(set(datasets) - set(available_datasets))
        if missing:
            raise ValueError(
                "Converted dataset(s) not found: " + ", ".join(missing)
            )

    print_msg(f"{len(datasets)} BIDS formatted datasets found.\n", verbose)

    # Check licences before an existing Corpus is cleared or files are written.
    corpus_license(datasets)

    os.makedirs(pupilbench_output_path, exist_ok=True)
    if os.listdir(pupilbench_output_path):
        if not force:
            raise FileExistsError(
                "Corpus output is not empty; use --force to rebuild it: "
                f"{pupilbench_output_path}"
            )
        delete_folder_contents(pupilbench_output_path)

    paricipant_pheno_data = []

    curr_sub_index = 1
    for dataset in datasets:

        dataset_path = os.path.join(converted_datasets_path, dataset)
        subject_folders = [
            folder for folder in list_folders(dataset_path) if folder.startswith("sub-")
        ]

        subject_metadata_file = os.path.join(
            converted_datasets_path,
            dataset,
            "participants.tsv"
        )
        assert os.path.exists(subject_metadata_file), f"Participant file '{subject_metadata_file}' does not exist"

        # read participant data
        subject_pheno_df = pd.read_csv(subject_metadata_file, sep="\t")

        print_msg(f"- Found {len(subject_folders)} subjects", verbose)
        for sub in subject_folders:
            print_msg(f"- - Reading {dataset}, {sub}", verbose)
            sub_data_row = subject_pheno_df[subject_pheno_df["participant_id"] == sub]

            # define src folder
            source_sub_folder = os.path.join(
                converted_datasets_path,
                dataset,
                sub
            )

            # assign new sub id
            output_sub_folder = f"sub-{str(curr_sub_index).zfill(3)}"

            # define trg folder
            output_sub_folder_path = os.path.join(
                pupilbench_output_path,
                output_sub_folder
            )

            # Make a new folder for the subject in the PupilFear Corpus
            try:
                os.makedirs(output_sub_folder_path, exist_ok=True)
            except Exception as e:
                print_msg(f"Error creating folder: {e}", True)

            # Get age and sex separately from the result
            if not sub_data_row.empty:
                sub_age = sub_data_row["age"].iloc[0]  
                sub_sex = sub_data_row["sex"].iloc[0]

                append_row = [output_sub_folder, sub_age, sub_sex]
                paricipant_pheno_data.append(append_row)
            else:
                print_msg("ERROR. Unable to fetch metadata", True)
                continue

            # Copy contents from the source dataset into the PupilFear Corpus.
            try:
                if os.path.isdir(source_sub_folder):
                    # If the source is a directory, copy all its contents
                    for item in os.listdir(source_sub_folder):
                        s = os.path.join(source_sub_folder, item)
                        d = os.path.join(output_sub_folder_path, item)
                        if os.path.isdir(s):
                            shutil.copytree(s, d, dirs_exist_ok=True)
                        else:
                            shutil.copy2(s, d)
                else:
                    # If the source is a single file, just copy the file
                    shutil.copy2(source_sub_folder, output_sub_folder_path)
                # print_msg(f"Contents copied from {source_sub_folder} to {output_sub_folder_path}")
                curr_sub_index += 1
            except Exception as e:
                print_msg(f"Error copying contents: {e}", True)

            # Rename subject id prefixes in internal files
            rename_file_subid_prefixes(output_sub_folder_path, output_sub_folder)

    print_msg(f"Creating project root metadata/info files", verbose)
    
    # make participants file
    paricipant_pheno_df = pd.DataFrame(
        paricipant_pheno_data, 
        columns=["participant_id", "age", "sex"]
    )

    # Save participant.* files
    participant_tsv_filepath = os.path.join(
        pupilbench_output_path,
        "participants.tsv"
    )

    participant_json_filepath = participant_tsv_filepath.replace("tsv", "json")
    save_json(
        participant_json_filepath,
        participant_json_template
    )

    # update 'sex' labels and write to file | double check; should be sorted by export_to_BIDS
    paricipant_pheno_df = map_participants_tsv(
        paricipant_pheno_df,
        filename=participant_tsv_filepath
    )

    # dataset_description & README
    create_dataset_description(
        pupilbench_output_path,
        bids_version=BIDS_version,
        datasets=datasets,
    )

    create_readme(
        pupilbench_output_path,
        bids_version=BIDS_version,
        datasets=datasets,
    )

    return {
        "datasets": len(datasets),
        "participants": len(paricipant_pheno_df),
        "output": os.path.abspath(pupilbench_output_path),
    }
    
