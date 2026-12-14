"""
ui/learning_ui.py — 🧠 내 문체 화면의 '수정 이력으로 배우기'
- 앱에서 고친 원고(임시저장·보관함의 최초 AI 원고 vs 지금 본문)를 자동으로 찾아 기록
- 네이버 에디터에서 고친 최종본은 붙여넣어서 기록
- 반복되는 수정만 규칙 후보 → 승인/거절/삭제/초기화
"""
import hashlib
import html

import streamlit as st

from domain.learning import add_history, change_ratio, merge_rules, mine_rules, new_edit_record
from domain.style import normalize_profile


def _candidates(data: dict) -> list:
    """앱 안에서 고친 원고 중 아직 기록 안 된 것: (라벨, kw, ai, final, title_ai, title_final, post_id)"""
    done = {h.get("post_id") for h in data.get("edit_history", [])}
    out = []
    for p in data.get("posts", []):
        if p.get("ai_original") and p.get("body") and p["ai_original"] != p["body"] and p.get("id") not in done:
            out.append((f"🗂 {p.get('title', p.get('keyword', ''))[:30]}", p.get("keyword", ""), p["ai_original"], p["body"],
                        p.get("ai_title", ""), p.get("title", ""), p.get("id")))
    seen = set()
    for d in data.get("drafts", []):                       # 최신 임시저장이 앞 → 같은 원고는 가장 최근 것만
        post = d.get("post", {})
        ai = post.get("_ai_original", "")
        pid = "draft:" + hashlib.md5(ai[:800].encode()).hexdigest()[:10]
        if ai and post.get("본문") and ai != post["본문"] and pid not in done and pid not in seen:
            seen.add(pid)
            out.append((f"📝 {d.get('keyword', '')} · {d.get('saved', '')}", d.get("keyword", ""), ai, post["본문"],
                        "", (post.get("제목목록") or [""])[0], pid))
    return out


def _diff_html(rec: dict, limit: int = 12) -> str:
    rows = []
    for op in rec.get("changes", [])[:limit]:
        b = "<br>".join(html.escape(x) for x in op["before"])
        a = "<br>".join(html.escape(x) for x in op["after"])
        rows.append('<div style="margin:6px 0;font-size:13px;line-height:1.6;">'
                    + (f'<div style="background:#FBE9E7;padding:4px 8px;border-radius:6px;">− {b}</div>' if b else "")
                    + (f'<div style="background:#EAF4E4;padding:4px 8px;border-radius:6px;margin-top:2px;">+ {a}</div>' if a else "")
                    + "</div>")
    more = len(rec.get("changes", [])) - limit
    return "".join(rows) + (f'<div style="font-size:12px;color:#888;">…외 {more}곳</div>' if more > 0 else "")


