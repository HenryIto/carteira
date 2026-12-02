"""Configurações: structured and raw editors for config/*.toml, diff before save, backups and restore."""

import streamlit as st

from carteira import messages as m
from carteira.services import config_files as cfg
from carteira.ui import fmt, widgets

PENDING = "cfg_pending"            # (relative path, new text) waiting for confirmation
EDIT_FILES = [f for f in cfg.EDITABLE if f != "sources.toml"]


def label(name: str) -> str:
    return m.UI_CFG_FIELD_LABELS.get(name, name)


def value_text(value) -> str:
    if value is None:
        return m.UI_NONE
    if isinstance(value, bool):
        return fmt.yes_no(value)
    if isinstance(value, float | int):
        return m.format_decimal(value, 4).rstrip("0").rstrip(",")
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return str(value)


def field_input(f: cfg.Field, key: str, name: str | None = None):
    """One input widget per field kind; returns the typed value."""
    name = name or label(f.name)
    if f.kind == "bool":
        return st.checkbox(name, value=bool(f.value), key=key, help=m.UI_CFG_NON_BLOCKING_HELP)
    if f.kind == "float":
        return st.number_input(name, value=float(f.value), min_value=None if f.low is None else float(f.low),
                               max_value=None if f.high is None else float(f.high), format="%g", key=key)
    if f.kind == "int":
        return int(st.number_input(name, value=int(f.value), min_value=None if f.low is None else int(f.low),
                                   step=1, key=key))
    if f.kind == "choice":
        return st.selectbox(name, list(f.choices), index=list(f.choices).index(f.value), key=key,
                            format_func=lambda c: m.UI_CFG_FALLBACK_LABELS.get(c, c))
    if f.kind == "multi":
        return st.multiselect(name, list(f.choices), default=list(f.value), key=key,
                              format_func=lambda c: f"{c} — {m.ALERT_TEXTS.get(c, c)}"[:90])
    if f.kind == "month":
        return st.text_input(name, value=str(f.value), key=key).strip()
    if f.kind == "int_list":
        text = st.text_input(name, value=", ".join(map(str, f.value)), key=key)
        try:
            return [int(x) for x in text.replace(";", ",").split(",") if x.strip()]
        except ValueError:
            return []
    return f.value


def structured_form(rel: str, items: list[cfg.Field]) -> dict | None:
    """Render the editor; returns {field id: value} when submitted."""
    values = {}
    with st.form(f"cfg_form_{rel}", enter_to_submit=False, border=False):
        groups: dict[str, list[cfg.Field]] = {}
        for f in items:
            groups.setdefault(f.group, []).append(f)
        for group, fields_ in groups.items():
            title = (m.UI_CFG_SET.format(name=group) if rel.startswith("analysts/")
                     else m.UI_CFG_SECTION_LABELS.get(group, group))
            with st.expander(title, expanded=not rel.startswith("analysts/") or len(groups) == 1):
                if rel.startswith("analysts/"):
                    criteria: dict[str, list[cfg.Field]] = {}
                    for f in fields_:
                        criteria.setdefault(f.item, []).append(f)
                    for item, parts in criteria.items():
                        st.markdown(f"**{fmt.criterion_name(item)}** · "
                                    f"{m.UI_CFG_DIRECTION_LABELS.get(parts[0].direction, parts[0].direction)}")
                        cols = st.columns([1, 1, 1, 1], vertical_alignment="bottom")
                        for col, f in zip(cols, parts):
                            with col:
                                values[f.id] = field_input(f, f"cfg::{rel}::{f.id}")
                else:
                    cols = st.columns(2)
                    for i, f in enumerate(fields_):
                        with cols[i % 2]:
                            name = None
                            if f.sub is not None:
                                name = f"{fmt.indicator_name(f.item)} · {label(f.name)}"
                            elif f.group == "jump":
                                name = fmt.indicator_name(f.item)
                            values[f.id] = field_input(f, f"cfg::{rel}::{f.id}", name)
        submitted = st.form_submit_button(m.UI_CFG_REVIEW, icon=":material/difference:", type="primary")
    return values if submitted else None


def review(rel: str, current: str) -> None:
    """Diff of the pending text against the file, then save (with backup) or discard."""
    pending = st.session_state.get(PENDING)
    if not pending or pending[0] != rel:
        return
    new_text = pending[1]
    with st.container(border=True):
        st.markdown(f"#### :material/difference: {m.UI_CFG_DIFF_TITLE}")
        changes = cfg.changes(current, new_text)
        if changes:
            widgets.table([{m.UI_CFG_COL_KEY: c.key, m.UI_COL_BEFORE: value_text(c.before),
                            m.UI_COL_AFTER: value_text(c.after)} for c in changes])
        with st.expander(m.UI_CFG_DIFF_TEXT, expanded=not changes):
            st.code(cfg.unified_diff(rel, current, new_text) or m.UI_CFG_NO_CHANGES, language="diff")
        c1, c2 = st.columns(2)
        if c1.button(m.UI_CFG_SAVE, type="primary", icon=":material/save:", key=f"save_{rel}", width="stretch"):
            outcome = cfg.save(rel, new_text)
            st.session_state.pop(PENDING, None)
            widgets.changed(outcome.ok, outcome.message if outcome.ok else m.UI_ERROR_ACTION.format(message=outcome.message))
        if c2.button(m.UI_CFG_CANCEL, icon=":material/undo:", key=f"cancel_{rel}", width="stretch"):
            st.session_state.pop(PENDING, None)
            for k in [k for k in st.session_state if str(k).startswith(f"cfg::{rel}::") or k == f"raw::{rel}"]:
                del st.session_state[k]
            st.rerun()


