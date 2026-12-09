"""
ui/components.py — 여러 탭이 같이 쓰는 화면 조각
- 지표 카드·배지·구역 제목, 발행 준비도 카드
- 원고 결과 화면(show_post: 점수 + 팩트 자동확인 + 경고), 점수 올리기, 검수 버튼
- 발행 도구(서식 복사·사진 ZIP·보관함 저장), 원고 확정+자동 임시저장(commit_post)
"""
import hashlib
import html
import json

import streamlit as st

from config import C, Settings, get_cfg
from domain.analyzer import (group_fact_blocks, insert_related_block, quality_check, readiness, related_posts,
                             unverified_number_lines)
from domain.parser import body_to_html, photo_order, strip_cites
from domain.prompts import DEFAULT_STYLE_GUIDE, fix_instructions
from domain.writer import auto_verify, polish_post, write_post
from services.media import HEIF_OK, NAVER_WIDTH, font_status, is_heic, photos_zip, safe_name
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


def section_title(num: str, title: str, sub: str = ""):
    """구역 제목: [번호] 제목 · 설명"""
    st.markdown(f'<div class="np-sec"><span class="n">{html.escape(num)}</span><span class="t">{html.escape(title)}</span>'
                f'<span class="s">{html.escape(sub)}</span></div>', unsafe_allow_html=True)


def current_style(cfg: Settings) -> tuple:
    """(말투 규칙, 출처 설명) — 지금 블로그 ID로 만든 프로필이 있으면 그것, 없으면 기본 규칙"""
    prof = load_profile()
    if prof.get("style_guide") and prof.get("blog_id") == cfg.blog_id:
        return prof["style_guide"], f"{cfg.blog_id} 최근 글 {prof.get('n_posts', '?')}편에서 뽑은 말투"
    return DEFAULT_STYLE_GUIDE, "기본 말투 규칙 (사이드바 '📝 내 블로그 · 말투 프로필'에서 내 말투로 바꿀 수 있어요)"


def commit_post(slot: str, post: dict, kw: str, reason: str = "생성"):
    """원고를 화면 상태에 넣고 곧바로 자동 임시저장 (데모 모드는 저장하지 않아요)"""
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


