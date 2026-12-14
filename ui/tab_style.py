"""
ui/tab_style.py — 🧠 내 문체
① 문체 프로필: 내 블로그 최근 글(RSS) + 붙여넣은 본문 → 14개 항목 프로필 + 실측 숫자, 직접 고치기·초기화
② 수정 이력 학습: AI 원고 vs 내가 고친 최종본 → 반복되는 수정만 규칙 후보 → 승인한 것만 다음 원고에 반영
"""
from datetime import datetime

import streamlit as st

from config import C
from domain.style import (FIELD_LABEL, STYLE_FIELDS, build_profile_v3, default_profile, normalize_profile, pasted_samples,
                          stats_summary, style_prompt)
from domain.writer import ask
from services.naver_api import blog_rss
from services.storage import load_data, load_profile, save_data, save_profile
from ui.components import current_profile, section_title
from ui.learning_ui import learning_section


def _save_fields(prof: dict, fields: dict):
    prof = dict(prof)
    prof["fields"] = fields
    prof["updated"] = f"{datetime.now():%Y-%m-%d %H:%M}"
    if "직접 수정" not in prof.get("source", ""):
        prof["source"] = (prof.get("source") or "기본 문체") + " + 직접 수정"
    save_profile(prof)


def render(cfg):
    section_title("1", "내 문체 프로필", "AI가 원고를 쓸 때 따르는 말투 설명서예요")
    stored = load_profile()
    prof = current_profile(cfg)
    st.caption(f"지금 쓰는 프로필: **{prof.get('source', '기본 문체')}**" + (f" · {prof['updated']}" if prof.get("updated") else ""))
    if prof.get("stats"):
        st.caption("📏 " + stats_summary(prof["stats"]))

    with st.expander("🎨 내 글로 문체 학습시키기", expanded=not prof.get("stats")):
        st.caption("내 블로그 최근 글(제목·요약)에 더해, 직접 쓴 후기 본문을 붙여넣으면 훨씬 정확해져요. "
                   "여러 편은 줄에 '---'만 써서 나눠 주세요. 글의 문장·가게 이름은 저장하지 않고 '습관'만 뽑아요.")
        c1, c2 = st.columns([1, 2])
        with c1:
            use_rss = st.checkbox("내 블로그 최근 글 쓰기", value=bool(cfg.blog_id), disabled=not cfg.blog_id, key="sty_rss")
            n = st.slider("최근 글 수", 5, 20, 15, key="sty_n", disabled=not use_rss)
        with c2:
            pasted = st.text_area("직접 쓴 후기 본문 붙여넣기 (선택)", height=150, key="sty_paste",
                                  placeholder="후기 본문 1\n---\n후기 본문 2")
        samples = pasted_samples(pasted)
        st.caption(f"붙여넣은 본문 {len(samples)}편 인식")
        if st.button("🎨 문체 분석하기", type="primary", key="sty_build", disabled=not (use_rss or samples)):
            if not cfg.ai_ready:
                st.warning("AI 키를 넣고 데모 모드를 끄면 분석할 수 있어요.")
            else:
                try:
                    with st.spinner("글을 읽고 문체를 분석하는 중..."):
                        rss = []
                        if use_rss and cfg.blog_id:
                            rss = [{"title": r["title"], "text": r.get("desc", "")} for r in blog_rss(cfg.blog_id)[:n]]
                        all_s = samples + rss
                        if len(all_s) < 3:
                            raise RuntimeError("분석할 글이 3편 이상 필요해요. 본문을 더 붙여넣거나 블로그 ID를 확인하세요.")
                        new = build_profile_v3(lambda sys_, u: ask(cfg, sys_, u, temperature=0.3, max_tokens=3000), all_s)
                    new["source"] = f"최근 글 {len(rss)}편 + 붙여넣은 본문 {len(samples)}편 분석"
                    new["learned_rules"] = normalize_profile(stored).get("learned_rules", [])   # 승인한 규칙은 유지
                    new.update({k: stored[k] for k in ("blog_name",) if k in stored})
                    new["blog_id"] = cfg.blog_id
                    save_profile(new)
                    st.success("문체 프로필을 만들었어요. 아래에서 항목별로 고칠 수 있어요.")
                    st.rerun()
                except Exception as e:
                    st.error(f"문체 분석 실패: {e}")

    st.markdown("**항목별 규칙** — 직접 고쳐도 돼요. 예문·가게 이름은 넣지 마세요.")
    fields = dict(prof.get("fields", {}))
    edited = {}
    cols = st.columns(2)
    for i, (k, label) in enumerate(STYLE_FIELDS):
        with cols[i % 2]:
            edited[k] = st.text_area(label, fields.get(k, ""), height=78, key=f"sty_f_{k}_{prof.get('updated', '')}")
    if fields.get("legacy"):
        edited["legacy"] = st.text_area("예전 말투 규칙 (v2)", fields["legacy"], height=100, key="sty_f_legacy")
    b1, b2, b3 = st.columns([1, 1, 1.4])
    with b1:
        if st.button("💾 고친 규칙 저장", key="sty_save", width="stretch", disabled=edited == fields):
            base = stored if stored.get("version") == 3 else prof
            _save_fields({**normalize_profile(base), "blog_id": cfg.blog_id}, edited)
            st.toast("문체 프로필을 저장했어요")
            st.rerun()
    with b2:
        if st.button("↺ 기본 문체로 초기화", key="sty_reset", width="stretch"):
            st.session_state["sty_confirm"] = True
    if st.session_state.get("sty_confirm"):
        st.warning("문체 프로필을 기본값으로 되돌릴까요? (승인한 수정 규칙은 남겨요)")
        y, n_ = st.columns(2)
        if y.button("네, 초기화", key="sty_reset_yes", type="primary"):
            base = default_profile()
            base["learned_rules"] = normalize_profile(stored).get("learned_rules", [])
            base.update({k: stored[k] for k in ("blog_name",) if k in stored})
            base["blog_id"] = cfg.blog_id
            save_profile(base)
            st.session_state.pop("sty_confirm", None)
            st.rerun()
        if n_.button("취소", key="sty_reset_no"):
            st.session_state.pop("sty_confirm", None)
            st.rerun()
    with st.expander("👀 AI에게 실제로 전달되는 말투 가이드"):
        st.code(style_prompt(prof), language=None, wrap_lines=True)
        st.caption(f"항목 {len([k for k in FIELD_LABEL if fields.get(k)])}개 · 과거 글 원문은 보내지 않아요.")

    st.divider()
    section_title("2", "수정 이력으로 배우기", "내가 직접 고친 습관을 다음 원고에 반영해요")
    data = load_data()
    learning_section(cfg, data, prof, stored, save_data, save_profile, C)
