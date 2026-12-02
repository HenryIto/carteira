"""Tutorial: step-by-step guide to the app (main path, first setup, routine, page map, common problems)."""

import streamlit as st

from carteira import messages as m

PAGE_ICON = ":material/arrow_forward:"


def link(page: str) -> None:
    st.page_link(f"views/{page}.py", label=m.UI_TUTORIAL_GO.format(page=m.UI_PAGE_TITLES[page]), icon=PAGE_ICON)


def numbered(steps: list[tuple[str, str]]) -> None:
    for n, (page, text) in enumerate(steps, start=1):
        with st.container(border=True):
            left, right = st.columns([5, 2], vertical_alignment="center")
            left.markdown(f"**{n}.** {text}")
            with right:
                link(page)


st.title(m.UI_PAGE_TITLES["tutorial"])
st.caption(m.UI_TUTORIAL_CAPTION)
st.info(m.UI_TUTORIAL_INTRO, icon=":material/route:")

st.subheader(m.UI_TUTORIAL_FLOW_TITLE)
for n, (col, (page, text)) in enumerate(zip(st.columns(len(m.UI_TUTORIAL_FLOW)), m.UI_TUTORIAL_FLOW), start=1):
    with col.container(border=True):
        st.markdown(m.UI_TUTORIAL_FLOW_STEP.format(n=n, page=m.UI_PAGE_TITLES[page]))
        st.caption(text)
        link(page)

st.subheader(m.UI_TUTORIAL_FIRST_TITLE)
numbered(m.UI_TUTORIAL_FIRST_STEPS)

st.subheader(m.UI_TUTORIAL_ROUTINE_TITLE)
numbered(m.UI_TUTORIAL_ROUTINE_STEPS)
st.caption(m.UI_TUTORIAL_ROUTINE_NOTE)

st.subheader(m.UI_TUTORIAL_PAGES_TITLE)
for page, (what, when) in m.UI_TUTORIAL_PAGES.items():
    with st.expander(m.UI_PAGE_TITLES[page]):
        st.markdown(m.UI_TUTORIAL_WHAT.format(text=what))
        st.markdown(m.UI_TUTORIAL_WHEN.format(text=when))
        link(page)

st.subheader(m.UI_TUTORIAL_STUCK_TITLE)
for n, (symptom, fix, page) in enumerate(m.UI_TUTORIAL_STUCK, start=1):
    with st.container(border=True):
        st.markdown(m.UI_TUTORIAL_STUCK_ITEM.format(symptom=symptom, fix=fix))
        link(page)

st.caption(m.UI_TUTORIAL_MORE)
link("ajuda")
