"""
블로그 오토파일럿 — 네이버 맛집·라이프스타일 블로그용 키워드 발굴 + 원고 작성 도우미
------------------------------------------------------------------
app.py는 '현관'만 맡아요: 화면 설정 → 테마 → 비밀번호 잠금 → 사이드바 → 상단 메뉴 → 화면 연결.
실제 기능은 아래 폴더에 나눠져 있어요.

  config.py          상수·모델 목록·시즌 시드·음력 행사·CSS·Settings
  services/          바깥 세상과 통신 (네이버 API, AI, 보관함 저장소, 사진·이미지 처리)
  domain/            블로그 로직 (프롬프트, 점수·품질검사, 원고 파싱, AI 작업 흐름, 빈집 탐색, 데모 데이터)
  ui/                화면 (사이드바, 화면 6개, 공용 컴포넌트)

API 키가 하나도 없어도 '데모 모드'로 화면과 흐름을 먼저 확인할 수 있어요.

화면 이동: st.session_state["active_page"] + 상단 알약 메뉴(segmented_control, 구버전은 radio).
버튼에서 ui.components.go_to(화면)을 부르면 바로 그 화면으로 넘어가요.
모든 화면은 매번 그려 두고 보이는 화면만 남겨요 → 다른 화면에 다녀와도 입력한 글·올린 사진이 그대로예요.
"""
import hmac
import html

import streamlit as st

st.set_page_config(page_title="블로그 오토파일럿", page_icon="📝", layout="wide")

from config import PAGES, build_css, secret  # noqa: E402  (set_page_config가 가장 먼저 와야 해요)
from ui import tab_archive, tab_calendar, tab_discover, tab_guide, tab_info, tab_review, tab_style  # noqa: E402
from ui.sidebar import render_sidebar  # noqa: E402

st.markdown(build_css(), unsafe_allow_html=True)

PAGE_MODULES = dict(zip(PAGES, [tab_discover, tab_review, tab_info, tab_archive, tab_style, tab_calendar, tab_guide]))


# ════════════════════════════════════════════════════════════════
# 비밀번호 잠금 (Secrets에 APP_PASSWORD가 있을 때만)
# 공개 앱은 주소를 아는 누구나 열 수 있어서, 내 API 사용량을 남이 쓰지 못하게 막아요.
# ════════════════════════════════════════════════════════════════
def password_gate():
    pw = secret("APP_PASSWORD")
    if not pw or st.session_state.get("unlocked"):
        return
    st.title("🔒 블로그 오토파일럿")
    typed = st.text_input("비밀번호를 입력하세요", type="password")
    if typed:
        if hmac.compare_digest(typed, pw):
            st.session_state["unlocked"] = True
            st.rerun()
        else:
            st.error("비밀번호가 달라요.")
    st.stop()


def hero(blog_id: str):
    chip = html.escape(blog_id or "my blog")          # 사용자가 입력한 값이라 HTML로 해석되지 않게
    st.markdown(
        '<div class="np-hero"><div><h1>📝 블로그 오토파일럿</h1>'
        '<p>검색은 많고 경쟁은 적은 키워드를 찾고, 내 경험과 사진으로 네이버용 원고까지</p></div>'
        f'<span class="np-chip">{chip}</span></div>', unsafe_allow_html=True)


def apply_pending():
    """다른 화면에서 고른 값을 위젯을 그리기 전에 입력칸에 반영"""
    if st.session_state.get("_pending_kw"):          # 빈집 찾기·캘린더·보관함에서 고른 키워드
        pk = st.session_state.pop("_pending_kw")
        st.session_state["main_kw"] = pk
        st.session_state["info_kw"] = pk
    if "_pending_subs" in st.session_state:
        st.session_state["sub_kws"] = st.session_state.pop("_pending_subs")
    if st.session_state.get("_pending_toast"):
        st.toast(st.session_state.pop("_pending_toast"))
    if st.session_state.get("_store_error"):
        st.warning("🗂 " + st.session_state["_store_error"])


def navigation() -> str:
    """상단 알약 메뉴 → 지금 보여줄 화면 이름"""
    goto = st.session_state.pop("_goto", None)
    if goto in PAGES:                                  # 버튼이 요청한 화면으로 (메뉴를 그리기 전에 바꿔야 해요)
        st.session_state["nav"] = goto
    if st.session_state.get("nav") not in PAGES:
        st.session_state["nav"] = st.session_state.get("active_page") if st.session_state.get("active_page") in PAGES \
            else PAGES[0]
    with st.container(key="navbar"):
        if hasattr(st, "segmented_control"):
            try:
                sel = st.segmented_control("화면", PAGES, key="nav", required=True, label_visibility="collapsed")
            except TypeError:                          # required가 없는 버전
                sel = st.segmented_control("화면", PAGES, key="nav", label_visibility="collapsed")
        else:
            sel = st.radio("화면", PAGES, key="nav", horizontal=True, label_visibility="collapsed")
    page = sel if sel in PAGES else st.session_state.get("active_page", PAGES[0])
    st.session_state["active_page"] = page
    return page


def main():
    password_gate()
    cfg = render_sidebar()
    hero(cfg.blog_id)
    apply_pending()
    active = navigation()
    hidden = [f".st-key-page_{i}" for i, name in enumerate(PAGES) if name != active]
    st.markdown(f"<style>{', '.join(hidden)} {{ display: none !important; }}</style>", unsafe_allow_html=True)
    for i, name in enumerate(PAGES):
        with st.container(key=f"page_{i}"):
            PAGE_MODULES[name].render(cfg)


main()
