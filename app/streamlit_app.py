"""Streamlit arayüzü (Rol E). Çalıştır: streamlit run app/streamlit_app.py

Arayüz yalnızca graph.runner.stream_research ve RunEvent şemasını kullanır.
"""

import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

from config import settings  # noqa: E402
from graph.events import RunEvent  # noqa: E402
from graph.history import load_run  # noqa: E402
from graph.pdf_export import markdown_to_pdf  # noqa: E402
from graph.runner import stream_research  # noqa: E402
from graph.state import Report  # noqa: E402

logger = logging.getLogger(__name__)

NODE_LABELS = {"scope": "Kapsam kontrolü", "refuse": "Kapsam dışı", "planner": "Planner",
               "searcher": "Searcher", "reader": "Reader", "critic": "Critic", "writer": "Writer"}

NODE_PROGRESS = {"planner": 1, "searcher": 2, "reader": 3, "critic": 4, "writer": 5}


def history_label(path: Path) -> str:
    try:
        with path.open(encoding="utf-8") as log:
            record = json.loads(log.readline())
        if isinstance(record, dict) and isinstance(record.get("question"), str):
            question = " ".join(record["question"].split())
            if question:
                return f"{question} · {path.stem}"
    except (OSError, ValueError):
        return path.stem
    return path.stem


def open_saved_run(path: Path) -> None:
    """Seçilen kaydın raporunu ve kaynaklarını ana alana taşır; canlı çalışmanın gösterdiği bölümle aynıdır."""
    for key in ("research_report", "research_pdf", "saved_run"):
        st.session_state.pop(key, None)
    try:
        run = load_run(path)
    except OSError:
        st.session_state.saved_run = {"error": "Çalışma kaydı okunamadı. Listeyi yenileyip tekrar deneyin."}
        return
    st.session_state.saved_run = {"question": run.question, "sources": run.sources, "run_id": path.stem}
    if run.report_markdown:
        st.session_state.research_report = run.report_markdown
        try:
            st.session_state.research_pdf = markdown_to_pdf(run.report_markdown)
        except Exception:
            logger.exception("PDF raporu oluşturulamadı")
            st.session_state.research_pdf = None


def show_saved_run(saved: dict) -> None:
    if "error" in saved:
        st.warning(saved["error"])
        return
    st.subheader("Kaydedilmiş çalışma")
    st.caption(f"{saved['question'] or saved['run_id']} · {saved['run_id']}")
    if "research_report" not in st.session_state:
        st.info("Bu kayıtta rapor yok; çalışma yarıda kalmış olabilir.")
    with st.expander(f"Kaynaklar ({len(saved['sources'])})"):
        for source in saved["sources"]:
            with st.container(border=True):
                st.text(source["title"])
                st.caption(source["kind"])
                if source["url"].startswith(("https://", "http://")):
                    st.link_button("Kaynağı aç", source["url"])


def show_history() -> None:
    log_dir = Path(settings.log_dir)
    try:
        logs = {
            path.stem: path for path in sorted(log_dir.glob("*.jsonl"), reverse=True)
            if path.is_file() and not path.is_symlink()
        }
        if not logs:
            st.info("Henüz kaydedilmiş araştırma yok.")
            return
        selected = st.selectbox("Çalışma kaydı", list(logs), format_func=lambda run_id: history_label(logs[run_id]))
        st.button("Raporu ve kaynakları göster", on_click=open_saved_run, args=(logs[selected],))
        skipped = 0
        with logs[selected].open(encoding="utf-8", errors="replace") as log:
            for index, line in enumerate(log, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    node = record["node"]
                    seconds = float(record["seconds"])
                    output = record["output"]
                    if not isinstance(node, str) or not isinstance(output, dict):
                        raise ValueError("Geçersiz ajan kaydı")
                except (KeyError, TypeError, ValueError):
                    skipped += 1
                    continue
                with st.expander(f"{index}. {NODE_LABELS.get(node, node)} · {seconds:.2f} sn"):
                    st.json(output, expanded=False)
        if skipped:
            st.warning(f"Okunamayan {skipped} kayıt satırı atlandı.")
    except OSError:
        st.warning("Çalışma kaydı okunamadı. Listeyi yenileyip tekrar deneyin.")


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
with st.sidebar:
    st.header("Geçmiş çalışmalar")
    show_history()

question = st.text_input("Araştırma sorusu", placeholder="Örn. Küçük dil modelleri RAG'de ne kadar başarılı?")

if st.button("Araştır", type="primary", disabled=not question):
    st.session_state.pop("research_report", None)
    st.session_state.pop("research_pdf", None)
    st.session_state.pop("saved_run", None)
    summary = {}
    progress = st.progress(0, text="Araştırma başlatılıyor")
    rounds = {}
    events = iter(stream_research(question))
    waiting_message = "Araştırma hazırlanıyor…"
    while True:
        with st.spinner(waiting_message):
            ev = next(events, None)
        if ev is None:
            break
        if ev.kind == "run_started":
            progress.progress(0, text="Araştırma başladı")
            waiting_message = "Soru değerlendiriliyor…"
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
                waiting_message = (
                    "Kaynaklar aranıyor veya inceleniyor. Bu adımlar birkaç dakika sürebilir…"
                    if ev.node in {"planner", "searcher"}
                    else "Araştırmanın sonraki adımı işleniyor…"
                )
        elif ev.kind == "run_finished":
            progress.progress(1.0, text=ev.message)
            duration_seconds = ev.elapsed
            summary = ev.data
            if summary["report"]:
                report = Report.model_validate(summary["report"])
                st.session_state.research_report = report.markdown
                try:
                    st.session_state.research_pdf = markdown_to_pdf(report.markdown)
                except Exception:
                    logger.exception("PDF raporu oluşturulamadı")
                    st.session_state.research_pdf = None
            break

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

if "saved_run" in st.session_state:
    show_saved_run(st.session_state.saved_run)

if "research_report" in st.session_state:
    st.divider()
    markdown = st.session_state.research_report
    st.markdown(markdown)
    st.download_button("Raporu indir (.md)", markdown, file_name="rapor.md", mime="text/markdown")
    if st.session_state.get("research_pdf") is None:
        st.warning("PDF hazırlanamadı. Raporu Markdown olarak indirebilirsiniz.")
    else:
        st.download_button(
            "Raporu indir (.pdf)", st.session_state.research_pdf, file_name="rapor.pdf", mime="application/pdf",
        )
