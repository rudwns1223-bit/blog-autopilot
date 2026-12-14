"""
ui/components.py — 여러 탭이 같이 쓰는 화면 조각
- 지표 카드·배지·구역 제목, 발행 준비도 카드
- 원고 결과 화면(show_post: 점수 + 팩트 자동확인 + 경고), 점수 올리기, 검수 버튼
- 발행 도구(서식 복사·사진 ZIP·보관함 저장), 원고 확정+자동 임시저장(commit_post)
"""
import hashlib
from datetime import datetime
import html
import json

import streamlit as st

from config import C, Settings, get_cfg
from domain.analyzer import (MOBILE_TITLE_CUT, group_fact_blocks, insert_related_block, mobile_readability,
                             quality_check, readiness, related_posts, title_ctr, unverified_number_lines)
from domain.parser import body_to_html, photo_order, strip_cites, strip_photo_marks
from domain.factcheck import ICON as FC_ICON, STATUSES as FC_STATUSES, normalize_status, summarize as fc_summarize
from domain.prompts import fix_instructions
from domain.quality import recent_openings
from domain.style import approved_rules, default_profile, normalize_profile, style_prompt
from domain.writer import auto_verify, polish_post, write_post
from services.media import HEIF_OK, NAVER_WIDTH, font_status, is_heic, photos_zip, safe_name, thumb_data_uri
from services.naver_api import my_recent_posts
from services.storage import autosave_draft, load_data, load_profile, new_post_record, save_data

try:
    import streamlit_shadcn_ui as sui   # shadcn/ui 컴포넌트 (없으면 같은 모양의 HTML 카드로 대신)
    HAS_SHADCN = True
except Exception:
    sui = None
    HAS_SHADCN = False

SLOT_KIND = {"post": "방문 후기", "info_post": "정보성 글"}
SLOT_KW = {"post": "post_kw", "info_post": "info_post_kw"}


def go_to(page: str, kw: str = None, toast: str = None, subs: list = None):
    """다른 화면으로 바로 이동 (+ 키워드 넣기). 다음 실행 맨 앞에서 app.navigation()이 반영해요."""
    if kw:
        st.session_state["_pending_kw"] = kw
    if subs is not None:
        st.session_state["_pending_subs"] = subs
    st.session_state["_goto"] = page
    if toast:
        st.session_state["_pending_toast"] = toast
    st.rerun()


def section_title(num: str, title: str, sub: str = ""):
    """구역 제목: [번호] 제목 · 설명"""
    st.markdown(f'<div class="np-sec"><span class="n">{html.escape(num)}</span><span class="t">{html.escape(title)}</span>'
                f'<span class="s">{html.escape(sub)}</span></div>', unsafe_allow_html=True)


def current_profile(cfg: Settings) -> dict:
    """지금 쓰는 문체 프로필 (v3 구조). 다른 블로그 ID로 만든 프로필이면 기본 문체 + 내가 승인한 수정 규칙"""
    prof = load_profile()
    if prof.get("blog_id") and cfg.blog_id and prof.get("blog_id") != cfg.blog_id:
        base = default_profile()
        base["learned_rules"] = normalize_profile(prof).get("learned_rules", [])
        return base
    return normalize_profile(prof)


def current_style(cfg: Settings) -> tuple:
    """(프롬프트용 말투 가이드, 출처 설명)"""
    prof = current_profile(cfg)
    n_rules = len(approved_rules(prof))
    src = prof.get("source") or "기본 문체"
    if prof.get("updated"):
        src += f" · {prof['updated']}"
    if n_rules:
        src += f" · 내가 승인한 수정 규칙 {n_rules}개"
    if src.startswith("기본"):
        src += " (🧠 내 문체 화면에서 내 글로 문체를 학습시킬 수 있어요)"
    return style_prompt(prof), src


def recent_bodies(exclude: str = "", limit: int = 8, same_as: dict = None) -> list:
    """최근 '다른' 글 본문 (보관함 → 임시저장 → 내 블로그 RSS 요약) — 도입·마무리가 겹치지 않게 비교할 때
    same_as(지금 원고)를 주면 같은 원고의 이전 버전(최초 AI 원고가 같은 것)은 빼요"""
    origin = (same_as or {}).get("_ai_original", "")[:300]
    out = []
    try:
        data = load_data()
        out += [p.get("body", "") for p in data.get("posts", []) if not origin or p.get("ai_original", "")[:300] != origin]
        out += [d.get("post", {}).get("본문", "") for d in data.get("drafts", [])
                if not origin or d.get("post", {}).get("_ai_original", "")[:300] != origin]
    except Exception:
        pass
    try:
        out += [r.get("desc", "") for r in my_recent_posts(get_cfg().blog_id)]
    except Exception:
        pass
    seen, res = set(), []
    for b in out:
        k = (b or "")[:80]
        if b and b != exclude and k not in seen:
            seen.add(k)
            res.append(b)
    return res[:limit]


