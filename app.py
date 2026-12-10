import json
import re

import networkx as nx
import pandas as pd
import plotly.express as px
import streamlit as st
import streamlit.components.v1 as components

import graph_store
import llm
from bio_scraper import auto_extract_and_summarize_bio
from conflict_classifier import (
    classify_conflict_with_llama,
    detect_conflicts_in_brief,
    export_conflict_to_pdf,
    extract_text_from_pdf,
    get_bio_similarity_score,
)

# --- Setup ---
st.set_page_config(page_title="Legal Conflict Detector", page_icon="⚖️", layout="centered")
st.title("⚖️ Legal Conflict of Interest Detector")
st.markdown(
    "Checks an arbitrator and a lawyer for conflicts of interest under the **IBA Guidelines** (Red / Orange / Green), "
    "backs the verdict with a TF-IDF similarity score, and maps shared affiliations as a graph."
)
st.caption(f"Language model: {llm.backend_name()} · Graph: {'Neo4j' if graph_store.neo4j_enabled() else 'in-memory (NetworkX + PyVis)'}")

# --- Session state init ---
for key, default in [("arb_name", ""), ("lawyer_name", ""), ("arb_bio", ""), ("lawyer_bio", ""),
                     ("arb_sources", []), ("lawyer_sources", [])]:
    st.session_state.setdefault(key, default)
st.session_state.setdefault("graph", nx.DiGraph())


def load_sample():
    with open("data/sample_bios.json") as f:
        bios = json.load(f)
    st.session_state["arb_name"] = bios["arbitrator"]["name"]
    st.session_state["arb_bio"] = bios["arbitrator"]["bio"]
    st.session_state["lawyer_name"] = bios["lawyer"]["name"]
    st.session_state["lawyer_bio"] = bios["lawyer"]["bio"]


def autofill(role: str):
    name = st.session_state[f"{role}_name"]
    if not name.strip():
        st.session_state[f"{role}_note"] = "Enter a name first."
        return
    auto_extract_and_summarize_bio(name, role=role)


st.button("Load a sample case (Jane Doe and Alex Reed)", on_click=load_sample)

# --- Input form ---
st.subheader("📋 Arbitrator and lawyer")
c1, c2 = st.columns(2)
with c1:
    st.text_input("Arbitrator name", placeholder="Jane Doe", key="arb_name")
    st.button("🔍 Find arbitrator bio online", on_click=autofill, args=("arb",))
with c2:
    st.text_input("Lawyer name", placeholder="Alex Reed", key="lawyer_name")
    st.button("🔍 Find lawyer bio online", on_click=autofill, args=("lawyer",))

with st.form("bio_form"):
    st.text_area("Arbitrator bio", height=140, key="arb_bio", placeholder="Paste a bio, find one online, or load the sample")
    st.text_area("Lawyer bio", height=140, key="lawyer_bio", placeholder="Paste a bio, find one online, or load the sample")
    show_timeline = st.checkbox("📅 Show affiliation timeline", value=True)
    show_graph = st.checkbox("🕸 Show relationship graph", value=True)
    submitted = st.form_submit_button("🧠 Analyze conflict", type="primary")

# --- Sources found by the online search ---
for role, label in [("arb_sources", "Arbitrator"), ("lawyer_sources", "Lawyer")]:
    if st.session_state.get(role):
        with st.expander(f"🔗 {label} sources"):
            for preview in st.session_state[role]:
                st.markdown(f"- [{preview['source']}]({preview['source']})")
                st.caption(preview["summary"])

# --- Optional PDFs ---
with st.expander("📥 Upload PDFs instead (resumes or an arbitration brief)"):
    arb_pdf = st.file_uploader("Arbitrator resume (PDF)", type=["pdf"], key="arb_pdf")
    if arb_pdf:
        with st.spinner("Reading the arbitrator's resume..."):
            st.session_state["arb_bio"] = extract_text_from_pdf(arb_pdf)[:3000]
        st.success("Arbitrator bio filled in from the PDF.")
    lawyer_pdf = st.file_uploader("Lawyer resume (PDF)", type=["pdf"], key="lawyer_pdf")
    if lawyer_pdf:
        with st.spinner("Reading the lawyer's resume..."):
            st.session_state["lawyer_bio"] = extract_text_from_pdf(lawyer_pdf)[:3000]
        st.success("Lawyer bio filled in from the PDF.")
    brief_file = st.file_uploader("Legal opinion or arbitration brief (PDF)", type=["pdf"], key="brief")
    if brief_file and st.session_state["arb_name"]:
        with st.spinner("Checking the brief for conflicts involving the arbitrator..."):
            brief_result = detect_conflicts_in_brief(extract_text_from_pdf(brief_file), st.session_state["arb_name"])
        st.markdown("**Conflict check on the brief**")
        st.markdown(brief_result)