def learning_section(cfg, data: dict, prof: dict, stored: dict, save_data, save_profile, C):
    history = data.get("edit_history", [])
    st.caption("AI가 처음 쓴 원고와 내가 고친 최종본을 비교해요. 한 번만 고친 건 규칙으로 만들지 않고, "
               f"서로 다른 글 2편 이상에서 반복된 수정만 후보로 올려요. 승인한 규칙만 다음 원고에 반영돼요. (기록 {len(history)}건)")

    cands = _candidates(data)
    with st.expander(f"➕ 수정 기록 추가 (앱에서 고친 원고 {len(cands)}건 발견)", expanded=bool(cands) and not history):
        if cands:
            pick = st.multiselect("앱에서 고친 원고", list(range(len(cands))), default=list(range(len(cands))),
                                  format_func=lambda i: cands[i][0], key="learn_pick")
            if st.button("📥 선택한 원고 기록하기", key="learn_add_auto", disabled=not pick):
                for i in pick:
                    _, kw, ai, fin, ta, tf, pid = cands[i]
                    history = add_history(history, new_edit_record(kw, ai, fin, ta, tf, "앱에서 수정", pid))
                data["edit_history"] = history
                st.toast("수정 기록을 저장했어요" if save_data(data) else "저장 실패 — 위 안내를 확인하세요")
                st.rerun()
        st.markdown("**네이버 에디터에서 고쳐서 발행한 글**")
        srcs = [(f"🗂 {p.get('title', '')[:30]}", p) for p in data.get("posts", []) if p.get("ai_original") or p.get("body")]
        src_i = st.selectbox("AI가 처음 쓴 원고", list(range(len(srcs))), format_func=lambda i: srcs[i][0],
                             key="learn_src", index=None, placeholder="보관함 글 고르기 (없으면 아래에 직접 붙여넣기)")
        ai_paste = ""
        if src_i is None:
            ai_paste = st.text_area("AI 원고 붙여넣기", height=110, key="learn_ai_paste")
        final_paste = st.text_area("내가 고친 최종본 붙여넣기", height=140, key="learn_final_paste",
                                   help="발행한 글 본문을 그대로 복사해 넣으세요. 다른 사람 글은 넣지 마세요.")
        if st.button("📥 비교하고 기록하기", key="learn_add_paste", disabled=not final_paste.strip()):
            if src_i is not None:
                p = srcs[src_i][1]
                rec = new_edit_record(p.get("keyword", ""), p.get("ai_original") or p.get("body", ""), final_paste.strip(),
                                      p.get("ai_title", ""), "", "붙여넣기", p.get("id", ""))
            else:
                rec = new_edit_record("", ai_paste.strip(), final_paste.strip(), source="붙여넣기")
            if not rec["ai"]:
                st.warning("AI 원고를 고르거나 붙여넣어 주세요.")
            elif change_ratio(rec) < 0.03:
                st.info("거의 고친 곳이 없어요. 기록하지 않았어요.")
            else:
                data["edit_history"] = add_history(history, rec)
                st.toast("수정 기록을 저장했어요" if save_data(data) else "저장 실패 — 위 안내를 확인하세요")
                st.rerun()

    if history:
        with st.expander(f"📜 수정 기록 {len(history)}건"):
            for h in history[:MAX_SHOW]:
                c1, c2 = st.columns([5, 1])
                c1.markdown(f"**{h.get('kw') or '(키워드 없음)'}** · {h.get('date', '')} · {h.get('source', '')} · "
                            f"바뀐 곳 {len(h.get('changes', []))}곳 · 변경률 {round(change_ratio(h) * 100)}%")
                if c2.button("삭제", key=f"learn_del_{h['id']}"):
                    data["edit_history"] = [x for x in history if x["id"] != h["id"]]
                    save_data(data)
                    st.rerun()
                if st.toggle("고친 곳 보기", key=f"learn_show_{h['id']}"):
                    st.markdown(_diff_html(h), unsafe_allow_html=True)

    base = normalize_profile(stored if stored else prof)
    rules = base.get("learned_rules", [])
    b1, b2 = st.columns(2)
    if b1.button("🔍 반복되는 수정 찾기", key="learn_mine", width="stretch", disabled=len(history) < 2,
                 help="수정 기록이 2건 이상 있어야 해요."):
        cands_r = mine_rules(history)
        base["learned_rules"] = merge_rules(rules, cands_r)
        base["blog_id"] = stored.get("blog_id") or cfg.blog_id
        save_profile(base)
        st.toast(f"규칙 후보 {len(cands_r)}개를 찾았어요" if cands_r else "아직 여러 글에서 반복된 수정이 없어요")
        st.rerun()
    if b2.button("↺ 학습 규칙 모두 초기화", key="learn_reset", width="stretch", disabled=not rules):
        base["learned_rules"] = []
        save_profile(base)
        st.rerun()

    if not rules:
        st.caption("아직 규칙이 없어요.")
        return
    status_label = {"pending": "🟡 검토 대기", "approved": "🟢 반영 중", "rejected": "⚪ 거절함"}
    for i, r in enumerate(rules):
        c1, c2, c3 = st.columns([6, 1, 1])
        c1.markdown(f"{status_label.get(r.get('status'), '')} {r['rule']} <span style='color:{C['muted']};font-size:12px;'>"
                    f"(글 {r.get('evidence', 1)}편에서 반복)</span>", unsafe_allow_html=True)
        if r.get("status") != "approved" and c2.button("승인", key=f"rule_ok_{i}"):
            rules[i]["status"] = "approved"
            base["learned_rules"] = rules
            save_profile(base)
            st.rerun()
        if r.get("status") == "approved" and c2.button("보류", key=f"rule_hold_{i}"):
            rules[i]["status"] = "pending"
            base["learned_rules"] = rules
            save_profile(base)
            st.rerun()
        if r.get("status") != "rejected" and c3.button("거절", key=f"rule_no_{i}",
                                                     help="거절한 규칙은 다시 후보로 올라오지 않아요."):
            rules[i]["status"] = "rejected"
            base["learned_rules"] = rules
            save_profile(base)
            st.rerun()
        if r.get("status") == "rejected" and c3.button("삭제", key=f"rule_del_{i}"):
            base["learned_rules"] = [x for j, x in enumerate(rules) if j != i]
            save_profile(base)
            st.rerun()


MAX_SHOW = 15
