"""
ui/quality_ui.py — 📊 콘텐츠 품질(100점) · 발행 전 경고 · 한눈에 보기 · 수정 전후 비교 · 되돌리기 · 자동 개선(최대 2번)
발행 준비도(형식 점수)와는 따로 보여줘요.
"""
import hashlib
import html

import streamlit as st

from config import get_cfg
from domain.learning import sentence_diff
from domain.quality import content_quality, key_info, publish_warnings
from domain.writer import ask, polish_post

MAX_AUTO = 2


def diff_html(before: str, after: str, limit: int = 14) -> str:
    rows = []
    ops = sentence_diff(before, after)
    for op in ops[:limit]:
        b = "<br>".join(html.escape(x) for x in op["before"])
        a = "<br>".join(html.escape(x) for x in op["after"])
        rows.append('<div style="margin:6px 0;font-size:13px;line-height:1.6;">'
                    + (f'<div style="background:#FBE9E7;padding:4px 8px;border-radius:6px;">− {b}</div>' if b else "")
                    + (f'<div style="background:#EAF4E4;padding:4px 8px;border-radius:6px;margin-top:2px;">+ {a}</div>' if a else "")
                    + "</div>")
    if len(ops) > limit:
        rows.append(f'<div style="font-size:12px;color:#888;">…외 {len(ops) - limit}곳</div>')
    return "".join(rows) or '<div style="font-size:13px;color:#888;">바뀐 문장이 없어요.</div>'


def _ai_fn(cfg):
    return lambda system, user: ask(cfg, system, user, temperature=0.0, max_tokens=2500)


def _evaluate(slot, kw, ctx, use_ai, body_h):
    """버튼 콜백 — 화면을 그리기 전에 점수를 계산해 두면 같은 실행에서 바로 결과가 보여요"""
    cfg = get_cfg()
    post = st.session_state.get(slot)
    if not post:
        return
    try:
        res = content_quality(post, kw, ctx, _ai_fn(cfg) if use_ai and cfg.ai_ready else None)
    except Exception as e:
        st.session_state[f"q_err_{slot}"] = f"품질 평가 실패: {e}"
        return
    res["hash"] = body_h
    st.session_state[slot] = {**post, "_quality": res}


def quality_panel(slot: str, kw: str, ctx: dict, commit):
    """slot의 원고에 대한 품질 패널. commit(slot, post, kw, reason)은 components.commit_post"""
    post = st.session_state.get(slot)
    if not post:
        return
    cfg = get_cfg()
    body_h = hashlib.md5(post.get("본문", "").encode()).hexdigest()[:10]

    ki = key_info(post.get("본문", ""), ctx.get("info"))
    st.markdown("**📱 한눈에 보기** — 독자가 가장 먼저 찾는 정보예요. 비어 있으면 본문에 넣을지 확인하세요.")
    cols = st.columns(4)
    for c, (k, v) in zip(cols, ki.items()):
        c.markdown(f"<div style='font-size:12px;color:#8A7F72;'>{k}</div><div style='font-size:13px;'>"
                   f"{html.escape(v[:40]) if v else '— 없음'}</div>", unsafe_allow_html=True)

    warns = publish_warnings(post, ctx)
    if warns:
        st.warning("**🚦 발행 전 확인** (점수와 별개)\n\n" + "\n".join(f"- {w}" for w in warns[:8]))

    cached = post.get("_quality") if (post.get("_quality") or {}).get("hash") == body_h else None
    with st.expander(f"📊 콘텐츠 품질 {cached['total']}점 / 100" + (" · AI 평가 포함" if cached["ai_used"] else " · 규칙 기반")
                     if cached else "📊 콘텐츠 품질 평가 (100점)", expanded=bool(cached)):
        c1, c2 = st.columns([1.2, 1])
        with c1:
            use_ai = st.checkbox("AI 의미 평가도 함께 (AI 1번)", value=cfg.ai_ready, disabled=not cfg.ai_ready,
                                 key=f"q_ai_{slot}")
        with c2:
            st.button("📊 평가하기" if not cached else "📊 다시 평가", key=f"q_run_{slot}", width="stretch",
                      on_click=_evaluate, args=(slot, kw, ctx, use_ai, body_h))
        if st.session_state.get(f"q_err_{slot}"):
            st.error(st.session_state.pop(f"q_err_{slot}"))
        if not cached:
            st.caption("문체 일치 20 · 실제 경험 20 · 자연스러움 15 · 사진-이야기 15 · 유용한 정보 10 · 도입 10 · 광고 적음 5 · 차별화 5. "
                       "발행 준비도(형식 점수)와 따로 계산해요.")
        else:
            _results(slot, kw, ctx, cfg, post, cached, commit)
    _undo(slot, post, kw)


