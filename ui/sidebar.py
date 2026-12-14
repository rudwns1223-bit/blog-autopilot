"""
ui/sidebar.py — ⚙️ 사이드바: API 키·AI 모델·이미지 모델·데모 모드 → Settings 한 묶음으로 돌려줘요
키는 Streamlit Secrets에서 자동으로 채워지고, 화면에서 잠깐 바꿔 쓸 수도 있어요 (저장되지 않음).
"""
import streamlit as st

from dataclasses import replace

from config import (C, CLAUDE_MODELS, GEMINI_FALLBACK, GEMINI_MODELS, GROQ_MODELS, IMAGE_MODELS,
                    Settings, PAGE_STYLE, default_blog_id, default_blog_name, secret, set_cfg)
from domain.style import normalize_profile
from services.media import font_status
from services.naver_api import probe_kind
from services.storage import load_profile, save_profile, store_mode
from ui.components import go_to


def _profile_box(base: Settings) -> tuple:
    """📝 내 블로그 ID·표시 이름 → (블로그 ID, 표시 이름). 문체 프로필은 🧠 내 문체 화면에서 만들어요"""
    prof = load_profile()
    with st.expander("📝 내 블로그", expanded=False):
        blog_id = st.text_input("네이버 블로그 ID", prof.get("blog_id") or default_blog_id(),
                                key="blog_id_input", help="blog.naver.com/ 뒤의 아이디. 내 최근 글·순위·내부 링크·유사 문장 검사에 써요.")
        blog_id = blog_id.strip().strip("/").split("/")[-1]
        default_name = prof.get("blog_name") or secret("BLOG_NAME") or blog_id or default_blog_name()
        blog_name = st.text_input("카드·워터마크에 쓸 블로그 이름", default_name, key="blog_name_input",
                                  help="정리 카드 서명, 썸네일·사진 워터마크, 모바일 미리보기에 이 이름이 들어가요.").strip()
        if blog_name and blog_name != default_name:          # 바꿨을 때만 저장
            save_profile({**prof, "blog_name": blog_name})
            prof = {**prof, "blog_name": blog_name}
        prof_src = normalize_profile(prof).get("source") or "기본 문체"
        st.caption(f"✍️ 문체 프로필: {prof_src}")
        if st.button("🧠 내 문체 화면으로", width="stretch", key="goto_style"):
            go_to(PAGE_STYLE)
    if not blog_id:
        st.caption("👆 블로그 ID를 넣으면 내 최근 글·순위·내부 링크·유사 문장 검사를 쓸 수 있어요.")
    return blog_id, blog_name or blog_id or default_blog_name()



