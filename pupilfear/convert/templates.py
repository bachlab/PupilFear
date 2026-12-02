# Templates for JSON sidecars

# participants.json for description of fields in participants.tsv
participant_json_template = {
    "Description": "Participant demographic information for the fear conditioning eye-tracking dataset.",
    "participant_id": {
        "Description": "The identification of the participant."
    },
    "age": {
        "Description": "The age of the participant defined as an integer.",
        "Units": "years",
    },
    "sex": {
        "Description": "Self-reported biological sex of the participant.",
        "Levels": {
            "M": "Male",
            "F": "Female",
            "O": "Undetermined, ambiguous, or medically altered biological sex",
        },
    },
}

# sub-01_ses-01_task-DelayFearConditioning_beh.json for description of trial
beh_json_template = {
    "TaskName": "Delay Fear Conditioning",
    "TaskDescription": "Participants are presented with a series of images(CS). Some images(CSp) are followed by an aversive unconditioned stimulus (USp) while others(CSm) are not(USm).",
    "CogAtlasID": "https://www.cognitiveatlas.org/task/id/trm_5023ef8eab626/",
    "CogPOID": "http://wiki.cogpo.org/index.php?title=Classical_Conditioning_Paradigm",
    "SOA": None,  # Get from dataset_descriptor.json
    "StimulusPresentation": {
        "ScreenDistance": 0.6,
        "ScreenOrigin": ["top", "left"],
        "ScreenRefreshRate": 60,
        "ScreenResolution": [1024, 768],
        "ScreenSize": [0.386, 0.29],
    },
}


# sub-01_ses-01_task-DelayFearConditioning_events.json for marker data
# SOA will be added by data_extraction.fill_event_json()
events_json_template = {
    "onset": {
        "LongName": "Onset",
        "Description": "Stimulus onset",
        "Units": "s"
    },
    "duration": {
        "LongName": "Duration",
        "Description": "Stimulus duration",
        "Units": "s"
    },
    "event_type": {
        "LongName": "Event Type",
        "Description": "Event type as defined in abstract terms",
    },
    "TaskName": "fearconditioning",
    "TaskDescription": "Participants are presented with a series of images(CS). Some images(CSp) are followed by an aversive unconditioned stimulus (USp) while others(CSm) are not(USm).",
    "InstitutionName": "University of Zurich",
    "InstitutionAddress": "8032 Zurich",
    "InstitutionalDepartmentName": "Department of Psychiatry",
    "CogAtlasID": "https://www.cognitiveatlas.org/task/id/trm_5023ef8eab626/",
    "CogPOID": "http://wiki.cogpo.org/index.php?title=Classical_Conditioning_Paradigm",
    "Description": "PSR measurements in a delay fear conditioning task with CS and aversive US",
    "Instructions": "Indicate the difference between the physical properties of the CS stimuli"
}

eyetrack_json_template = {
    "Description": "Eye-tracking recording (gaze position and pupil size) collected during the fear conditioning task",
    "Columns": [
        "timestamp",
        "x_coordinate",
        "y_coordinate",
        "pupil_size"
    ],
    "TaskName": "fearconditioning",
    "Manufacturer": "SR-Research",
    "ManufacturersModelName": "EYELINK II CL v4.56 Aug 18 2010",
    "PhysioType": "eyetrack",
    "StartTime": 0,
    "SampleCoordinateSystem": "gaze-on-screen",
    "timestamp": {
        "LongName": "Time",
        "Description": "a continuously increasing identifier of the sampling time registered by the device",
        "Origin": "System startup",
        "Units": "s"
    },    
    "x_coordinate": {
        "LongName": "Gaze position (x)",
        "Description": "Gaze position x-coordinate of the recorded eye",
        "Units": "pixel",
    },
    "y_coordinate": {
        "LongName": "Gaze position (y)",
        "Description": "Gaze position y-coordinate of the recorded eye",
        "Units": "pixel",
    },
    "pupil_size": {
        "Description": "Pupil diameter",
        "Units": "mm"
    },
    "PhysioType": "eyetrack",
}

pupil_data_column_info = {"Columns": []}
