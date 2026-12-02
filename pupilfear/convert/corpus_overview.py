import os
import json
import pandas as pd


def find_session_folders(directory):
    session_folders = []
    for root, dirs, files in os.walk(directory):
        for subdir in dirs:
            if subdir.startswith("ses-"):
                session_folders.append(subdir)
    return session_folders


def get_corpus_overview(
        data_corpus_path: str,
        corpus_overview_output_csv_path: str
    ):

    # Iterate over all subject folders
    corpus_overview_data = []
    for subject_folder in os.listdir(data_corpus_path):
        subject_path = os.path.join(data_corpus_path, subject_folder)

        # Check if the path is a directory
        if os.path.isdir(subject_path):
            # Path to ses-01 folder
            session_folders = find_session_folders(subject_path)
            if not session_folders:
                continue
            ses_path = os.path.join(
                subject_path,
                session_folders[0],
                "beh"
            )

            # Check if ses-01 folder exists
            if os.path.exists(ses_path):
                # Find the JSON file ending with _beh.json
                for file_name in os.listdir(ses_path):
                    if file_name.endswith("events.json"):
                        json_file_path = os.path.join(ses_path, file_name)

                        # Read JSON file
                        with open(json_file_path, "r") as json_file:
                            json_data = json.load(json_file)

                        # Get the "DataSource" from the JSON data
                        DataSource = json_data.get("DataSource", "N/A")

                        # Append the data to the list
                        splitter = DataSource.split(", ", maxsplit=1)
                        if len(splitter) != 2:
                            continue
                        corpus_overview_data.append(
                            {
                                "Corpus_ID": subject_folder,
                                "Dataset": splitter[0],
                                "Orig_ID": splitter[1]
                            }
                        )

    # Convert the list to a DataFrame
    corpus_overview_data_df = pd.DataFrame(corpus_overview_data)

    # Save the DataFrame to a CSV file
    corpus_overview_data_df.fillna("n/a").to_csv(
        corpus_overview_output_csv_path,
        index=False
    )

    print(f"PupilFear Corpus overview saved to {corpus_overview_output_csv_path}")