def commit_post(slot: str, post: dict, kw: str, reason: str = "생성"):
    """원고를 화면 상태에 넣고 곧바로 자동 임시저장 (데모 모드는 저장하지 않아요)
    - 새로 만든 원고는 '최초 AI 원고'(_ai_original)를 기억해요 → 나중에 최종본과 비교해 문체를 배워요
    - 고칠 때마다 바로 전 버전을 _versions(최근 5개)에 쌓아요 → 수정 전후 비교·되돌리기"""
    old = st.session_state.get(slot)
    post = dict(post)
    if reason == "생성" or not old:
        post.setdefault("_ai_original", post.get("본문", ""))
        post.setdefault("_ai_titles", post.get("제목목록", [])[:1])
        post.setdefault("_versions", [])
    else:
        post["_ai_original"] = old.get("_ai_original", old.get("본문", ""))
        post["_ai_titles"] = old.get("_ai_titles", old.get("제목목록", [])[:1])
        if old.get("본문") != post.get("본문"):
            post["_versions"] = (old.get("_versions", []) + [{
                "reason": old.get("_last_reason", "이전"), "time": datetime.now().strftime("%H:%M"),
                "본문": old.get("본문", ""), "제목목록": old.get("제목목록", []), "해시태그": old.get("해시태그", "")}])[-5:]
        else:
            post["_versions"] = old.get("_versions", [])
        for k in ("_pipeline", "_photo_plan", "_quality_runs"):
            if k in old and k not in post:
                post[k] = old[k]
    post["_last_reason"] = reason
    st.session_state[slot] = post
    st.session_state[SLOT_KW.get(slot, slot + "_kw")] = kw
    if not get_cfg().demo:
        try:
            autosave_draft(slot, post, kw, SLOT_KIND.get(slot, slot), reason)
        except Exception as e:
            st.session_state["_store_error"] = f"자동 임시저장 실패: {e}"


def autosave_note():
    """마지막 자동 임시저장 시각 표시"""
    last = st.session_state.get("_last_autosave")
    if last:
        t, ok, mode = last
        where = {"github": "GitHub", "local": "이 서버", "session": "이번 접속"}.get(mode, mode)
        st.markdown(f'<span class="np-saved">{"💾 " + t + " 자동 임시저장됨 (" + where + ")" if ok else "⚠️ 자동 임시저장 실패"}'
                    '</span>', unsafe_allow_html=True)


def font_notice():
    """한글 폰트를 못 찾으면 카드 글자가 깨지니 안내"""
    ok, _ = font_status()
    if not ok:
        st.warning("🔤 한글 폰트를 찾지 못했어요. 카드·썸네일 글자가 □□로 깨질 수 있어요. "
                   "GitHub 저장소에 `assets/fonts/NanumGothic-Bold.ttf`가 있는지, `packages.txt`에 `fonts-nanum`이 "
                   "있는지 확인한 뒤 앱을 Reboot 해주세요.")


def kpi_card(label: str, value, desc: str = "", key: str = None):
    """shadcn 지표 카드 (패키지가 없으면 같은 모양의 HTML 카드)"""
    if HAS_SHADCN:
        try:
            sui.metric_card(label, str(value), description=desc or None, key=key, size="sm")
            return
        except Exception:
            pass
    st.markdown(f'<div class="np-card"><div class="l">{html.escape(label)}</div>'
                f'<div class="v">{html.escape(str(value))}</div><div class="d">{html.escape(desc)}</div></div>',
                unsafe_allow_html=True)


def badge_row(items: list, key: str = None):
    """[(텍스트, 'default'|'secondary'|'outline'|'destructive')] 배지 줄"""
    if HAS_SHADCN:
        try:
            sui.badges(items, key=key)
            return
        except Exception:
            pass
    st.markdown(" ".join(f'<span class="np-chip">{html.escape(t)}</span>' for t, _ in items), unsafe_allow_html=True)


