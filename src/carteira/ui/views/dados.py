"""Dados: update collectors, data freshness, CVM identifiers, PDF upload, documents and extraction."""

import streamlit as st

from carteira import messages as m
from carteira.services import data_status, documents, identifiers, portfolio, updates
from carteira.ui import context, fmt, widgets

UPDATE_RESULT, UPLOAD_RESULT, EXTRACT_RESULT = "dados_update", "dados_upload", "dados_extract"

st.title(m.UI_PAGE_TITLES["dados"])
st.caption(m.UI_DADOS_CAPTION)
widgets.show_flash()
tab_upd, tab_status, tab_ids, tab_up, tab_docs = st.tabs([m.UI_TAB_UPDATE, m.UI_TAB_STATUS, m.UI_TAB_IDS,
                                                          m.UI_TAB_UPLOAD, m.UI_TAB_DOCUMENTS])


def file_results_table(results: list[documents.FileResult]) -> None:
    tones = {"identified": "ok", "needs_review": "warn", "duplicate": "muted", "skipped": "warn", "rejected": "block"}
    widgets.table([{m.UI_COL_FILE: r.name, m.UI_COL_RESULT: m.UI_FILE_RESULT_LABELS[r.result],
                    m.UI_COL_ASSET: r.ticker or m.UI_NONE, m.UI_COL_SAVED_AS: r.saved_as or m.UI_NONE,
                    m.UI_COL_DETAILS: r.detail or ""} for r in results],
                  tone_column=m.UI_COL_RESULT, tones=[tones[r.result] for r in results])


