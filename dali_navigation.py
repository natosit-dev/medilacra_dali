"""D.7.2 navigation only: route existing views, never execute stages on selection."""

# Labels are human-facing; tuples identify existing renderer and view.
DESTINATIONS = {
    "Generate dataset": {
        "Synthetic reality": ("Reality", "Generate"),
        "Clinical documentation": ("Clinical Workflow", "Generate"),
        "Experimental attachments": ("Experiments", "Configure"),
        "FHIR patient transaction": ("Transformation", "Patient transaction"),
        "HAPI submission": ("Transformation", "Local HAPI receiver"),
        "Scenario catalog": ("Experiments", "Scenarios"),
        "Saved realities": ("Reality", "Datasets"),
        "Saved clinical datasets": ("Clinical Workflow", "Datasets"),
        "Saved experiments": ("Experiments", "Datasets"),
    },
    "Inspect data": {
        "Explore reality": ("Reality", "Explore"),
        "Clinical chart review": ("Clinical Workflow", "Chart Review"),
        "Saved realities": ("Reality", "Datasets"),
        "Saved clinical datasets": ("Clinical Workflow", "Datasets"),
        "Clinical context": ("Transformation", "Clinical context"),
        "Clinical mappings": ("Transformation", "Clinical mappings"),
        "FHIR patient transaction": ("Transformation", "Patient transaction"),
        "Local HAPI receiver": ("Transformation", "Local HAPI receiver"),
    },
    "Research evidence": {
        "Experiment comparison": ("Experiments", "Compare"),
        "Saved experiments": ("Experiments", "Datasets"),
        "Saved clinical datasets": ("Clinical Workflow", "Datasets"),
        "Scenario catalog": ("Experiments", "Scenarios"),
        "Transformation executions": ("Transformation", "Executions"),
        "Clinical context": ("Transformation", "Clinical context"),
        "Clinical mappings": ("Transformation", "Clinical mappings"),
        "FHIR patient transaction": ("Transformation", "Patient transaction"),
        "Local HAPI receiver": ("Transformation", "Local HAPI receiver"),
        "Lineage and package inspection": ("Utilities", "Inspection"),
    },
    "Utilities": {
        "SQL Viewer": ("Utilities", "SQL Viewer"),
        "Reference Data": ("Utilities", "Reference Data"),
        "Inspection": ("Utilities", "Inspection"),
        "Saved realities": ("Reality", "Datasets"),
        "Saved experiments": ("Experiments", "Datasets"),
        "Mapping artifacts": ("Transformation", "Artifacts"),
        "Mapping configuration": ("Transformation", "Configuration"),
        "Execute mapping": ("Transformation", "Execute"),
        "Clinical context": ("Transformation", "Clinical context"),
        "Clinical mappings": ("Transformation", "Clinical mappings"),
    },
}


def locate_view(category, view, preferred=None):
    """Find a route, preferring a requested destination when available."""
    order = ([preferred] if preferred in DESTINATIONS else []) + [
        d for d in DESTINATIONS if d != preferred
    ]
    for destination in order:
        for label, target in DESTINATIONS[destination].items():
            if target == (category, view):
                return destination, label
    raise ValueError(f"Unknown workbench view: {category}/{view}")


def request_view(category, view, preferred=None):
    import streamlit as st
    st.session_state["d7_navigation_request"] = locate_view(category, view, preferred)


def navigation():
    import streamlit as st
    requested = st.session_state.pop("d7_navigation_request", None)
    if requested:
        destination, label = requested
        st.session_state["d7_destination"] = destination
        st.session_state["d7_view:" + destination] = label
    destination = st.radio("Destination", list(DESTINATIONS), key="d7_destination")
    views = DESTINATIONS[destination]
    generating = destination == "Generate dataset"
    label = st.selectbox("Stage" if generating else "View", list(views),
                         key="d7_view:" + destination)
    if generating:
        st.checkbox("Show Virgil explanations", value=st.session_state.get("virgil_enabled", True),
                    key="d7_virgil")
        st.session_state["virgil_enabled"] = st.session_state["d7_virgil"]
    return destination, views[label]


# The remaining Generate routes are saved datasets and the scenario catalog.
STAGE_VIEWS = {
    "reality": "Synthetic reality",
    "documentation": "Clinical documentation",
    "attachment": "Experimental attachments",
    "transformation": "FHIR patient transaction",
    "hapi": "HAPI submission",
}


def selected_stage():
    import streamlit as st
    label = st.session_state["d7_view:Generate dataset"]
    return next((key for key, view in STAGE_VIEWS.items() if view == label), None)
