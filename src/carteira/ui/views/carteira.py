"""Carteira: positions, CSV import, target allocation and candidates."""

from decimal import Decimal

import streamlit as st

from carteira import messages as m
from carteira.services import candidates, importing, needs, portfolio, targets, universe, universe_rank
from carteira.ui import context, fmt, widgets

st.title(m.UI_PAGE_TITLES["carteira"])
widgets.show_flash()
tab_pos, tab_imp, tab_tgt, tab_cand = st.tabs([m.UI_TAB_POSITIONS, m.UI_TAB_IMPORT, m.UI_TAB_TARGETS,
                                               m.UI_TAB_CANDIDATES])

with context.connection() as conn:
    # --- positions -----------------------------------------------------------------
    with tab_pos:
        data = portfolio.holdings(conn)
        if not data.positions:
            st.info(m.UI_EMPTY_PORTFOLIO, icon=":material/info:")
        else:
            c1, c2 = st.columns([3, 2])
            chosen = c1.multiselect(m.UI_FILTER_CLASS, list(portfolio.ASSET_CLASSES), default=list(portfolio.ASSET_CLASSES),
                                    format_func=fmt.class_label)
            search = c2.text_input(m.UI_FILTER_SEARCH)
            shown = portfolio.filter_positions(data.positions, chosen, search)
            st.caption(m.UI_POSITIONS_CAPTION)
            if not shown:
                st.info(m.UI_POSITIONS_NONE_MATCH)
            for c in data.classes:
                items = [p for p in shown if p.asset_class == c.asset_class]
                if not items:
                    continue
                st.markdown("#### " + m.UI_CLASS_HEADER.format(
                    label=fmt.class_label(c.asset_class), value=fmt.brl(c.value_cents), pct=fmt.pct(c.current_pct)))
                if c.asset_class == "fixed_income":
                    widgets.table([{
                        m.UI_COL_NAME: p.name, m.UI_COL_ISSUER: p.issuer or m.UI_NONE,
                        m.UI_COL_RATE: m.UI_NONE if p.rate is None else m.UI_RATE.format(
                            rate=m.format_decimal(p.rate), index=p.index_type or ""),
                        m.UI_COL_MATURITY: m.format_date(p.maturity_date),
                        m.UI_COL_INVESTED: fmt.brl(p.value_cents)} for p in items])
                else:
                    widgets.table([{
                        m.UI_COL_TICKER: p.ticker or m.UI_NONE, m.UI_COL_NAME: p.name,
                        m.UI_COL_SECTOR: p.sector or m.UI_NONE, m.UI_COL_QTY: m.format_quantity(p.quantity),
                        m.UI_COL_AVG_PRICE: m.UI_NONE if p.avg_price_cents is None else fmt.brl(p.avg_price_cents),
                        m.UI_COL_VALUE: fmt.brl(p.value_cents)} for p in items])
            st.markdown(m.UI_POSITIONS_TOTAL.format(total=fmt.brl(data.total_cents)))

    # --- import ----------------------------------------------------------------------
    with tab_imp:
        st.caption(m.UI_IMPORT_HELP)
        upload = st.file_uploader(m.UI_IMPORT_FILE, type=["csv"])
        if st.button(m.UI_IMPORT_BUTTON, type="primary", disabled=upload is None):
            result = importing.import_bytes(conn, upload.getvalue(), upload.name)
            if result.fatal:
                st.error(m.UI_IMPORT_FATAL.format(message=result.fatal))
            else:
                st.success(m.UI_IMPORT_DONE.format(count=result.imported, name=upload.name))
            if result.errors:
                st.warning(m.UI_IMPORT_ERRORS.format(count=len(result.errors)))
                widgets.table([{m.UI_COL_LINE: line, m.UI_COL_ERROR: msg} for line, msg in result.errors])

    # --- targets -----------------------------------------------------------------------
    with tab_tgt:
        st.caption(m.UI_TARGETS_HELP)
        current = targets.get_targets(conn)
        texts = {}
        cols = st.columns(2)
        for i, asset_class in enumerate(portfolio.ASSET_CLASSES):
            bp = current.get(asset_class)
            texts[asset_class] = cols[i % 2].text_input(
                fmt.class_label(asset_class), key=f"target_{asset_class}",
                value="" if bp is None else m.format_decimal(Decimal(bp) / 100).removesuffix(",00"))
        parsed, errors = targets.parse_all(texts)
        if not errors:
            total = Decimal(sum(parsed.values())) / 100
            if total == 100:
                st.markdown(m.UI_TARGETS_SUM_OK)
            elif total < 100:
                st.markdown(m.UI_TARGETS_SUM_MISSING.format(total=fmt.pct(total), diff=m.format_decimal(100 - total, 1)))
            else:
                st.markdown(m.UI_TARGETS_SUM_EXCESS.format(total=fmt.pct(total), diff=m.format_decimal(total - 100, 1)))
        for asset_class, msg in errors.items():
            st.error(m.UI_TARGETS_FIELD_ERROR.format(label=fmt.class_label(asset_class), message=msg))
        if st.button(m.UI_TARGETS_SAVE, type="primary"):
            out = targets.save_targets(conn, texts)
            if out.ok:
                widgets.flash(True, m.UI_TARGETS_SAVED)
                st.rerun()
            if out.total_error:
                st.error(out.total_error)

    # --- candidates ------------------------------------------------------------------------
    with tab_cand:
        st.subheader(m.NEEDS_TITLE)
        st.caption(m.NEEDS_INTRO)
        try:
            diag = needs.diagnose(conn)
        except ValueError as exc:                       # invalid config/candidates.toml or allocation.toml
            st.error(str(exc))
            diag = None
        if diag is not None and diag.empty:
            st.info(m.NEEDS_EMPTY, icon=":material/info:")
        for c in diag.classes if diag else ():
            with st.container(border=True):
                st.markdown("**" + m.NEEDS_CLASS_HEADER.format(class_name=fmt.class_label(c.asset_class),
                                                               level=m.NEEDS_LEVELS[c.level]) + "**")
                st.caption(m.NEEDS_CLASS_SUMMARY.format(current=fmt.pct(c.current_pct), target=fmt.pct(c.target_pct),
                                                        positions=c.position_count, eligible=len(c.eligible)))
                st.caption(m.NEEDS_ELIGIBLE_LIST.format(labels=", ".join(c.eligible)) if c.eligible
                           else m.NEEDS_ELIGIBLE_NONE)
                if not c.signals:
                    st.markdown(m.NEEDS_NOTHING)
                for sig in c.signals:
                    st.markdown(m.UI_BADGE_WARN.format(text=m.format_need(sig.code, sig.params)) + "  \n"
                                + f"**{m.NEEDS_LOOK_FOR_TITLE}:** "
                                + m.format_need_look_for(sig.code, sig.params, c.asset_class))
                    st.caption(m.NEEDS_SOURCE_LABEL.format(text=diag.source(sig.code)))
                if c.groups:
                    with st.expander(m.NEEDS_GROUPS_TITLE):
                        widgets.table([{m.UI_NEEDS_COL_GROUP: m.NEEDS_GROUP_KINDS[g.kind],
                                        m.UI_COL_NAME: m.format_need_group(g.kind, g.name),
                                        m.UI_COL_VALUE: fmt.brl(g.value_cents),
                                        m.UI_NEEDS_COL_SHARE: fmt.pct(g.pct)} for g in c.groups])
        st.subheader(m.UI_UNIVERSE_TITLE)
        st.caption(m.UI_UNIVERSE_CAPTION)
        info = universe.summary(conn)
        if info.empty:
            st.info(m.UNIVERSE_EMPTY, icon=":material/info:")
            st.page_link("views/dados.py", label=m.UI_UNIVERSE_EMPTY_LINK, icon=":material/arrow_forward:")
        else:
            st.caption(m.UNIVERSE_SUMMARY.format(
                fiis=info.fii_count, stocks=info.stock_tickers, companies=info.company_count,
                fii_ref=m.format_date(info.fii_reference), company_ref=m.format_date(info.company_reference),
                fetched=m.format_date(info.fetched_at)))
            if info.fii_ambiguous:
                st.caption(m.UNIVERSE_AMBIGUOUS.format(count=info.fii_ambiguous))
            c1, c2 = st.columns([3, 1])
            text = c1.text_input(m.UI_UNIVERSE_SEARCH, key="universe_search")
            cls = c2.selectbox(m.UI_UNIVERSE_CLASS, [None, "stock", "fii"], key="universe_class",
                               format_func=lambda c: m.UI_UNIVERSE_ALL if c is None else fmt.class_label(c))
            limit = 200
            try:
                items = universe.search(conn, text, cls, limit=limit)
            except ValueError as exc:                    # invalid config/candidates.toml
                st.error(str(exc))
                items = []
            if not items:
                st.caption(m.UI_UNIVERSE_NONE)
            else:
                widgets.table([{
                    m.UI_COL_TICKER: i.ticker, m.UI_COL_NAME: i.name, m.UI_COL_CLASS: fmt.class_label(i.asset_class),
                    m.UI_UNIVERSE_COL_GROUP: i.group or m.UI_NONE,
                    m.UI_UNIVERSE_COL_TYPE: m.UNIVERSE_FII_TYPES[i.fii_type] if i.fii_type else m.UI_NONE,
                    m.UI_UNIVERSE_COL_MIX: m.UI_UNIVERSE_MIX.format(
                        real_estate=fmt.pct(i.mix.real_estate * 100 if i.mix.real_estate is not None else None, 0),
                        receivables=fmt.pct(i.mix.receivables * 100 if i.mix.receivables is not None else None, 0),
                        fii_shares=fmt.pct(i.mix.fii_shares * 100 if i.mix.fii_shares is not None else None, 0))
                    if i.mix else m.UI_NONE,
                    m.UI_UNIVERSE_COL_REF: m.format_date(i.reference_date)} for i in items])
                if len(items) >= limit:
                    st.caption(m.UI_UNIVERSE_LIMIT.format(limit=limit))
                st.caption(m.UI_UNIVERSE_TYPE_HELP)
            st.markdown(m.UI_UNIVERSE_ADD_TIP)

            st.subheader(m.UI_RANK_TITLE)
            st.caption(m.UI_RANK_CAPTION)
            rank_class = st.radio(m.UI_RANK_CLASS, list(universe_rank.CLASSES), key="rank_class", horizontal=True,
                                  format_func=m.ANALYZE_CLASS_NAMES.get)
            is_stock = rank_class == "stock"
            b1, b2 = st.columns(2)
            run_prices = b1.button(m.UI_RANK_RUN, key="rank_run", help=m.UI_RANK_RUN_HELP, icon=":material/leaderboard:")
            run_free = b2.button(m.UI_RANK_RUN_NO_PRICES, key="rank_run_free", help=m.UI_RANK_RUN_HELP)
            ranking = None
            try:
                if run_prices or run_free:
                    with st.spinner(m.UI_RANK_TITLE):
                        ranking = universe_rank.run(conn, rank_class, fetch_prices=run_prices)
                else:
                    ranking = universe_rank.latest(conn, rank_class)
            except universe_rank.RankError as exc:
                st.error(str(exc))
            if ranking is None:
                st.caption(m.UI_RANK_NONE)
            else:
                st.caption(m.RANK_TITLE.format(class_name=m.ANALYZE_CLASS_NAMES[ranking.asset_class], run=ranking.id,
                                               date=m.format_date(ranking.run_at)))
                st.caption(m.RANK_SUMMARY.format(
                    ranked=ranking.ranked, reference=m.format_date(ranking.universe_reference),
                    analyst=universe_rank.ANALYST_FILES[ranking.asset_class],
                    coverage=fmt.coverage(ranking.min_coverage)))
                excluded = [m.RANK_EXCLUDED_ITEM.format(count=n, reason=m.RANK_EXCLUSIONS[k])
                            for k, n in ranking.excluded.items() if n]
                if excluded:
                    st.caption(m.RANK_EXCLUDED.format(items="; ".join(excluded)))
                if ranking.price_failures:
                    st.warning(m.RANK_PRICE_FAILURES.format(count=len(ranking.price_failures),
                                                            items="; ".join(ranking.price_failures)),
                               icon=":material/warning:")
                st.info(m.RANK_LIMITS[ranking.asset_class] + " " + m.ANALYZE_PLACEHOLDER, icon=":material/info:")
                show_all = st.toggle(m.UI_RANK_SHOW_ALL, key=f"rank_show_all_{ranking.asset_class}",
                                     value=not any(a.shortlisted for a in ranking.assets))
                shown = [a for a in ranking.assets if show_all or a.shortlisted]
                stock_run = ranking.asset_class == "stock"
                widgets.table([{
                    m.UI_RANK_COL_POS: pos, m.UI_RANK_COL_TICKER: a.ticker, m.UI_RANK_COL_NAME: a.name,
                    (m.UI_RANK_COL_SECTOR if stock_run else m.UI_RANK_COL_KIND):
                        (a.kind if stock_run else m.UNIVERSE_FII_TYPES.get(a.kind)) or m.UI_NONE,
                    m.UI_RANK_COL_SCORE: fmt.score(a.total), m.UI_RANK_COL_PRE: fmt.score(a.pre_score),
                    m.UI_RANK_COL_COVERAGE: fmt.coverage(a.coverage),
                    m.UI_RANK_COL_STATUS: m.UI_RANK_STATUS.format(icon=m.RANK_STATUS_ICON[a.status],
                                                                  label=m.RANK_STATUS[a.status]),
                    **({m.UI_RANK_COL_MARKET_CAP: fmt.cents(a.market_cap_cents)} if stock_run
                       else {m.UI_RANK_COL_PRICE: fmt.cents(a.price_cents)}),
                    (m.UI_RANK_COL_EQUITY if stock_run else m.UI_RANK_COL_WORTH): fmt.cents(a.net_worth_cents),
                    m.UI_RANK_COL_HOLDING: m.RANK_HOLDING[a.holding] if a.holding else m.UI_NONE,
                } for pos, a in enumerate(shown, 1)])
                with_criteria = [a for a in shown if a.criteria]
                if with_criteria:
                    pick = st.selectbox(m.UI_RANK_DETAIL, [a.ticker for a in with_criteria],
                                        key=f"rank_detail_{ranking.asset_class}")
                    chosen = next(a for a in with_criteria if a.ticker == pick)
                    widgets.table([{
                        m.UI_RANK_COL_CRITERION: fmt.criterion_name(c.name),
                        m.UI_RANK_COL_VALUE: fmt.num(c.value) + (m.UI_RANK_STALE if c.stale else ""),
                        m.UI_RANK_COL_CSCORE: fmt.score(c.score), m.UI_RANK_COL_WEIGHT: fmt.num(c.weight, 0),
                        m.UI_RANK_COL_SOURCE: c.note} for c in chosen.criteria])

        st.subheader(m.UI_NEEDS_CANDIDATES_TITLE)
        st.caption(m.UI_CANDIDATES_HELP)
        cands = candidates.list_candidates(conn)
        if cands:
            widgets.table([{m.UI_COL_ASSET: c.label, m.UI_COL_CLASS: fmt.class_label(c.asset_class),
                            m.UI_COL_SECTOR: c.sector or m.UI_NONE, m.UI_COL_HAS_POSITION: fmt.yes_no(c.has_position)}
                           for c in cands])
        else:
            st.caption(m.UI_CANDIDATES_NONE)
        left, right = st.columns(2, gap="large")
        with left, st.form("add_candidate", clear_on_submit=True):
            st.markdown("**" + m.UI_CAND_ADD_TITLE + "**")
            key = st.text_input(m.UI_CAND_KEY)
            asset_class = st.selectbox(m.UI_CAND_CLASS, [None, *portfolio.ASSET_CLASSES],
                                       format_func=lambda c: m.UI_CAND_CLASS_EXISTING if c is None else fmt.class_label(c))
            name = st.text_input(m.UI_CAND_NAME)
            sector = st.text_input(m.UI_CAND_SECTOR)
            if st.form_submit_button(m.UI_CAND_ADD, type="primary"):
                if not key.strip():
                    st.error(m.UI_CAND_KEY_REQUIRED)
                else:
                    out = candidates.add_candidate(conn, key.strip(), asset_class, name.strip() or None,
                                                   sector.strip() or None)
                    widgets.flash(out.ok, out.message if out.ok or asset_class
                                  else m.UI_CAND_UNKNOWN.format(key=key.strip()))
                    st.rerun()
        with right:
            if cands:
                st.markdown("**" + m.UI_CAND_REMOVE_TITLE + "**")
                chosen_id = st.selectbox(m.UI_CAND_REMOVE_SELECT, [c.asset_id for c in cands],
                                         format_func={c.asset_id: c.label for c in cands}.get)
                if st.button(m.UI_CAND_REMOVE):
                    out = candidates.remove_candidate(conn, str(chosen_id))
                    widgets.flash(out.ok, out.message)
                    st.rerun()
