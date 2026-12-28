"""MediLacra DALI — local synthetic reality workbench."""
from pathlib import Path
import logging

import streamlit as st

from utils.db import get_db_path
from dali_workspaces_ui import sidebar_workspace, show_run_context
from dali_navigation import navigation, selected_stage
from dali_fhir.workspace import transformation_page
from utilities_workspace import utilities_page, reconcile_utility_database
from reality_workbench import reality_page, sidebar_summary
from documentation.experiment_workspace import experiment_page, sidebar_experiment
from documentation.clinical_workspace import clinical_page, sidebar_clinical

st.set_page_config(page_title="MediLacra DALI", layout="wide")
st.title("MediLacra DALI")
st.caption("Drug Allergy Labeling Investigations · synthetic reality and experimental records")

try:
    with st.sidebar:
        st.header("Workbench")
        # Registration updates the workspace key before the selector is built.
        # Reserve its visual position below navigation without changing that order.
        selection = st.container()
        routes = st.container()
        advanced = st.container()
        with selection:
            db = sidebar_workspace(get_db_path(), advanced=advanced)
        with routes:
            destination, (category, view) = navigation()
        st.caption("Local synthetic data. No patient data from clinical systems.")
    if not db.strip():
        st.warning("Enter a database path.")
    else:
        db = str(Path(db).expanduser().resolve())
        reconcile_utility_database(db)
        stage = selected_stage() if destination == "Generate dataset" else None
        if not stage:
            st.caption(destination + " / " + view)
        context = st.empty()
        pages = {"Reality": reality_page, "Clinical Workflow": clinical_page,
                 "Experiments": experiment_page, "Transformation": transformation_page,
                 "Utilities": utilities_page}
        if destination in ("Inspect data", "Research evidence") and category == "Transformation" and view != "Executions":
            st.caption("Shared technical view · execution and submission remain explicit actions.")
        pages[category](db, view)
        with st.sidebar, st.expander("Current inspection selection"):
            sidebar_summary(db)
            sidebar_clinical(db)
            sidebar_experiment(db)
        with context.container():
            show_run_context(db, stage=stage, show_evidence=destination == "Research evidence")
except Exception as exc:
    logging.getLogger("MediLacra").exception("Workbench operation failed")
    st.error(f"Workbench error: {exc}")