def _results(slot, kw, ctx, cfg, post, cached, commit):
    rows = [{"항목": i["label"], "점수": f"{i['points']} / {i['weight']}", "규칙": i["rule"],
             "AI": "-" if i["ai"] is None else i["ai"], "근거": i["note"]} for i in cached["items"]]
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption("AI 점수는 규칙 점수보다 0.2 넘게 높게 반영되지 않아요 (점수 부풀리기 방지). " + cached["disclaimer"])
    if cached["deductions"]:
        st.markdown(f"**감점 문장 {len(cached['deductions'])}곳**")
        for d in cached["deductions"][:12]:
            st.markdown(f"- `{d['category']}` {('“' + html.escape(d['sentence'][:80]) + '”') if d['sentence'] else ''}  \n"
                        f"  <span style='font-size:12px;color:#8A7F72;'>{html.escape(d['reason'])}"
                        f"{(' → ' + html.escape(d['fix'])) if d['fix'] else ''} · {d['by']}</span>",
                        unsafe_allow_html=True)
    runs = post.get("_quality_runs", 0)
    if st.button(f"🔧 감점 문장 자동 개선 ({runs}/{MAX_AUTO})", key=f"q_fix_{slot}", width="stretch",
                 disabled=runs >= MAX_AUTO or not cfg.ai_ready or not cached["deductions"],
                 help="감점된 문장만 짚어서 사람처럼 다듬어요. 사실·가격·사진은 지켜요. 한 글에 최대 2번."):
        extra = [f"{d['category']}: “{d['sentence'][:80]}” — {d['reason']} {d['fix']}" for d in cached["deductions"][:12]]
        with st.spinner("감점 문장을 고치는 중..."):
            try:
                new = polish_post(cfg, post, ctx.get("evidence", ""), kw, None, mode="review",
                                  style=ctx.get("style", ""), must=ctx.get("must"), extra_issues=extra,
                                  recent_intros=ctx.get("recent_intros"), recent_closings=ctx.get("recent_closings"))
                new["_quality_runs"] = runs + 1
                new.pop("_quality", None)
                commit(slot, new, kw, "품질 자동 개선")
                st.rerun()
            except Exception as e:
                st.error(f"자동 개선 실패: {e} — 원고는 그대로예요.")


def _undo(slot, post, kw):
    vers = post.get("_versions") or []
    if vers:
        if st.button(f"↩️ 직전 버전으로 되돌리기 ({vers[-1]['reason']} 전 · {vers[-1]['time']})", key=f"q_undo_{slot}"):
            prev = vers[-1]
            restored = {**post, "본문": prev["본문"], "제목목록": prev.get("제목목록") or post.get("제목목록"),
                        "해시태그": prev.get("해시태그") or post.get("해시태그"), "_versions": vers[:-1]}
            restored.pop("_quality", None)
            st.session_state[slot] = restored
            if not get_cfg().demo:
                try:                                       # 되돌린 원고도 바로 임시저장 (새로고침해도 남게)
                    from services.storage import autosave_draft
                    from ui.components import SLOT_KIND
                    autosave_draft(slot, restored, kw, SLOT_KIND.get(slot, slot), "되돌리기")
                except Exception:
                    pass
            st.toast("직전 버전으로 되돌렸어요")
            st.rerun()


def diff_panel(slot: str):
    post = st.session_state.get(slot)
    if not post:
        return
    vers = post.get("_versions") or []
    base = post.get("_ai_original", "")
    choices = {}
    if vers:
        choices[f"직전 버전 ({vers[-1]['reason']} 전)"] = vers[-1]["본문"]
    if post.get("_draft_before_edit") and post["_draft_before_edit"] != post.get("본문"):
        choices["편집 단계 전 초안"] = post["_draft_before_edit"]
    if base and base != post.get("본문"):
        choices["처음 AI 원고"] = base
    if not choices:
        return
    with st.expander("🔀 수정 전후 비교"):
        pick = st.radio("무엇과 비교할까요?", list(choices), horizontal=True, key=f"diff_pick_{slot}")
        st.markdown(diff_html(choices[pick], post.get("본문", "")), unsafe_allow_html=True)
