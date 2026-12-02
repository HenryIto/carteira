"""Streamlit entry point: page config, shared style and sidebar navigation.

Started by `carteira ui` (bound to 127.0.0.1). Pages live in ui/views/.
"""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2]
if str(_SRC) not in sys.path:             # running from a source checkout without installing
    sys.path.insert(0, str(_SRC))

import streamlit as st  # noqa: E402

from carteira import demo, messages as m  # noqa: E402
from carteira.ui import context, style, widgets  # noqa: E402

PAGES = [  # (view file, material icon); order = sidebar order
    ("painel", ":material/dashboard:"),
    ("tutorial", ":material/school:"),
    ("carteira", ":material/account_balance_wallet:"),
    ("dados", ":material/database:"),
    ("revisao", ":material/fact_check:"),
    ("analises", ":material/analytics:"),
    ("aporte", ":material/savings:"),
    ("historico", ":material/history:"),
    ("backtest", ":material/query_stats:"),
    ("configuracoes", ":material/settings:"),
    ("ajuda", ":material/help:"),
]

demo.setup()   # branch `demo`: hosted preview with fictitious data

st.set_page_config(page_title=m.UI_APP_TITLE, page_icon=":material/account_balance_wallet:", layout="wide")
style.inject()
nav = st.navigation([st.Page(f"views/{name}.py", title=m.UI_PAGE_TITLES[name], icon=icon, url_path=name,
                             default=(name == "painel")) for name, icon in PAGES])
with st.sidebar:
    st.info(m.UI_DEMO_BANNER, icon=":material/science:")
    st.caption(m.UI_SIDEBAR_LOCAL)
    st.caption(m.UI_SIDEBAR_DB.format(path=context.db_path()))
try:
    nav.run()
except Exception as exc:  # noqa: BLE001 - st.stop / st.rerun are BaseException and pass through
    widgets.friendly_error(exc)