with context.connection() as conn:
    # --- update ----------------------------------------------------------------------
    with tab_upd:
        st.caption(m.UI_UPDATE_HELP)
        names = updates.sources()
        only, clicked = None, st.button(m.UI_UPDATE_ALL, type="primary", icon=":material/sync:")
        cols = st.columns(len(names))
        for col, name in zip(cols, names):
            if col.button(m.UI_UPDATE_ONE.format(label=m.UPDATE_LABELS[name]), key=f"update_{name}",
                          width="stretch"):
                only, clicked = name, True
        if clicked:
            with st.status(m.UI_UPDATE_RUNNING, expanded=True) as box:
                outcome = updates.run_update(conn, only, progress=lambda name, i, n: box.write(
                    m.UI_UPDATE_STEP.format(index=i + 1, total=n, label=m.UPDATE_LABELS.get(name, name))))
                box.update(label=m.UI_UPDATE_DONE_OK if outcome.ok
                           else m.UI_UPDATE_DONE_FAIL.format(count=outcome.failure_count),
                           state="complete" if outcome.ok else "error", expanded=False)
            st.cache_data.clear()
            st.session_state[UPDATE_RESULT] = outcome
        outcome = st.session_state.get(UPDATE_RESULT)
        if outcome is not None:
            if outcome.fatal:
                st.error(m.ERR_PREFIX.format(message=outcome.fatal), icon=":material/error:")
            elif outcome.ok:
                st.success(m.UI_UPDATE_DONE_OK)
            else:
                st.warning(m.UI_UPDATE_DONE_FAIL.format(count=outcome.failure_count))
            if outcome.results:
                widgets.table([{m.UI_COL_SOURCE: m.UPDATE_LABELS.get(r.name, r.name), m.UI_COL_ADDED: r.added,
                                m.UI_COL_RESULT: m.UI_UPDATE_RESULT_OK if r.ok else m.UI_UPDATE_RESULT_FAIL,
                                m.UI_COL_DETAILS: " · ".join([*r.failures, *r.warnings])}
                               for r in outcome.results],
                              tone_column=m.UI_COL_RESULT, tones=["ok" if r.ok else "block" for r in outcome.results])

    # --- freshness -----------------------------------------------------------------------
    with tab_status:
        status = data_status.status(conn)
        st.caption(m.UI_STATUS_HELP.format(price_days=status.price_days, cvm_days=status.cvm_days))
        if not status.rows:
            st.info(m.UI_STATUS_EMPTY, icon=":material/info:")
        else:
            st.markdown(m.UI_STATUS_SUMMARY_STALE.format(count=status.stale_count) if status.stale_count
                        else m.UI_STATUS_SUMMARY_OK)
            c1, c2 = st.columns([3, 1])
            chosen = c1.multiselect(m.UI_FILTER_CLASS, list(portfolio.ASSET_CLASSES), default=list(portfolio.ASSET_CLASSES),
                                    format_func=fmt.class_label, key="status_classes")
            stale_only = c2.checkbox(m.UI_STATUS_STALE_ONLY, key="status_stale_only")
            rows = data_status.filter_rows(status.rows, chosen, stale_only)
            if not rows:
                st.info(m.UI_STATUS_NONE_MATCH)
            else:
                widgets.table([{m.UI_COL_ASSET: r.label, m.UI_COL_CLASS: fmt.class_label(r.asset_class),
                                m.UI_COL_LAST_PRICE: fmt.day(r.last_price, r.price_applicable),
                                m.UI_COL_LAST_CVM: fmt.day(r.last_cvm, r.cvm_applicable),
                                m.UI_COL_LAST_INDICATOR: fmt.month(r.last_indicator),
                                m.UI_COL_SITUATION: m.UI_STALE if r.stale else m.UI_FRESH} for r in rows],
                              tone_column=m.UI_COL_SITUATION, tones=["warn" if r.stale else "ok" for r in rows])

    # --- CVM identifiers -----------------------------------------------------------------
    with tab_ids:
        st.caption(m.UI_IDS_HELP)
        missing = identifiers.missing_ids(conn)
        if not missing:
            st.success(m.UI_IDS_NONE)
        else:
            edited = st.data_editor(
                [{m.UI_COL_TICKER: x.ticker, m.UI_COL_CLASS: fmt.class_label(x.asset_class),
                  m.UI_COL_CNPJ: x.cnpj or "", m.UI_COL_CVM_CODE: x.cvm_code or ""} for x in missing],
                hide_index=True, width="stretch", key="ids_editor", disabled=[m.UI_COL_TICKER, m.UI_COL_CLASS],
                column_config={m.UI_COL_CNPJ: st.column_config.TextColumn(max_chars=18),
                               m.UI_COL_CVM_CODE: st.column_config.TextColumn(max_chars=10)})
            if st.button(m.UI_IDS_SAVE, type="primary", icon=":material/save:"):
                outcomes = []
                for row in edited:
                    cnpj = (row.get(m.UI_COL_CNPJ) or "").strip() or None
                    cvm = (row.get(m.UI_COL_CVM_CODE) or "").strip() or None
                    if cnpj or cvm:
                        outcomes.append(identifiers.set_ids(conn, row[m.UI_COL_TICKER], cnpj, cvm))
                if not outcomes:
                    st.warning(m.UI_IDS_NO_CHANGES)
                elif all(o.ok for o in outcomes):
                    widgets.changed(True, " ".join(o.message for o in outcomes))
                else:
                    for o in outcomes:
                        (st.success if o.ok else st.error)(o.message)
                    st.cache_data.clear()

    # --- PDF upload --------------------------------------------------------------------------
    with tab_up:
        limit_mb = documents.upload_max_bytes() // (1024 * 1024)
        st.caption(m.UI_UPLOAD_HELP.format(limit=limit_mb))
        files = st.file_uploader(m.UI_UPLOAD_FILES, type=["pdf"], accept_multiple_files=True, key="pdf_upload")
        b1, b2, _ = st.columns([1, 1, 2])
        if b1.button(m.UI_UPLOAD_BUTTON, type="primary", disabled=not files, icon=":material/upload_file:"):
            with st.spinner(m.UI_UPLOAD_RUNNING):
                st.session_state[UPLOAD_RESULT] = documents.upload_and_process(
                    conn, [(f.name, f.getvalue()) for f in files])
            st.cache_data.clear()
        if b2.button(m.UI_UPLOAD_INBOX_BUTTON, icon=":material/inbox:"):
            with st.spinner(m.UI_UPLOAD_RUNNING):
                st.session_state[UPLOAD_RESULT] = documents.process_inbox(conn)
            st.cache_data.clear()
        results = st.session_state.get(UPLOAD_RESULT)
        if results is not None:
            if not results:
                st.info(m.UI_UPLOAD_INBOX_EMPTY)
            else:
                st.markdown("**" + m.UI_UPLOAD_RESULTS + "**")
                file_results_table(results)

    # --- documents / manual assignment / extraction -----------------------------------------------
    with tab_docs:
        status_filter = st.selectbox(m.UI_DOCS_FILTER, [None, *documents.STATUSES], key="docs_status",
                                     format_func=lambda s: m.UI_DOCS_ALL if s is None else m.UI_DOC_STATUS_BADGES[s])
        all_docs = documents.list_documents(conn)
        docs = documents.list_documents(conn, status_filter)
        if not all_docs:
            st.info(m.UI_DOCS_EMPTY, icon=":material/info:")
        elif not docs:
            st.info(m.UI_DOCS_NONE_MATCH)
        else:
            tones = {"pending_extraction": "muted", "needs_review": "warn", "duplicate": "muted",
                     "extracted": "ok", "extraction_failed": "block"}
            widgets.table([{m.UI_COL_ID: d.id, m.UI_COL_FILE: d.filename, m.UI_COL_ASSET: d.ticker or m.UI_NONE,
                            m.UI_COL_REFERENCE: fmt.month(d.reference_month),
                            m.UI_COL_STATUS: m.UI_DOC_STATUS_BADGES[d.status], m.UI_COL_REASON: d.reason or ""}
                           for d in docs], tone_column=m.UI_COL_STATUS, tones=[tones[d.status] for d in docs])

        review_docs = [d for d in all_docs if d.status == "needs_review"]
        if review_docs:
            st.subheader(m.UI_ASSIGN_TITLE)
            st.caption(m.UI_ASSIGN_HELP)
            choices = documents.asset_choices(conn)
            if not choices:
                st.info(m.UI_ASSIGN_NO_ASSETS)
            else:
                c1, c2, c3 = st.columns([3, 2, 1], vertical_alignment="bottom")
                doc_id = c1.selectbox(m.UI_ASSIGN_DOC, [d.id for d in review_docs], key="assign_doc",
                                      format_func={d.id: f"#{d.id} · {d.filename} · {d.reason or ''}"
                                                   for d in review_docs}.get)
                asset_id = c2.selectbox(m.UI_ASSIGN_ASSET, [a.asset_id for a in choices], key="assign_asset",
                                        format_func={a.asset_id: f"{a.label} ({fmt.class_label(a.asset_class)})"
                                                     for a in choices}.get)
                if c3.button(m.UI_ASSIGN_BUTTON, type="primary", width="stretch"):
                    out = documents.assign_asset(conn, doc_id, asset_id)
                    widgets.changed(out.ok, out.message)

        st.subheader(m.UI_EXTRACT_TITLE)
        pending_count = sum(1 for d in all_docs if d.status == "pending_extraction")
        st.caption(m.UI_EXTRACT_PENDING.format(count=pending_count))
        if st.button(m.UI_EXTRACT_BUTTON, disabled=pending_count == 0, icon=":material/play_arrow:"):
            with st.spinner(m.UI_EXTRACT_RUNNING):
                st.session_state[EXTRACT_RESULT] = documents.run_extraction(conn)
            st.cache_data.clear()
            st.rerun()
        ext = st.session_state.get(EXTRACT_RESULT)
        if ext is not None:
            summary = m.UI_EXTRACT_SUMMARY.format(total=ext.total, extracted=ext.extracted, failed=len(ext.failed),
                                                  valid=ext.valid, needs_review=ext.needs_review)
            (st.warning if ext.failed or ext.needs_review else st.success)(summary)
            if ext.failed:
                widgets.table([{m.UI_COL_FILE: name, m.UI_COL_REASON: reason} for name, reason in ext.failed])
            if ext.needs_review:
                st.page_link("views/revisao.py", label=m.UI_EXTRACT_REVIEW_LINK, icon=":material/arrow_forward:")
