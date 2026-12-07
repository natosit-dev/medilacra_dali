"""MediLacra DALI — local synthetic reality workbench."""
from pathlib import Path
import logging

import streamlit as st

from utils.db import get_db_path
from dali_workspaces_ui import sidebar_workspace
from dali_fhir.workspace import transformation_page
from utilities_workspace import utilities_page, reconcile_utility_database
from reality_workbench import reality_page, sidebar_summary
from documentation.experiment_workspace import experiment_page, sidebar_experiment
from documentation.clinical_workspace import clinical_page, sidebar_clinical


st.set_page_config(page_title="MediLacra DALI", layout="wide")
st.title("MediLacra DALI")
st.caption("Drug Allergy Labeling Investigations · synthetic reality and experimental records")


with st.sidebar:
    st.header("Workbench")
    category = st.radio("Category", ["Reality", "Clinical Workflow", "Experiments", "Transformation", "Utilities"],
                        key="category")
    db = sidebar_workspace(get_db_path())
    st.caption("Local synthetic data. No patient data from clinical systems.")

try:
    if not db.strip():
        st.warning("Enter a database path.")
    else:
        db = str(Path(db).expanduser().resolve())
        reconcile_utility_database(db)
        if category == "Reality":
            reality_page(db)
        elif category == "Clinical Workflow":
            clinical_page(db)
        elif category == "Experiments":
            experiment_page(db)
        elif category == "Transformation":
            transformation_page(db)
        else:
            utilities_page(db)
        with st.sidebar:
            sidebar_summary(db)
            sidebar_clinical(db)
            sidebar_experiment(db)
except Exception as exc:
    logging.getLogger("MediLacra").exception("Workbench operation failed")
    st.error(f"Workbench error: {exc}")