def rich_copy_button(html_body: str, plain: str, key: str):
    """서식째 클립보드 복사 버튼 (+ 실패하면 미리보기를 드래그해서 복사)"""
    # <, >, & 를 유니코드 표기로 바꿔서 원고 속 글자가 <script>를 끊지 못하게 해요
    payload = (json.dumps({"html": html_body, "text": plain}, ensure_ascii=False)
               .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    embed_html(f"""
<div style="font-family:Pretendard,sans-serif;">
<button id="b" style="width:100%;padding:12px;border-radius:12px;border:1px solid {C['accent']};
 background:{C['accent']};color:#fff;font-weight:700;font-size:15px;cursor:pointer;">📋 서식째 복사하기 (스마트에디터용)</button>
<div id="m" style="text-align:center;font-size:13px;color:{C['muted']};margin-top:6px;"></div></div>
<script>
const d = {payload};
document.getElementById('b').onclick = async () => {{
  const m = document.getElementById('m');
  try {{
    await navigator.clipboard.write([new ClipboardItem({{
      'text/html': new Blob([d.html], {{type:'text/html'}}),
      'text/plain': new Blob([d.text], {{type:'text/plain'}}) }})]);
    m.textContent = '복사 완료! 스마트에디터 본문에 Ctrl+V 하세요 ✨';
  }} catch (e) {{
    m.textContent = '이 브라우저에서는 막혔어요. 아래 미리보기를 드래그해서 복사하세요.';
  }}
}};
</script>""", height=80)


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


def show_polish_button(state_key: str, evidence: str, kw: str, images=None):
    post = st.session_state.get(state_key)
    if not post:
        return
    if post.get("수정내역"):
        with st.expander("✨ 검수에서 고친 내용", expanded=True):
            st.markdown(post["수정내역"])
    if st.button("✨ AI 티·지어낸 내용 자동 검수 및 다듬기", key=f"polish_{state_key}", width="stretch",
                 help="메모·사진·자료와 원고를 대조해 지어낸 내용과 모순을 지우고 말투를 다듬어요. AI를 한 번 더 호출해요."):
        cfg = get_cfg()
        if not cfg.ai_ready:
            st.warning("AI 키를 넣으면 쓸 수 있어요.")
            return
        with st.spinner("원고를 검수하고 다듬는 중..."):
            try:
                commit_post(state_key, polish_post(cfg, post, evidence, kw, images), kw, "검수·다듬기")
                st.rerun()
            except Exception as e:
                st.error(f"검수 실패: {e}")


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
                            l: {"status": ["확인", "못찾음", "다름"][i % 3], "link": "https://example.com", "note": "데모"}
                            for i, l in enumerate(unv)}
                    st.session_state[f"verify_{key}"] = vres
                    for line, k in zip(unv, ukeys):
                        if vres.get(line, {}).get("status") in ("확인", "일반"):
                            st.session_state[k] = True
                    st.rerun()
            with v2:
                if vres:
                    cnt = {s_: sum(1 for v in vres.values() if v["status"] == s_) for s_ in ("확인", "일반", "다름", "못찾음")}
                    st.caption(f"✅ 확인 {cnt['확인']} · 💬 일반 조언 {cnt['일반']} · ⚠️ 출처와 다름 {cnt['다름']} · "
                               f"❓ 못 찾음 {cnt['못찾음']} — ⚠️·❓ 줄만 공식 채널에서 직접 확인하면 돼요.")
                else:
                    st.caption("버튼을 누르면 출처에서 확인된 줄은 자동 체크되고, 출처와 다르거나 못 찾은 줄만 남아요.")
            icon = {"확인": "✅", "일반": "💬", "다름": "⚠️", "못찾음": "❓"}
            blocks = group_fact_blocks(post["본문"], unv)
            kmap = dict(zip(unv, ukeys))
            order = {"다름": 0, "못찾음": 1, "": 2, "일반": 3, "확인": 4}
            for b_ in sorted(blocks, key=lambda b: min(order.get(vres.get(l, {}).get("status", ""), 2) for l in b["lines"])):
                st.markdown(f"**{b_['name']}**")
                for line in b_["lines"]:
                    v = vres.get(line, {})
                    tag = icon.get(v.get("status", ""), "")
                    note = f" — {v['note']}" if v.get("note") and v.get("status") in ("다름",) else ""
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
    if q["사진 최대 연속"] >= 3:
        st.warning(f"📷 사진이 {q['사진 최대 연속']}장 연달아 붙어 있어요. '검수 및 다듬기'를 누르면 1~2장씩 나누고 설명을 붙여요.")
    if q["반말 문장"]:
        st.warning("반말 메모체가 남아 있어요: " + " / ".join(q["반말 문장"][:4]))
    if q["AI 말투"]:
        st.warning("AI 말투 발견: " + ", ".join(sorted(set(q["AI 말투"]))) + " → '검수 및 다듬기'를 누르거나 직접 고쳐주세요.")
    return q


def finishing_tools(post: dict, kw: str, key: str, kind: str, files=None, extra: dict = None):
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
            wm = get_cfg().blog_id
            if wm_on:
                wm = st.text_input("워터마크 글자", wm, key=f"zip_wm_t_{key}")
            heic_n = sum(1 for f in files if is_heic(f.name))
            if heic_n:
                st.caption(f"아이폰 HEIC 사진 {heic_n}장은 JPG로 바꿔서 넣어요." if HEIF_OK else
                           f"⚠️ HEIC 사진 {heic_n}장은 변환 도구(pillow-heif)가 없어 원본 그대로 들어가요.")
        zip_bytes, mapping = photos_zip(files, photo_order(post["본문"], [f.name for f in files]),
                                        strip_gps=strip_gps, width=NAVER_WIDTH if resize else 0,
                                        watermark=(wm.strip() if wm_on else ""))
    pub_body = strip_cites(post["본문"])          # 발행용: 출처 번호 제거
    html_body = body_to_html(pub_body, mapping)
    rich_copy_button(html_body, pub_body, key=f"copy_{key}")
    if pub_body != post["본문"]:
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
                for k in ("title", "titles", "body", "tags", "keyword"):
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