def propose(rel: str, current: str, new_text: str) -> None:
    errors = cfg.validate(rel, new_text)
    if errors:
        st.error(m.UI_CFG_INVALID.format(errors="; ".join(errors)), icon=":material/block:")
    elif new_text == current:
        st.info(m.UI_CFG_NO_CHANGES, icon=":material/info:")
        st.session_state.pop(PENDING, None)
    else:
        st.session_state[PENDING] = (rel, new_text)


def raw_editor(rel: str, current: str) -> None:
    with st.expander(m.UI_CFG_ADVANCED, icon=":material/code:"):
        text = st.text_area(m.UI_CFG_ADVANCED, value=current, height=360, key=f"raw::{rel}",
                            help=m.UI_CFG_RAW_HELP, label_visibility="collapsed")
        if st.button(m.UI_CFG_RAW_CHECK, key=f"rawcheck_{rel}", icon=":material/rule:"):
            propose(rel, current, text)


st.title(m.UI_PAGE_TITLES["configuracoes"])
st.caption(m.UI_CFG_CAPTION)
widgets.show_flash()
st.warning(m.UI_CFG_PLACEHOLDER, icon=":material/science:")
hashes = cfg.hashes()
st.markdown(m.UI_CFG_HASH.format(allocation=hashes.allocation[:12] or m.UI_NONE,
                                 config_set=hashes.config_set[:12]))
st.info(m.UI_CFG_WEIGHTS_WARNING, icon=":material/history:")

tab_edit, tab_backups, tab_sources = st.tabs([m.UI_CFG_TAB_EDIT, m.UI_CFG_TAB_BACKUPS, m.UI_CFG_TAB_SOURCES])

with tab_edit:
    rel = st.selectbox(m.UI_CFG_FILE, EDIT_FILES, format_func=lambda f: f"{m.UI_CFG_FILE_LABELS[f]} ({f})",
                       key="cfg_file")
    current = cfg.read(rel)
    problems = cfg.validate(rel, current)
    if problems:
        st.error(m.UI_CFG_INVALID.format(errors="; ".join(problems)), icon=":material/error:")
    items = cfg.fields(rel, current)
    if items:
        values = structured_form(rel, items)
        if values is not None:
            errors = cfg.field_errors(items, values)
            if errors:
                st.error(m.UI_CFG_INVALID.format(errors="; ".join(errors)), icon=":material/block:")
            else:
                propose(rel, current, cfg.apply(rel, current, items, values))
    else:
        st.caption(m.UI_CFG_NO_FIELDS)
    raw_editor(rel, current)
    review(rel, current)

with tab_backups:
    backups = cfg.list_backups()
    if not backups:
        st.info(m.UI_CFG_BACKUPS_EMPTY, icon=":material/info:")
    else:
        widgets.table([{m.UI_CFG_COL_CREATED: f"{m.format_date(b.created_at)} {b.created_at[11:16]}",
                        m.UI_CFG_COL_FILES: ", ".join(b.files)} for b in backups])
        names = {b.id: m.UI_CFG_BACKUP_OPTION.format(date=f"{m.format_date(b.created_at)} {b.created_at[11:19]}",
                                                     id=b.id, files=", ".join(b.files)) for b in backups}
        chosen = st.selectbox(m.UI_CFG_BACKUP_SELECT, list(names), format_func=names.get, key="cfg_backup")
        backup = next(b for b in backups if b.id == chosen)
        for rel_file in backup.files:
            if rel_file in cfg.EDITABLE:
                with st.expander(m.UI_CFG_RESTORE_PREVIEW.format(path=rel_file)):
                    st.code(cfg.unified_diff(rel_file, cfg.read(rel_file), cfg.backup_text(chosen, rel_file))
                            or m.UI_CFG_NO_CHANGES, language="diff")
        if st.button(m.UI_CFG_RESTORE, icon=":material/restore:", help=m.UI_CFG_RESTORE_HELP):
            outcome = cfg.restore(chosen)
            widgets.changed(outcome.ok, outcome.message if outcome.ok else m.UI_ERROR_ACTION.format(message=outcome.message))

with tab_sources:
    st.caption(m.UI_CFG_SOURCES_HELP)
    sources_text = cfg.read("sources.toml")
    widgets.table([{m.UI_CFG_SOURCES_SECTION: key.split(".")[0], m.UI_CFG_SOURCES_KEY: key.split(".", 1)[-1],
                    m.UI_CFG_SOURCES_URL: value_text(value)} for key, value in cfg.entries("sources.toml")])
    if st.toggle(m.UI_CFG_SOURCES_EDIT, key="cfg_sources_edit"):
        raw_editor("sources.toml", sources_text)
        review("sources.toml", sources_text)