def embed_html(code: str, height: int):
    """버튼·스크립트가 든 작은 HTML 조각 넣기 (최신 st.iframe, 없으면 예전 components.html)"""
    if hasattr(st, "iframe"):
        st.iframe(code, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(code, height=height)


def _clip_button(payload: dict, label: str, done_msg: str, fail_msg: str, primary: bool = True, height: int = 80):
    """클립보드 복사 버튼 공통 (text/html이 있으면 서식째, 없으면 글자만)"""
    # <, >, & 를 유니코드 표기로 바꿔서 원고 속 글자가 <script>를 끊지 못하게 해요
    js = (json.dumps(payload, ensure_ascii=False)
          .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    bg, fg, bd = (C["accent"], "#fff", C["accent"]) if primary else (C["surface"], C["ink"], C["line"])
    embed_html(f"""
<div style="font-family:Pretendard,sans-serif;">
<button id="b" style="width:100%;padding:11px;border-radius:12px;border:1px solid {bd};
 background:{bg};color:{fg};font-weight:700;font-size:15px;cursor:pointer;">{html.escape(label)}</button>
<div id="m" style="text-align:center;font-size:13px;color:{C['muted']};margin-top:6px;"></div></div>
<script>
const d = {js};
document.getElementById('b').onclick = async () => {{
  const m = document.getElementById('m');
  try {{
    if (d.html) {{
      await navigator.clipboard.write([new ClipboardItem({{
        'text/html': new Blob([d.html], {{type:'text/html'}}),
        'text/plain': new Blob([d.text], {{type:'text/plain'}}) }})]);
    }} else {{
      await navigator.clipboard.writeText(d.text);
    }}
    m.textContent = {json.dumps(done_msg, ensure_ascii=False)};
  }} catch (e) {{
    m.textContent = {json.dumps(fail_msg, ensure_ascii=False)};
  }}
}};
</script>""", height=height)


def rich_copy_button(html_body: str, plain: str, key: str, label: str = "📋 서식째 복사하기 (스마트에디터용)"):
    """서식째 클립보드 복사 버튼 (+ 실패하면 미리보기를 드래그해서 복사)"""
    _clip_button({"html": html_body, "text": plain}, label, "복사 완료! 스마트에디터 본문에 Ctrl+V 하세요 ✨",
                 "이 브라우저에서는 막혔어요. 아래 미리보기를 드래그해서 복사하세요.")


def copy_text_button(text: str, label: str, key: str = None):
    """글자만 복사하는 작은 버튼 (해시태그 등)"""
    _clip_button({"text": text}, label, "복사 완료! 에디터 태그 칸에 붙여넣으세요.",
                 "이 브라우저에서는 막혔어요. 아래 상자에서 직접 복사하세요.", primary=False, height=72)


def show_readiness(score: int, items: list):
    color = C["olive"] if score >= 85 else (C["accent"] if score >= 65 else "#B4442F")
    verdict = "바로 발행해도 좋아요" if score >= 85 else ("조금만 다듬으면 돼요" if score >= 65 else "아직 손볼 곳이 많아요")
    rows = "".join(
        f'<div style="display:flex;gap:8px;padding:3px 0;font-size:.88rem;">'
        f'<span style="color:{C["olive"] if ok else "#B4442F"};font-weight:700;">{"✔" if ok else "✕"}</span>'
        f'<span style="color:{C["ink"] if ok else "#8A3B2A"};">{html.escape(lbl)}</span></div>'
        for ok, lbl, *_ in items)
    st.markdown(
        f'<div class="np-card" style="display:flex;gap:22px;align-items:flex-start;">'
        f'<div style="min-width:120px;text-align:center;"><div class="l">발행 준비도</div>'
        f'<div style="font-size:2.6rem;font-weight:800;color:{color};line-height:1.1;">{score}</div>'
        f'<div class="d">{verdict}</div></div><div style="flex:1;display:grid;grid-template-columns:1fr 1fr;column-gap:20px;">{rows}</div></div>',
        unsafe_allow_html=True)


def show_meta(post: dict):
    model = get_cfg().model
    meta = post.get("_meta") or {}
    if not meta:
        return
    notes = []
    if meta.get("model") and meta.get("model") != model:
        notes.append(f"한도 때문에 **{meta['model']}** 모델로 썼어요.")
    if meta.get("search_requested") and not meta.get("search_used"):
        notes.append("Google 검색이 무료 한도에서 막혀서 **검색 없이** 썼어요. 숫자는 꼭 직접 확인하세요.")
    if notes:
        st.warning(" ".join(notes))


def sponsor_must() -> dict:
    sp = st.session_state.get("_sponsor_active") or {}
    return {"keywords": sp.get("필수키워드") or [], "phrases": (sp.get("필수문구") or []) + ([sp["대가표시"]] if sp.get("대가표시") else []),
            "links": sp.get("필수링크") or []}


def show_polish_button(state_key: str, evidence: str, kw: str, images=None):
    post = st.session_state.get(state_key)
    if not post:
        return
    review = state_key == "post"
    rep = post.get("_edit_report")
    if post.get("수정내역"):
        with st.expander("✨ 편집에서 고친 내용", expanded=True):
            st.markdown(post["수정내역"])
            if rep:
                st.caption(f"자연스러움 검사 문제 {rep['issues_before']}개 → {rep['issues_after']}개"
                           + (" · 빠진 사실을 되살렸어요" if rep.get("restored") else ""))
    if rep and rep.get("kept_original"):
        st.warning("⚠️ 편집하면서 " + ", ".join(rep["lost"][:5]) + " 이(가) 빠져서 본문은 편집 전 그대로 뒀어요 (제목·태그만 반영).")
    label = "✨ 사람처럼 다듬기 (AI 티·지어낸 내용 편집)" if review else "✨ AI 티·지어낸 내용 자동 검수 및 다듬기"
    if st.button(label, key=f"polish_{state_key}", width="stretch",
                 help="문단 리듬·어미 반복·사진 나열·뻔한 인사·과장·근거 없는 경험을 찾아 고쳐요. "
                      "가격·사진 파일명·체험단 필수 문구는 지켜요. AI를 1~2번 더 불러요."):
        cfg = get_cfg()
        if not cfg.ai_ready:
            st.warning("AI 키를 넣으면 쓸 수 있어요.")
            return
        with st.spinner("원고를 사람처럼 다듬는 중..."):
            try:
                bodies = recent_bodies(exclude=post.get("본문", ""), same_as=post)
                intros, closings = recent_openings(bodies)
                new = polish_post(cfg, post, evidence, kw, images, mode="review" if review else "info",
                                  style=current_style(cfg)[0] if review else "", must=sponsor_must(),
                                  recent_intros=intros, recent_closings=closings)
                commit_post(state_key, new, kw, "사람처럼 다듬기" if review else "검수·다듬기")
                st.rerun()
            except Exception as e:
                st.error(f"편집 실패: {e} — 원고는 그대로예요.")


def show_post(post: dict, kw: str, key: str, photos_target: int = 0, target_lo: int = 0, sponsor: list = None,
              info_mode: bool = False):
    cfg = get_cfg()
    q = quality_check(post["본문"], kw, photos_target)
    extra, unv, ukeys, checked = [], [], [], 0
    if info_mode:
        unv = unverified_number_lines(post["본문"])
        ukeys = [f"unv_{key}_{hashlib.md5(l.encode()).hexdigest()[:8]}" for l in unv]
        checked = sum(1 for k in ukeys if st.session_state.get(k))
        extra.append((checked == len(unv), f"출처 없는 가격·날짜 확인 {checked}/{len(unv)}줄"
                      + (" — 아래 목록에서 확인한 줄을 체크하세요" if checked < len(unv) else "")))
    score, items = readiness(post, kw, q, photos_target, target_lo, my_recent_posts(cfg.blog_id), sponsor, extra)
    show_readiness(score, items)
    if info_mode and unv:
        vres = st.session_state.get(f"verify_{key}", {})
        left_n = len(unv) - checked
        with st.expander(f"🔎 발행 전에 확인할 숫자 {len(unv)}줄 (남은 {left_n}줄)", expanded=bool(vres)):
            v1, v2 = st.columns([1.3, 2])
            with v1:
                if st.button("🤖 자동으로 확인하기", type="primary", width="stretch", key=f"verify_btn_{key}",
                             disabled=not (cfg.has_naver or cfg.demo),
                             help="매장별로 네이버 뉴스·블로그를 찾아 원고 숫자와 대조해요. 확인된 줄은 자동으로 체크돼요."):
                    with st.spinner("매장별로 기사·블로그를 찾아 대조하는 중... (30초~1분)"):
                        blocks = group_fact_blocks(post["본문"], unv)
                        vres = auto_verify(cfg, blocks, kw) if not cfg.demo else {
                            l: {"status": ["확인됨", "확인 불가", "상충", "일부 확인"][i % 4], "link": "https://example.com",
                                "note": "데모"} for i, l in enumerate(unv)}
                    st.session_state[f"verify_{key}"] = vres
                    for line, k in zip(unv, ukeys):           # 확인됨·일반만 자동 체크 (일부 확인은 직접 봐야 해요)
                        if normalize_status(vres.get(line, {}).get("status", "")) in ("확인됨", "일반"):
                            st.session_state[k] = True
                    st.rerun()
            with v2:
                if vres:
                    cnt = fc_summarize(vres)
                    st.caption(" · ".join(f"{FC_ICON[s_]} {s_} {cnt[s_]}" for s_ in FC_STATUSES) +
                               " — 🟡·⚠️·❓ 줄만 공식 채널에서 직접 확인하면 돼요. '확인됨'은 한 자료 안에 가게 이름과 값이 함께 있을 때만이에요.")
                else:
                    st.caption("버튼을 누르면 출처에서 확인된 줄은 자동 체크되고, 출처와 다르거나 못 찾은 줄만 남아요.")
            blocks = group_fact_blocks(post["본문"], unv)
            kmap = dict(zip(unv, ukeys))
            order = {"상충": 0, "확인 불가": 1, "일부 확인": 2, "": 3, "일반": 4, "확인됨": 5}
            st_of = lambda l: normalize_status(vres[l]["status"]) if l in vres else ""
            for b_ in sorted(blocks, key=lambda b: min(order.get(st_of(l), 3) for l in b["lines"])):
                st.markdown(f"**{b_['name']}**")
                for line in b_["lines"]:
                    v = vres.get(line, {})
                    s_ = st_of(line)
                    tag = FC_ICON.get(s_, "")
                    note = (f" — {v['note']}" if v.get("note") and s_ in ("상충", "일부 확인") else "") + \
                           (f" ({v['as_of']} 자료)" if v.get("as_of") and s_ != "확인 불가" else "")
                    lc1, lc2 = st.columns([6, 1])
                    with lc1:
                        st.checkbox(f"{tag} {line[:110]}{note}", key=kmap[line])
                    with lc2:
                        if v.get("link"):
                            st.link_button("출처", v["link"], width="stretch")
    if q["예전 글과 겹침"]:
        src = q.get("겹친 글") or []
        st.error(f"⚠️ 내 예전 글과 똑같은 문장 {len(q['예전 글과 겹침'])}개 — 그대로 올리면 네이버가 유사 문서로 볼 수 있어요. "
                 "'검수 및 다듬기'를 누르거나 직접 바꿔주세요:\n\n" + "\n".join(f"- {h}" for h in q["예전 글과 겹침"][:8])
                 + (f"\n\n겹친 글: {', '.join(src[:4])}" if src else ""))
    if q["사진 최대 연속"] >= 4:
        st.warning(f"📷 사진이 {q['사진 최대 연속']}장 연달아 붙어 있어요. 흐름이 바뀌는 곳에 짧은 이야기 문단을 넣어 나눠 주세요.")
    if q["반말 문장"]:
        st.warning("반말 메모체가 남아 있어요: " + " / ".join(q["반말 문장"][:4]))
    if q["AI 말투"]:
        st.warning("AI 말투 발견: " + ", ".join(sorted(set(q["AI 말투"]))) + " → '검수 및 다듬기'를 누르거나 직접 고쳐주세요.")
    return q


def finishing_tools(post: dict, kw: str, key: str, kind: str, files=None, extra: dict = None, board: dict = None):
    """발행 도구: 서식째 복사 · 사진 순서 ZIP · 보관함 저장"""
    st.markdown("#### 🧰 발행 도구")
    mapping, zip_bytes = {}, None
    if files:
        with st.container(border=True):
            st.markdown("**📦 사진 ZIP 옵션** — 원고 순서대로 01_, 02_… 이름을 붙여 한 번에 받아요.")
            o1, o2, o3 = st.columns(3)
            with o1:
                strip_gps = st.checkbox("📍 GPS 삭제", value=True, key=f"zip_gps_{key}",
                                        help="사진 속 촬영 위치를 지워요. 집 근처 사진이 있다면 꼭 켜두세요.")
            with o2:
                resize = st.checkbox(f"📐 {NAVER_WIDTH}px", value=True, key=f"zip_w_{key}",
                                     help="네이버 블로그 본문 폭에 맞춰 용량을 줄여요. 더 작은 사진은 그대로 둬요.")
            with o3:
                wm_on = st.checkbox("💧 워터마크", value=False, key=f"zip_wm_{key}",
                                    help="사진 오른쪽 아래에 반투명 블로그 ID를 넣어요.")
            wm = get_cfg().blog_name
            if wm_on:
                wm = st.text_input("워터마크 글자", wm, key=f"zip_wm_t_{key}")
            heic_n = sum(1 for f in files if is_heic(f.name))
            if heic_n:
                st.caption(f"아이폰 HEIC 사진 {heic_n}장은 JPG로 바꿔서 넣어요." if HEIF_OK else
                           f"⚠️ HEIC 사진 {heic_n}장은 변환 도구(pillow-heif)가 없어 원본 그대로 들어가요.")
        board = board or {}
        if board.get("tone") and board["tone"] != "원본 유지":
            st.caption(f"🎨 보정 '{board['tone']}'이 ZIP의 모든 사진에 들어가요.")
        if board.get("blur"):
            st.caption(f"🔒 아래 30% 가림: {', '.join(sorted(board['blur']))}")
        zip_bytes, mapping = photos_zip(files, photo_order(post["본문"], [f.name for f in files]),
                                        strip_gps=strip_gps, width=NAVER_WIDTH if resize else 0,
                                        watermark=(wm.strip() if wm_on else ""),
                                        tone_preset=board.get("tone", "원본 유지"), blur_names=board.get("blur", ()),
                                        extra_files=board.get("extra", ()))
    # ── 스마트에디터 ONE 복사 옵션 ──
    f1, f2 = st.columns([1.6, 1])
    with f1:
        fmt = st.radio("복사 서식", ["깔끔 서식 (에디터 호환)", "꾸민 서식 (색·소제목)"], horizontal=True, key=f"fmt_{key}",
                       help="깔끔 서식은 스마트에디터 ONE이 잘 받아들이는 기본 태그(문단·굵게·링크)만 써서 붙여넣어도 서식이 덜 깨져요.")
    with f2:
        no_photo = st.checkbox("📷 사진 자리 표시 빼기", key=f"nophoto_{key}",
                               help="[📷 사진: …] · [🖼️ 이미지: …] 줄을 빼고 복사해요. 사진을 에디터에서 따로 넣을 때 편해요.")
    pub_body = strip_cites(post["본문"])          # 발행용: 출처 번호 제거
    if no_photo:
        pub_body = strip_photo_marks(pub_body)
    html_body = body_to_html(pub_body, mapping, clean=fmt.startswith("깔끔"))
    rich_copy_button(html_body, pub_body, key=f"copy_{key}",
                     label="📋 본문 복사하기 (" + ("깔끔 서식" if fmt.startswith("깔끔") else "꾸민 서식")
                           + (" · 사진 자리 없이" if no_photo else "") + ")")
    if post.get("해시태그"):
        copy_text_button(post["해시태그"], "#️⃣ 해시태그 복사", key=f"tag_{key}")
    if kind == "방문 후기":
        shop = (st.session_state.get("f_shop") or "").strip()
        addr = (st.session_state.get("f_addr") or "").strip()
        if shop or addr:
            copy_text_button(f"{shop} {addr}".strip(), "📍 상호명 + 주소 복사 (지도 첨부용)", key=f"map_{key}")
            st.caption("스마트에디터 상단 '장소' 버튼 → 검색칸에 붙여넣으면 지도를 바로 찾을 수 있어요.")
        else:
            st.caption("📍 가게 이름·주소를 적어 두면 지도 첨부용 복사 버튼이 생겨요.")
    if strip_cites(post["본문"]) != post["본문"]:
        st.caption("복사할 때 본문의 출처 번호([3] 같은 것)는 자동으로 빠져요. 출처 목록은 위 '참고한 자료'에 있어요.")
    t2, t3 = st.columns(2) if files else (None, st.container())
    if files:
        with t2:
            st.download_button("🗂 사진 순서대로 ZIP 받기", zip_bytes, f"{safe_name(kw)}_사진.zip", "application/zip",
                               width="stretch", key=f"zip_{key}",
                               help="원고에 나오는 순서대로 01_, 02_… 이름을 붙였어요. 에디터에 한꺼번에 끌어 넣으면 순서대로 들어가요.")
    with t3:
        crm_id = (extra or {}).get("crm_id")
        if st.button("💾 보관함에 저장" + (" (체험단 일정에 연결)" if crm_id else ""), width="stretch", key=f"save_{key}"):
            data = load_data()
            rec = new_post_record(post, kw, kind, {k: v for k, v in (extra or {}).items() if k != "crm_id"})
            target = next((p for p in data["posts"] if crm_id and p.get("id") == crm_id), None)
            if target:                                    # 미리 등록한 체험단 일정에 원고를 채워 넣어요
                for k in ("title", "titles", "body", "tags", "keyword", "ai_original", "ai_title"):
                    target[k] = rec[k]
                for k, v in rec.items():
                    if k in ("sponsor", "agency", "visit_due", "post_due", "benefit_value") and v not in ("", None, 0):
                        target[k] = v
                if target.get("status") == "방문 예정":
                    target["status"] = "초안"
            else:
                data["posts"].insert(0, rec)
            ok = save_data(data)
            st.toast("보관함에 저장했어요 🗂" if ok else "저장에 실패했어요. 위쪽 안내를 확인하세요.")
    if st.toggle("📱 모바일 미리보기 (네이버 앱 360px)", key=f"mob_{key}",
                 help="실제 휴대폰 화면 폭으로 줄바꿈·문단 길이·사진 배치를 확인해요."):
        mobile_preview(post, kw, files, key)
    with st.expander("👀 서식 미리보기 (복사 버튼이 안 되면 여기를 드래그해서 복사)"):
        st.markdown(f'<div style="background:#fff;border-radius:12px;padding:18px 22px;">{html_body}</div>',
                    unsafe_allow_html=True)


def score_up_tools(state_key: str, prompt_key: str, system_key: str, kw: str, q: dict, need_images: int,
                   info_mode: bool, search_key: str = None, images=None):
    """🔧 점수 올리기 자동 수정 + ✏️ 직접 고치기"""
    post = st.session_state.get(state_key)
    if not post:
        return
    todo = fix_instructions(post, kw, q, need_images, info_mode)
    blanks = q["직접 채울 빈칸"]
    c1, c2 = st.columns([1.2, 1])
    with c1:
        label = f"🔧 점수 올리기 자동 수정 ({len(todo)}가지)" if todo else "🔧 AI가 고칠 항목 없음"
        if st.button(label, type="primary", width="stretch", disabled=not todo, key=f"fix_{state_key}",
                     help="키워드 반복·이미지 수·AI 말투·반말·사진 연속 배치를 한 번에 고쳐요. 새 사실은 추가하지 않아요."):
            cfg = get_cfg()
            if not cfg.ai_ready or not st.session_state.get(prompt_key):
                st.warning("AI 키를 넣고 원고를 한 번 만든 뒤에 쓸 수 있어요.")
            else:
                with st.spinner("점수 깎인 부분을 고치는 중..."):
                    try:
                        up = (st.session_state[prompt_key] + f"\n\n[이전 원고]\n{post['본문']}\n\n[수정 요청 — 아래만 고치고 "
                              "나머지 내용·사실·출처 번호·빈칸은 그대로 둬. 같은 출력 형식으로 전체를 다시 써]\n- " + "\n- ".join(todo))
                        new = write_post(cfg, up, st.session_state[system_key], kw, temperature=0.4, images=images,
                                         search=st.session_state.get(search_key, False) if search_key else False)
                        for k_ in ("이미지기획", "요약카드", "참고자료", "차별화포인트"):
                            new[k_] = new.get(k_) or post.get(k_, "")
                        commit_post(state_key, new, kw, "점수 올리기 자동 수정")
                        st.rerun()
                    except Exception as e:
                        st.error(f"자동 수정 실패: {e}")
    with c2:
        if blanks:
            st.caption(f"✍️ 빈칸 {len(blanks)}곳은 AI가 채울 수 없어요(지어내면 안 되니까요). "
                       "아래 '본문 직접 고치기'에서 확인한 정보로 채우면 점수가 올라가요.")
    with st.expander("✏️ 본문 직접 고치기 (고치고 '적용'을 누르면 점수가 바로 다시 계산돼요)"):
        edited = st.text_area("본문", post["본문"], height=360, key=f"edit_{state_key}_{hash(post['본문']) % 10**8}",
                              label_visibility="collapsed")
        if st.button("적용", key=f"apply_{state_key}"):
            post["본문"] = edited
            commit_post(state_key, post, kw, "직접 수정")
            st.rerun()


def related_links_box(slot: str, kw: str):
    """🔗 내 블로그 과거 글 중 지역·메뉴가 겹치는 글 2~3개 → 본문 하단 '함께 보면 좋은 글'에 넣기"""
    post = st.session_state.get(slot)
    if not post:
        return
    cfg = get_cfg()
    recs = related_posts(kw, post.get("본문", ""), cfg.blog_id)
    with st.expander(f"🔗 함께 보면 좋은 글 추천 {len(recs)}개 (체류시간 ↑)", expanded=False):
        if not recs:
            st.caption("내 블로그 최근 글·보관함 발행 글 중 이 키워드와 지역·메뉴가 겹치는 글이 아직 없어요. "
                       "같은 지역 글을 쌓을수록 서로 이어서 체류시간을 늘릴 수 있어요.")
            return
        picks = []
        for i, r in enumerate(recs):
            if st.checkbox(f"{r['title']}", value=True, key=f"rel_{slot}_{i}", help=f"겹치는 단어: {r['why']}"):
                picks.append(r)
            st.caption(f"겹치는 단어: {r['why']} · {r['link']}")
        if st.button("⬇️ 본문 맨 아래에 넣기", key=f"rel_ins_{slot}", disabled=not picks, type="primary"):
            post["본문"] = insert_related_block(post["본문"], picks)
            commit_post(slot, post, kw, "함께 보면 좋은 글 추가")
            st.rerun()


# ════════════════════════════════════════════════════════════════
# Phase 3 — 제목 CTR 진단 · 모바일 미리보기
# ════════════════════════════════════════════════════════════════
def _badge(text: str, kind: str) -> str:
    color = {"ok": (C["olive"], "#EEF3E8"), "warn": ("#B4442F", "#F9E4DE"), "info": (C["muted"], C["sand"])}[kind]
    return (f'<span style="display:inline-block;font-size:.74rem;font-weight:700;color:{color[0]};background:{color[1]};'
            f'border-radius:999px;padding:2px 9px;margin:0 4px 4px 0;">{html.escape(text)}</span>')


def title_panel(titles: list, kw: str, key: str):
    """제목 후보 5개 + CTR 진단 (모바일 24자 컷라인 · 키워드 앞배치 · 숫자 · 광고성 금칙어)"""
    st.markdown("#### 제목 후보 · CTR 진단")
    st.caption(f"네이버 모바일 검색 결과에는 제목 앞 {MOBILE_TITLE_CUT}자 정도만 보여요. 흐린 부분은 잘려서 안 보일 수 있어요.")
    diags = [title_ctr(t, kw) for t in titles[:5]]
    best = max(range(len(diags)), key=lambda i: diags[i]["score"]) if diags else -1
    for i, d in enumerate(diags):
        t = d["title"]
        shown = html.escape(t[:MOBILE_TITLE_CUT])
        rest = html.escape(t[MOBILE_TITLE_CUT:])
        cut_html = (f'{shown}<span style="color:{C["line"]};border-left:2px dashed {C["accent"]};margin-left:2px;'
                    f'padding-left:3px;">{rest}</span>' if rest else shown)
        badges = [
            _badge("✅ 키워드 앞배치" if d["front"] else ("⚠️ 키워드가 뒤쪽" if d["kw_found"] else "⚠️ 키워드 없음"),
                   "ok" if d["front"] else "warn"),
            _badge(f"✂ {d['len']}자 · 잘림" if d["cut"] else f"📏 {d['len']}자 · 다 보임",
                   "info" if d["in_cut"] or not d["cut"] else "warn"),
            _badge("🔢 숫자 포함" if d["num"] else "숫자 없음", "ok" if d["num"] else "info"),
            _badge("⚠️ 광고성: " + ", ".join(d["ads"]) if d["ads"] else "광고성 단어 없음", "warn" if d["ads"] else "ok"),
        ]
        crown = " 👑 추천" if i == best and len(diags) > 1 else ""
        st.markdown(
            f'<div class="np-card" style="padding:10px 14px;margin-bottom:6px;height:auto;">'
            f'<div style="display:flex;justify-content:space-between;gap:10px;align-items:baseline;">'
            f'<div style="font-weight:700;font-size:1rem;color:{C["ink"]};">{cut_html}</div>'
            f'<div style="font-weight:800;color:{C["accent"]};white-space:nowrap;">{d["score"]}점{crown}</div></div>'
            f'<div style="margin-top:6px;">{"".join(badges)}</div></div>', unsafe_allow_html=True)
        st.code(t, language=None)


@st.cache_data(show_spinner=False, max_entries=8)
def _phone_html(body_html: str, title: str, blog_id: str, tags: str) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8">
<style>
 body {{ margin:0; background:transparent; font-family:'Nanum Gothic','Apple SD Gothic Neo',Pretendard,sans-serif; }}
 .phone {{ width:360px; height:720px; margin:0 auto; border:10px solid #2B2420; border-radius:38px; overflow:hidden;
          background:#fff; box-shadow:0 10px 30px rgba(59,47,39,.25); display:flex; flex-direction:column; }}
 .bar {{ height:26px; font-size:12px; display:flex; justify-content:space-between; align-items:center; padding:0 18px;
        color:#222; flex:none; }}
 .nav {{ height:44px; border-bottom:1px solid #eee; display:flex; align-items:center; padding:0 14px; font-size:14px;
        font-weight:700; color:#03C75A; flex:none; }}
 .scroll {{ overflow-y:auto; flex:1; }}
 .head {{ padding:18px 16px 12px; border-bottom:1px solid #f0f0f0; }}
 .head h1 {{ font-size:21px; line-height:1.45; margin:0 0 8px; color:#111; font-weight:800; word-break:keep-all; }}
 .head .meta {{ font-size:12px; color:#999; }}
 .content {{ padding:14px 16px 30px; font-size:16px; line-height:1.8; color:#222; word-break:keep-all; overflow-wrap:anywhere; }}
 .content p {{ margin:0 0 6px !important; font-size:16px !important; }}
 .content h3 {{ font-size:19px !important; }}
 .content img {{ max-width:100%; }}
 .tags {{ padding:0 16px 40px; color:#5a7bbf; font-size:14px; line-height:1.8; word-break:keep-all; }}
</style></head><body>
<div class="phone"><div class="bar"><span>9:41</span><span>▮▮▮ ◔</span></div>
<div class="nav">N blog · {html.escape(blog_id)}</div>
<div class="scroll"><div class="head"><h1>{html.escape(title)}</h1><div class="meta">{html.escape(blog_id)} · 방금 전</div></div>
<div class="content">{body_html}</div><div class="tags">{html.escape(tags)}</div></div></div>
</body></html>"""


def mobile_preview(post: dict, kw: str, files=None, key: str = ""):
    """네이버 블로그 앱 폭(360px) 시뮬레이터 + 모바일 가독성 진단"""
    cfg = get_cfg()
    body = strip_cites(post.get("본문", ""))
    images = {}
    for f in (files or [])[:30]:
        uri = thumb_data_uri(f.name, f.getvalue())
        if uri:
            images[f.name] = uri
    titles = post.get("제목목록") or [kw]
    t_pick = st.selectbox("미리 볼 제목", titles[:5], key=f"mob_title_{key}")
    r = mobile_readability(body)
    k1, k2 = st.columns(2)
    with k1:
        kpi_card("예상 스크롤 화면 수", f"약 {r['예상 화면 수']}화면", "휴대폰 한 화면 ≈ 17줄 기준", key=f"mob_k1_{key}")
    with k2:
        kpi_card("문단 평균 길이", f"{r['평균 줄 수']}줄", "2~4줄이 읽기 편해요", key=f"mob_k2_{key}")
    embed_html(_phone_html(body_to_html(body, images=images), t_pick, cfg.blog_name or "my blog",
                           post.get("해시태그", "")), height=760)
    if r["긴 문단"]:
        st.warning(f"휴대폰에서 6줄 넘는 문단 {len(r['긴 문단'])}개 — 1~2문장씩 나누면 이탈이 줄어요:\n\n"
                   + "\n".join(f"- {p[:40]}…" for p in r["긴 문단"][:4]))
    else:
        st.success("긴 문단이 없어요. 휴대폰에서 읽기 편한 호흡이에요.")
    d = title_ctr(t_pick, kw)
    if d["cut"]:
        st.caption(f"✂ 이 제목은 {d['len']}자라 모바일 검색 결과에서 '{t_pick[:MOBILE_TITLE_CUT]}…'까지만 보여요.")
    if files and len(images) < len(files):
        st.caption(f"사진 {len(files) - len(images)}장은 미리보기에 못 넣었어요 (30장 초과 또는 열 수 없는 형식).")
