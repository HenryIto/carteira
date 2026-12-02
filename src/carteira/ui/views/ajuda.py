"""Ajuda: plain-language explanation of how the app works, and the disclaimer."""

import streamlit as st

from carteira import messages as m

st.title(m.UI_PAGE_TITLES["ajuda"])
st.caption(m.UI_HELP_CAPTION)
st.warning(m.UI_HELP_DISCLAIMER, icon=":material/gavel:")
for title, body in m.UI_HELP_SECTIONS:
    st.subheader(title)
    st.markdown(body)
