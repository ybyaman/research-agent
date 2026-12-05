"""Streamlit arayüzü (Rol E). Çalıştır: streamlit run app/streamlit_app.py

Arayüz yalnızca graph.runner.stream_research ve RunEvent şemasını kullanır.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

from config import settings  # noqa: E402
from graph.events import RunEvent  # noqa: E402
from graph.runner import stream_research  # noqa: E402
from graph.state import Report  # noqa: E402

NODE_LABELS = {"scope": "Kapsam kontrolü", "refuse": "Kapsam dışı", "planner": "Planner",
               "searcher": "Searcher", "reader": "Reader", "critic": "Critic", "writer": "Writer"}

NODE_PROGRESS = {"planner": 1, "searcher": 2, "reader": 3, "critic": 4, "writer": 5}


def show_step(event: RunEvent) -> None:
    node = NODE_LABELS.get(event.node, event.node)
    with st.expander(f"{node} · {event.message}", expanded=event.node == "searcher"):
        if event.node == "searcher":
            for source in event.data.get("sources", []):
                with st.container(border=True):
                    st.text(source["title"])
                    st.caption(source["kind"])
                    if source["url"].startswith(("https://", "http://")):
                        st.link_button("Kaynağı aç", source["url"])
        else:
            st.json(event.data, expanded=False)


st.set_page_config(page_title="Research Assistant", layout="wide")
st.title("Multi-Agent Research Assistant")
st.caption(f"Mod: {'mock' if settings.is_mock else 'real'} · Model: {settings.llm_model}")

question = st.text_input("Araştırma sorusu", placeholder="Örn. Küçük dil modelleri RAG'de ne kadar başarılı?")

if st.button("Araştır", type="primary", disabled=not question):
    report = None
    summary = {}
    progress = st.progress(0, text="Araştırma başlatılıyor")
    rounds = {}
    for ev in stream_research(question):
        if ev.kind == "run_started":
            progress.progress(0, text="Araştırma başladı")
        elif ev.kind in {"node_finished", "node_error"}:
            if ev.round not in rounds:
                rounds[ev.round] = st.container()
                rounds[ev.round].subheader(f"Tur {ev.round}" if ev.round else "Hazırlık")
            with rounds[ev.round]:
                if ev.kind == "node_finished":
                    show_step(ev)
                else:
                    node = NODE_LABELS.get(ev.node, ev.node)
                    st.warning(f"{node} adımında sorun oluştu. Araştırma yedek çıktıyla devam etti.")
                    with st.expander("Hata ayrıntısı"):
                        st.text(ev.data.get("message", ev.message))
            if ev.kind == "node_finished":
                steps = max(ev.round - 1, 0) * 4 + NODE_PROGRESS.get(ev.node, 0)
                progress.progress(min(steps / (settings.max_rounds * 4 + 1), 0.99), text=ev.message)
        elif ev.kind == "run_finished":
            progress.progress(1.0, text=ev.message)
            duration_seconds = ev.elapsed
            summary = ev.data
            if summary["report"]:
                report = Report.model_validate(summary["report"])

    if summary:
        cols = st.columns(5)
        cols[0].metric("Tur", summary["rounds"])
        cols[1].metric("Kaynak", summary["source_count"])
        cols[2].metric("Bulgu", summary["fact_count"])
        cols[3].metric("LLM çağrısı", int(summary["llm"]["calls"]))
        cols[4].metric("Hata", summary["error_count"])
        usage = summary["llm"]
        duration, input_tokens, output_tokens = st.columns(3)
        duration.metric("Toplam süre", f"{duration_seconds:.2f} sn")
        input_tokens.metric("Girdi tokenı", int(usage["prompt_tokens"]))
        output_tokens.metric("Çıktı tokenı", int(usage["output_tokens"]))

    if report:
        st.divider()
        st.markdown(report.markdown)
        st.download_button("Raporu indir (.md)", report.markdown, file_name="rapor.md")
