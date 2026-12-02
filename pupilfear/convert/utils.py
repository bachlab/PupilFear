import os
import json
import shutil
import builtins
import numpy as np


# Helper functions for data loading
def suppress_print():
    builtins.print = lambda *args, **kwargs: None


def restore_print(print_fn):
    builtins.print = print_fn


def find_empty_folders(path):
    empty_folders = []
    for root, dirs, files in os.walk(path):
        if not dirs and not files:
            empty_folders.append(root)
    return empty_folders


def list_folders(directory: str):
    try:
        return [
            name
            for name in os.listdir(directory)
            if os.path.isdir(os.path.join(directory, name))
        ]
    except FileNotFoundError:
        return f"The directory {directory} does not exist."
    except Exception as e:
        return str(e)


def delete_folder_contents(folder_path: str):
    # Iterate over all the contents of the folder
    for filename in os.listdir(folder_path):
        file_path = os.path.join(folder_path, filename)
        try:
            if os.path.isfile(file_path):
                os.remove(file_path)  # Delete the file
            elif os.path.isdir(file_path):
                delete_folder_contents(
                    file_path
                )  # Recursively delete subdirectory contents
                os.rmdir(file_path)  # Delete the empty directory
        except Exception as e:
            print(f"Failed to delete {file_path}. Reason: {e}")


def clean_exported_dataset(converted_dataset_path: str):
    empty_subject_folder = find_empty_folders(converted_dataset_path)
    if empty_subject_folder:
        for sub in empty_subject_folder:
            print(f"{sub} is empty, deleting it")
            shutil.rmtree(sub)


def list_files_in_folder(folder_path: str) -> list[str]:
    try:
        # Get a list of all files in the specified folder
        files = os.listdir(folder_path)

        # Print the list of files
        print(f"{len(files)} files found in {folder_path} folder:")
        for file in files[:5]:
            print(file)
        print("...")

    except FileNotFoundError:
        print("Folder not found: {}".format(folder_path))
    except Exception as e:
        print("An error occurred: {}".format(str(e)))


def load_json_from_file(file_path: str) -> dict:
    try:
        with open(file_path, "r") as file:
            # Load JSON data from the file
            data = json.load(file)
            return data
    except FileNotFoundError:
        print("File not found: {}".format(file_path))
    except json.JSONDecodeError as e:
        print("Error decoding JSON in file '{}': {}".format(file_path, str(e)))
    except Exception as e:
        print("An error occurred: {}".format(str(e)))


def get_data_from_keystring(data_dict: dict, loc_string: str) -> any:
    """
    ------ Input ------
    1. data_dict : python dict
    2. loc_string: path of the required data in the dictionary as a string

    ------ Output ------
    data at the given path(loc_string) in the data_dict.

    ------------

    output can be any data type.

    ------------
    Example

    data_dict = {
        "name": "abc",
        "age": 20,
        "data": [
            {"a": 2},
            {"b": 3}
        ]
    }

    loc_string = "data/0/a"

    > get_data_from_keystring(data_dict, loc_string)
    >> 2

    """
    levels = loc_string.split("/")
    val = data_dict
    for l in levels:
        if l.isdigit():
            try:
                val = val[int(l)]
            except:
                print("ERROR, index:", l, val)
                return None
        else:
            try:
                val = val[l]
            except:
                print("ERROR, key:", l, val)
                return None
    return val

def clean_list(lst):
    cleaned = []
    for element in lst:
        if isinstance(element, np.generic):     # NumPy scalar
            cleaned.append(element.item())
        else:
            cleaned.append(element)
    return cleaned