# --- Dated affiliations, read from the bios ("at Smith & Partners LLP from 2017–2020") ---
ORG_SPAN = re.compile(
    r"(?:at|with|joined)\s+([A-Z][\w&.,' ]*?(?:LLP|LLC|Inc\.?|Ltd\.?|Chambers|Group|Partners)(?: LLP)?)"
    r"[^.]*?(\d{4})\s*(?:–|-|to)\s*(\d{4}|present)", re.IGNORECASE)


def dated_affiliations(name: str, bio: str) -> list[dict]:
    rows = []
    for org, start, end in ORG_SPAN.findall(bio):
        end = str(pd.Timestamp.now().year) if end.lower() == "present" else end
        rows.append({"Name": name, "Org": org.strip(), "Start": start, "End": end})
    return rows


# --- Analysis ---
if submitted:
    arbitrator_name, lawyer_name = st.session_state["arb_name"], st.session_state["lawyer_name"]
    arbitrator_bio, lawyer_bio = st.session_state["arb_bio"], st.session_state["lawyer_bio"]
    if "no usable bio" in (arbitrator_bio + lawyer_bio).lower():
        st.error("⚠️ No usable bio was found online for one of them. Paste a bio or upload a PDF.")
    elif not arbitrator_bio.strip() or not lawyer_bio.strip():
        st.error("⚠️ Add a bio for both the arbitrator and the lawyer, or load the sample case.")
    else:
        with st.spinner("Rating the conflict under the IBA Guidelines..."):
            result = classify_conflict_with_llama(arbitrator_bio, lawyer_bio)

        st.markdown("### 📊 Conflict assessment")
        st.markdown(result)

        similarity_score = get_bio_similarity_score(arbitrator_bio, lawyer_bio)
        st.metric("Bio similarity (TF-IDF cosine)", similarity_score)
        st.caption("Above 0.5 suggests overlapping background or work worth a closer look.")

        pdf_path = export_conflict_to_pdf(arbitrator_name or "Arbitrator", lawyer_name or "Lawyer", result)
        with open(pdf_path, "rb") as pdf_file:
            st.download_button("📄 Download report as PDF", data=pdf_file, file_name="conflict_report.pdf",
                               mime="application/pdf")

        graph = st.session_state["graph"]
        graph_store.add_person(graph, arbitrator_name or "Arbitrator", arbitrator_bio, "arbitrator")
        graph_store.add_person(graph, lawyer_name or "Lawyer", lawyer_bio, "lawyer")
        if (lawyer_name and lawyer_name in arbitrator_bio) or (arbitrator_name and arbitrator_name in lawyer_bio):
            graph.add_edge(arbitrator_name, lawyer_name, label="WORKED_WITH")

        if show_timeline:
            rows = dated_affiliations(arbitrator_name, arbitrator_bio) + dated_affiliations(lawyer_name, lawyer_bio)
            st.markdown("### 📅 Affiliation timeline")
            if rows:
                df = pd.DataFrame(rows)
                df["Start"] = pd.to_datetime(df["Start"])
                df["End"] = pd.to_datetime(df["End"])
                fig = px.timeline(df, x_start="Start", x_end="End", y="Name", color="Org")
                fig.update_yaxes(autorange="reversed")
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.caption("No dated affiliations (like “at Smith & Partners LLP from 2017–2020”) were found in the bios.")

        if show_graph:
            st.markdown("### 🕸 Relationship graph")
            html_path = graph_store.render(graph)
            with open(html_path, encoding="utf-8") as f:
                components.html(f.read(), height=540, scrolling=True)

st.divider()
st.caption("Built by Yuktaa Sri Addanki · Python, Streamlit, Gemini/Ollama, scikit-learn, NetworkX/PyVis, Neo4j · "
           "[Source on GitHub](https://github.com/yuktaablitz/legal-conflict-detector). A demo, not legal advice.")
