"""
블로그 오토파일럿 — 네이버 맛집·라이프스타일 블로그용 키워드 발굴 + 원고 작성 도우미
------------------------------------------------------------------
app.py는 '현관'만 맡아요: 화면 설정 → 테마 → 비밀번호 잠금 → 사이드바 → 탭 연결.
실제 기능은 아래 폴더에 나눠져 있어요.

  config.py          상수·모델 목록·시즌 시드·CSS·Settings
  services/          바깥 세상과 통신 (네이버 API, AI, 보관함 저장소, 사진·이미지 처리)
  domain/            블로그 로직 (프롬프트, 점수·품질검사, 원고 파싱, AI 작업 흐름, 데모 데이터)
  ui/                화면 (사이드바, 탭 6개, 공용 컴포넌트)

API 키가 하나도 없어도 '데모 모드'로 화면과 흐름을 먼저 확인할 수 있어요.
"""
import hmac

import streamlit as st

st.set_page_config(page_title="블로그 오토파일럿", page_icon="📝", layout="wide")

from config import build_css, secret  # noqa: E402  (set_page_config가 가장 먼저 와야 해요)
from ui import tab_archive, tab_calendar, tab_discover, tab_guide, tab_info, tab_review  # noqa: E402
from ui.sidebar import render_sidebar  # noqa: E402

st.markdown(build_css(), unsafe_allow_html=True)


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
    st.markdown(
        '<div class="np-hero"><div><h1>📝 블로그 오토파일럿</h1>'
        '<p>검색은 많고 경쟁은 적은 키워드를 찾고, 내 경험과 사진으로 네이버용 원고까지</p></div>'
        f'<span class="np-chip">{blog_id or "my blog"}</span></div>', unsafe_allow_html=True)


def apply_pending():
    """다른 탭에서 고른 값을 위젯을 그리기 전에 입력칸에 반영"""
    if st.session_state.get("_pending_kw"):          # 캘린더에서 고른 키워드
        pk = st.session_state.pop("_pending_kw")
        st.session_state["main_kw"] = pk
        st.session_state["info_kw"] = pk
    if st.session_state.get("_store_error"):
        st.warning("🗂 " + st.session_state["_store_error"])


def main():
    password_gate()
    cfg = render_sidebar()
    hero(cfg.blog_id)
    apply_pending()
    tabs = st.tabs(["🔥 1. 주제 발굴", "✍️ 2. 방문 후기", "📚 3. 정보성 글", "🗂 보관함", "📅 시즌 캘린더", "📌 운영 가이드"])
    pages = [tab_discover, tab_review, tab_info, tab_archive, tab_calendar, tab_guide]
    for tab, page in zip(tabs, pages):
        with tab:
            page.render(cfg)


main()