def render_sidebar() -> Settings:
    with st.sidebar:
        st.header("⚙️ 설정")
        with st.expander("🔑 네이버 검색광고 API (검색량)", expanded=False):
            sa_cid = st.text_input("CUSTOMER_ID", secret("SEARCHAD_CUSTOMER_ID"))
            sa_acc = st.text_input("액세스라이선스", secret("SEARCHAD_ACCESS_LICENSE"), type="password")
            sa_sec = st.text_input("비밀키", secret("SEARCHAD_SECRET_KEY"), type="password")
        with st.expander("🔑 네이버 검색·데이터랩 (문서수·트렌드)", expanded=False):
            kind_label = st.radio(
                "키를 어디서 받았나요?", ["NAVER API HUB (네이버 클라우드)", "네이버 개발자센터 (예전 키)"],
                index=0 if secret("NAVER_API_TYPE", "hub") == "hub" else 1,
                help="2026년 7월 말 이후 새로 받은 키는 NAVER API HUB예요.")
            nv_kind = "hub" if kind_label.startswith("NAVER API HUB") else "legacy"
            nv_id = st.text_input("Client ID", secret("NAVER_CLIENT_ID"))
            nv_sec = st.text_input("Client Secret", secret("NAVER_CLIENT_SECRET"), type="password")
            naver_problem = ""
            if nv_id and nv_sec:
                works, tried = probe_kind(nv_id.strip(), nv_sec.strip(), nv_kind)
                label = {"hub": "NAVER API HUB", "legacy": "네이버 개발자센터"}
                if works and works != nv_kind:
                    st.info(f"🔄 이 키는 {label[works]}용이라 자동으로 바꿔서 쓰고 있어요. "
                            f"Secrets의 NAVER_API_TYPE을 \"{works}\"로 바꾸면 이 안내가 사라져요.")
                    nv_kind = works
                elif not works and any(v in (401, 403) for v in tried.values()):
                    naver_problem = (f"네이버 검색 키 인증 실패 (API HUB: {tried.get('hub')}, 개발자센터: {tried.get('legacy')}). "
                                     "Client ID·Secret을 다시 복사해 넣고, API HUB면 Application에 '블로그 검색'이 "
                                     "추가돼 있는지 확인하세요.")
                    st.error(naver_problem)
                    if st.button("🔁 키를 고쳤어요, 다시 확인", key="reprobe", width="stretch"):
                        probe_kind.clear()
                        st.rerun()
        with st.expander("🤖 AI 글쓰기 (무료)", expanded=False):
            provider = st.radio("AI 서비스", ["Gemini", "Groq", "Claude"], horizontal=True,
                                help="Gemini·Groq는 무료 한도 안에서 무료예요. Claude는 유료예요.")
            gemini_fallback = False
            if provider == "Gemini":
                ai_key = st.text_input("Gemini API Key", secret("GEMINI_API_KEY"), type="password")
                model = st.selectbox("모델", GEMINI_MODELS + ["직접 입력"])
                gemini_fallback = st.checkbox(f"한도 초과·서버 붐빔 시 {GEMINI_FALLBACK}로 자동 전환", value=True)
            elif provider == "Groq":
                ai_key = st.text_input("Groq API Key", secret("GROQ_API_KEY"), type="password")
                model = st.selectbox("모델", GROQ_MODELS + ["직접 입력"])
            else:
                ai_key = st.text_input("Anthropic API Key (유료)", secret("ANTHROPIC_API_KEY"), type="password")
                model = st.selectbox("모델", CLAUDE_MODELS + ["직접 입력"])
            if model == "직접 입력":
                model = st.text_input("모델 ID")
            st.caption("무료 한도·서버 붐빔이면 잠깐 쉬고 최대 2번 자동으로 다시 시도해요.")

        with st.expander("🎨 이미지 생성 (썸네일·무드 사진)", expanded=False):
            img_key = st.text_input("Gemini API Key (이미지용)", secret("GEMINI_API_KEY"), type="password",
                                    key="img_key", help="AI 글쓰기와 같은 키를 써요. 비워두면 그라데이션 배경으로 만들어요.")
            img_model = st.selectbox("이미지 모델", IMAGE_MODELS + ["직접 입력"], key="img_model_sel")
            if img_model == "직접 입력":
                img_model = st.text_input("이미지 모델 ID", key="img_model_custom")
            st.caption("무료 키는 이미지 모델이 막혀 있는 경우가 많아요. 실패하면 자동으로 그라데이션 배경을 써요.")

        has_searchad = all([sa_cid, sa_acc, sa_sec])
        has_naver = all([nv_id, nv_sec]) and not naver_problem
        has_ai = bool(ai_key)

        mode = store_mode()
        font_ok, _ = font_status()
        mode_label = {"github": "GitHub 영구 저장", "local": "이 서버에 저장", "session": "임시"}[mode]

        st.divider()
        st.caption("연결 상태")
        _dot = lambda ok: f'<span class="np-dot" style="background:{C["olive"] if ok else C["line"]}"></span>'
        st.markdown(
            '<div class="np-status">'
            f'<div>{_dot(has_searchad)}검색량 (검색광고)</div>'
            f'<div>{_dot(has_naver)}문서수·트렌드 (네이버 검색)</div>'
            f'<div>{_dot(has_ai)}AI 원고 ({provider})</div>'
            f'<div>{_dot(mode != "session")}보관함 ({mode_label})</div>'
            f'<div>{_dot(font_ok)}카드용 한글 폰트</div></div>', unsafe_allow_html=True)
        if naver_problem:
            st.warning("🔑 네이버 검색 키가 통하지 않아요. '🔑 네이버 검색·데이터랩'을 열어 확인해 주세요.")
        demo = st.toggle("데모 모드 (가짜 데이터)", value=not (has_searchad or has_ai))
        if demo:
            st.info("데모 모드: 화면 흐름만 확인용이에요. 숫자는 실제 값이 아닙니다.")

        base = Settings(sa_cid=sa_cid, sa_acc=sa_acc, sa_sec=sa_sec, nv_kind=nv_kind, nv_id=nv_id, nv_sec=nv_sec,
                        provider=provider, model=model or "", ai_key=ai_key, gemini_fallback=gemini_fallback,
                        img_key=img_key, img_model=img_model or "", demo=demo)
        blog_id, blog_name = _profile_box(base)
    cfg = replace(base, blog_id=blog_id, blog_name=blog_name)
    set_cfg(cfg)
    return cfg
