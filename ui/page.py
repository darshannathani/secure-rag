"""One question, two people, side by side."""

import streamlit as st

from app.config import DEMO_USERS
from ui import client

VERSIONS = {"secure": "Database rules", "leaky": "App filter"}

st.set_page_config(page_title="Row-level secure RAG", layout="wide")
st.title("Same question, different people")
st.write(
    "Both people ask the same question about company documents. "
    "Each should see only what they are allowed to read."
)

with st.form("ask"):
    question = st.text_input("Question", "Are any big changes coming?")
    version = st.radio(
        "Who checks permissions?", list(VERSIONS), format_func=VERSIONS.get, horizontal=True
    )
    forget_filter = st.checkbox(
        "Forget the filter",
        help="Simulates a developer leaving the permission filter out of the app code.",
    )
    sides = st.columns(2)
    users = [
        side.selectbox(label, list(DEMO_USERS), index=index, format_func=DEMO_USERS.get)
        for side, label, index in zip(sides, ("Left person", "Right person"), (0, 2))
    ]
    asked = st.form_submit_button("Ask both", type="primary")


def show(user_id: str) -> None:
    st.subheader(DEMO_USERS[user_id])
    try:
        with st.spinner("Asking..."):
            reply = client.ask_as(user_id, question, version, forget_filter)
    except client.ApiProblem as problem:
        st.error(str(problem))
        return
    # Answers and documents are shown as plain text, never as Markdown or HTML,
    # so nothing written inside a document can become a link or an image.
    st.text(reply["answer"])
    if reply["sources"]:
        st.caption("Sources")
        for title in reply["sources"]:
            st.text(f"• {title}")
        with st.expander("Passages this person received"):
            for chunk in reply["chunks"]:
                st.text(chunk["title"])
                st.code(chunk["text"], language=None, wrap_lines=True)


if asked:
    if version == "leaky":
        st.warning("Deliberately insecure version, for comparison only.")
    for column, user_id in zip(st.columns(2), users):
        with column:
            show(user_id)
