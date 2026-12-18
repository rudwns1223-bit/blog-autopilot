"""
ui/tab_review.py — ✍️ 2. 방문 후기
사진(Gemini·Claude는 직접 봄) + 가게 정보(지역 검색 자동 채우기) + 메모·인터뷰 → 원고 → 점수·검수·발행 도구
"""
import hashlib
from datetime import date, datetime, timedelta

import requests
import streamlit as st

from config import DISCLOSURE, POST_TYPES, REVIEW_TARGETS
from domain.analyzer import body_len, quality_check, sponsor_checks
from domain.demo import DEMO_QUESTIONS, demo_post
from domain.parser import parse_post
from domain.pipeline import STAGES, StageError, input_hash, new_state, run_hq, smart_questions, sponsor_text
from domain.compare import compare_versions
from domain.prompts import REVIEW_PROMPT, REVIEW_PROMPT_V21, build_user_prompt
from domain.quality import recent_openings
from domain.storyline import (BODY_MAX, LAYOUT_LABEL, layout_problems, photo_records, photo_usage, pick_for_body,
                              plan_text, sample_evenly)
from domain.writer import (ask, extract_receipt, extract_sponsor_rules, fix_layout, polish_post, receipt_to_fields,
                           write_post)
from services.media import PHOTO_TYPES, make_magazine_thumbnail, prepare_images, process_photo
from services.naver_api import blog_search, naver_local
from services.storage import load_data
from ui.photo_board import photo_board, queue_board_changes
from ui.quality_ui import diff_panel, quality_panel
from ui.components import (autosave_note, commit_post, current_profile, current_style, finishing_tools, recent_bodies, related_links_box,
                           score_up_tools, show_meta, show_polish_button, show_post, sponsor_must, title_panel)


def _competitors(kw: str, cfg, fetch: bool = False) -> list:
    """이 키워드의 상위 노출 글 10개. 이미 불러온 게 있으면 그대로, fetch=True일 때만 새로 불러와요."""
    cache = st.session_state.get("_competitors") or {}
    if kw and cache.get("kw") == kw:
        return cache["items"]
    if not fetch or not kw or not cfg.has_naver or cfg.demo:
        return []
    try:
        items = blog_search(kw, cfg.nv_id, cfg.nv_sec, 10, cfg.nv_kind)["items"]
    except Exception as e:
        st.caption(f"상위 노출 글을 못 불러왔어요 ({e}). 상위 글 분석 없이 계속할게요.")
        items = []
    st.session_state["_competitors"] = {"kw": kw, "items": items}
    return items


SP_KEYS = {"필수키워드": "sp_kw", "필수링크": "sp_link", "필수문구": "sp_phrase", "금지표현": "sp_ban"}


def _as_date(v):
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _apply_rules_to_widgets(r: dict):
    """가이드에서 뽑은 조건을 입력칸에 바로 반영 (위젯을 그리기 전에 불러야 해요)"""
    for k, wk in SP_KEYS.items():
        st.session_state[wk] = ", ".join(r.get(k) or [])
    st.session_state["sp_photo"] = int(r.get("최소사진") or 0)
    st.session_state["sp_chars"] = int(r.get("최소글자") or 0)
    if r.get("플랫폼"):
        st.session_state["sp_agency"] = r["플랫폼"]
    if _as_date(r.get("방문기한")):
        st.session_state["sp_visit"] = _as_date(r["방문기한"])
    if _as_date(r.get("포스팅마감")):
        st.session_state["sp_post"] = _as_date(r["포스팅마감"])
    if r.get("제공가치"):
        try:
            st.session_state["sp_value"] = int(str(r["제공가치"]).replace(",", "").replace("원", ""))
        except ValueError:
            pass


def _prefill_from_crm():
    """보관함 체험단 일정을 고르면 업체·날짜·제공 가치·가게 이름을 채워요 (선택 바뀔 때 콜백)"""
    rid = st.session_state.get("sp_crm")
    rec = next((p for p in load_data().get("posts", []) if p.get("id") == rid), None)
    if not rec:
        return
    st.session_state["sp_agency"] = rec.get("agency", "")
    st.session_state["sp_visit"] = _as_date(rec.get("visit_due"))
    st.session_state["sp_post"] = _as_date(rec.get("post_due"))
    st.session_state["sp_value"] = int(rec.get("benefit_value") or 0)
    if not st.session_state.get("f_shop"):
        st.session_state["f_shop"] = rec.get("title", "")


def _crm_fields() -> dict:
    """체험단 일정 입력 (보관함 CRM에 같이 저장) → {agency, visit_due, post_due, benefit_value, crm_id}"""
    st.markdown("**🗓 체험단 일정** — 보관함의 마감 D-Day·제공 가치 집계에 쓰여요.")
    sched = [p for p in load_data().get("posts", []) if p.get("sponsor") and p.get("status") == "방문 예정"]
    labels = {p["id"]: f"{p.get('title', '')} · 방문 {p.get('visit_due') or '-'} · {p.get('agency') or ''}" for p in sched}
    crm_id = st.selectbox("보관함에 미리 등록한 체험단과 연결", [""] + list(labels), key="sp_crm",
                          format_func=lambda i: "(연결 안 함 · 새로 저장)" if not i else labels.get(i, i),
                          on_change=_prefill_from_crm,
                          help="보관함에서 '➕ 체험단 일정 등록'으로 만든 일정에 이 원고를 채워 넣어요.")
    c1, c2 = st.columns(2)
    with c1:
        agency = st.text_input("체험단 플랫폼·업체", key="sp_agency", placeholder="예: 레뷰, 강남맛집, 업체 직접")
        visit = st.date_input("방문 기한", value=None, key="sp_visit")
    with c2:
        value = st.number_input("제공 가치 (원)", 0, 10_000_000, step=5000, key="sp_value")
        post_due = st.date_input("포스팅 마감", value=None, key="sp_post")
    return {"agency": agency.strip(), "visit_due": visit.isoformat() if visit else "",
            "post_due": post_due.isoformat() if post_due else "", "benefit_value": int(value or 0),
            "crm_id": crm_id or ""}

def review_thumbnail(post: dict, kw: str, board: dict, cfg):
    """⭐ 대표 썸네일 사진(보정 프리셋 적용) + 1순위 제목 → 매거진 썸네일. ZIP에 00_대표썸네일.png로 들어가요"""
    st.markdown("#### 🖼️ 대표 썸네일")
    src = board.get("thumb")
    titles = post.get("제목목록") or [kw]
    c1, c2 = st.columns([1.4, 1])
    with c1:
        t_title = st.selectbox("썸네일 제목 (1순위 제목이 기본)", titles[:5], key="rv_thumb_title")
        t_text = st.text_input("썸네일에 들어갈 글자 (짧을수록 좋아요)", t_title, key=f"rv_thumb_txt_{t_title}")
        badge = st.text_input("작은 배지", f"{kw.split()[0] if kw else ''} 방문 후기".strip(), key="rv_thumb_badge")
    bg = None
    if src is not None:
        bg, _ = process_photo(src.getvalue(), src.name, False, 1600, "", board.get("tone", "원본 유지"))
    png = make_magazine_thumbnail(t_text, bg, badge=badge, watermark=cfg.blog_name)
    with c2:
        st.image(png, width="stretch",
                 caption=f"배경: {src.name if src is not None else '사진 없음(그라데이션)'} · 보정: {board.get('tone')}")
    if src is None:
        st.caption("사진 보드에서 '⭐ 대표로'를 누르면 그 사진이 배경이 돼요.")
    st.download_button("⬇️ 대표 썸네일 PNG", png, f"{kw.replace(' ', '_')}_대표썸네일.png", "image/png",
                       key="rv_thumb_dl")
    return png

HQ_MODE, FAST_MODE = "🌟 고품질 작성 (추천)", "⚡ 빠른 작성"
SKIP, OWN = "건너뛰기", "✏️ 직접 입력"


def _aligned_images(files, vision: bool) -> list:
    """사진 기록(P01…)과 같은 순서의 이미지 목록. 못 연 사진은 None"""
    if not vision:
        return []
    out = []
    for f in files:
        got = prepare_images([f], max_side=1024, quality=80)     # 분석용: 메뉴판 글자는 읽히고 전송량은 절반 이하
        out.append(got[0] if got else None)
    return out


def _cfg_ask(cfg):
    return lambda system, user, **kw: ask(cfg, system, user, **kw)


def _estimate_calls(n_photos: int, vision: bool) -> str:
    if vision and n_photos > 3:
        a = -(-n_photos // 4) + 1
        first = f"사진 분석 {a - 1}번(4장씩) + 기획 1번"
    else:
        a = 1
        first = "사진 분석·기획 1번" if (vision and n_photos) else "기획 1번"
    return f"AI 약 {a + 2}~{a + 3}번 ({first} · 원고 1번 · 편집 1~2번)"


def _interview_ui(cfg, demo, has_ai, inp_fn, hq: bool, vision: bool, records, images_fn, kw_ready: bool) -> list:
    """🙋 차별화 인터뷰 (0~3문항, 보기 + 직접 입력 + 건너뛰기) → 답변 목록 'Q. … / A. …'"""
    st.markdown("**🙋 AI 인터뷰** — 이 글을 다른 후기와 다르게 만들 질문만 0~3개 드려요. 모르면 건너뛰세요.")
    if st.button("질문 받기", disabled=not kw_ready):
        try:
            if demo or not has_ai:
                got = {"enough": False, "questions": [{"q": q, "options": [], "why": ""} for q in DEMO_QUESTIONS[:3]]}
            else:
                inp = inp_fn()
                analyses = None
                with st.spinner("메모·사진·상위 글을 보고 질문을 고르는 중..."):
                    if hq and vision and records:          # 고품질: 사진 분석을 먼저 (결과는 원고 만들 때 그대로 재사용)
                        from domain.pipeline import analyze_photos
                        analyses, _ = analyze_photos(_cfg_ask(cfg), records, images_fn(), True,
                                                     st.session_state.setdefault("_photo_ai_cache", {}), cfg.model)
                    got = smart_questions(_cfg_ask(cfg), inp, analyses)
            st.session_state["interview_qs"] = got["questions"]
            st.session_state["interview_enough"] = got.get("enough")
            for i in range(10):
                for k in (f"ans_{i}", f"ans_txt_{i}"):
                    st.session_state.pop(k, None)
        except Exception as e:
            st.error(f"질문 만들기 실패: {e}")
    qs = st.session_state.get("interview_qs", [])
    if st.session_state.get("interview_enough") and not qs:
        st.caption("✅ 재료가 충분해서 더 물어볼 게 없어요. 바로 원고를 만들어도 돼요.")
    answers = []
    for i, q in enumerate(qs):
        if isinstance(q, str):                                  # 예전 형식(문자열 질문)
            q = {"q": q, "options": [], "why": ""}
        if q.get("options"):
            pick = st.radio(q["q"], q["options"] + [OWN, SKIP], index=len(q["options"]) + 1, key=f"ans_{i}",
                            horizontal=True, help=q.get("why") or None)
            a = st.text_input("직접 입력", key=f"ans_txt_{i}", label_visibility="collapsed",
                              placeholder="직접 답 쓰기") if pick == OWN else ("" if pick == SKIP else pick)
        else:
            a = st.text_input(q["q"], key=f"ans_txt_{i}", placeholder="모르면 비워두기 (건너뛰기)", help=q.get("why") or None)
        if a and a.strip():
            answers.append(f"Q. {q['q']}\nA. {a.strip()}")
    if qs:
        st.caption("답하지 않은 질문의 내용은 원고에 경험으로 쓰지 않아요.")
    return answers


def _show_pipeline(post: dict):
    """고품질 작성 결과: 단계별 비용 · 글 기획 · 사진 분석 · 확인 후보"""
    pipe, pp = post.get("_pipeline"), post.get("_photo_plan")
    if pipe:
        t = pipe["total"]
        st.caption(f"🧭 {pipe['mode']} 작성 · AI {t['calls']}번 · {t['seconds']}초"
                   + (f" · 토큰 입력 {t['tokens_in']:,} / 출력 {t['tokens_out']:,}" if t.get("tokens_in") else "")
                   + (f" · 사진 {t['images']}장 전송" if t.get("images") else ""))
    if not pp:
        return
    plan, rep = pp["plan"], pp["report"]
    with st.expander(f"🧭 글 기획 — 관점: {plan.get('angle')} · 섹션 {len(plan.get('sections', []))}개"):
        if plan.get("_fallback"):
            st.warning("AI 기획 응답을 읽지 못해 사진 순서대로 기본 구성을 썼어요.")
        st.markdown(f"**핵심 소재** {plan.get('core', '-')}  \n**도입** {plan.get('intro', '-')}  \n**마무리** {plan.get('ending', '-')}")
        files = pp.get("files") or {}
        for i, sec in enumerate(plan.get("sections", []), 1):
            st.markdown(f"{i}. **{sec['title']}** · {LAYOUT_LABEL.get(sec['layout'], sec['layout'])}"
                        + (" · " + ", ".join(f"{p} {files.get(p, '')}".strip() for p in sec["photos"]) if sec["photos"] else ""))
        if plan.get("experiences"):
            st.markdown("**근거 있는 경험**  \n" + "  \n".join(
                f"· {e.get('fact', '')} `{e.get('source', '')}`" if isinstance(e, dict) else f"· {e}" for e in plan["experiences"]))
        f = plan.get("facts") or {}
        if f.get("ordered") or f.get("menu_board"):
            st.caption("먹은 메뉴: " + (", ".join(x.get("menu", "") for x in f.get("ordered", []) if isinstance(x, dict)) or "-")
                       + " · 메뉴판에만 있음: " + (", ".join(x.get("menu", "") for x in f.get("menu_board", []) if isinstance(x, dict)) or "-"))
        fixes = []
        if rep.get("missing"):
            fixes.append(f"기획에서 빠진 사진 {len(rep['missing'])}장을 비슷한 섹션에 넣었어요")
        if rep.get("duplicate"):
            fixes.append(f"두 번 배정된 사진 {len(rep['duplicate'])}장을 한 번으로")
        if rep.get("split"):
            fixes.append(f"사진이 4장 이상 몰린 섹션 {rep['split']}곳을 나눴어요")
        if fixes:
            st.caption("🔧 " + " · ".join(fixes))
        if plan.get("excluded"):
            st.caption("💡 빼도 될 것 같은 사진(직접 고른 사진이라 원고에는 남겨 뒀어요): "
                       + ", ".join(f"{e['file']}({e['reason']})" for e in plan["excluded"]))
    an = pp.get("analyses") or {}
    if an:
        with st.expander(f"🔍 사진 분석 {len(an)}장"
                         + (f" · 캐시 재사용 {pp['info'].get('cached')}장" if (pp.get("info") or {}).get("cached") else "")):
            rows = []
            for pid, a in sorted(an.items()):
                rows.append({"사진": f"{pid} {(pp.get('files') or {}).get(pid, '')}".strip(), "상태": a.get("status", "분석됨"), "종류": a.get("type", ""), "메뉴": a.get("menu", ""),
                             "읽은 글자": a.get("text", ""), "보이는 것": a.get("visible", ""),
                             "확신": a.get("confidence", "")})
            st.dataframe(rows, hide_index=True, width="stretch")
            st.caption("사진에서는 '보이는 것'만 뽑아요. 맛·향·직원·웨이팅은 사진으로 알 수 없어서 메모·인터뷰에 있을 때만 써요.")
    if post.get("확인후보") and post["확인후보"].strip() not in ("없음", "- 없음"):
        with st.expander("🙋 확인이 필요한 내용 (본문에는 넣지 않았어요)", expanded=True):
            st.markdown(post["확인후보"])
            st.caption("실제로 그랬다면 '본문 직접 고치기'에서 내 말로 넣어 주세요. 확인 안 된 감상은 넣지 않는 게 안전해요.")


def _compare_panel(cfg, post, pkw, kw, sub_kws, post_type, info, full_memo, photos, style, guide, photo_names,
                   photo_notes, images, lo, hi, evidence):
    """🧪 같은 입력으로 v2.1 방식 원고를 만들어 v3.0 원고와 지표 비교"""
    with st.expander("🧪 v2.1 vs v3.0 비교 (같은 사진·메모)"):
        st.caption("같은 입력으로 v2.1 방식(고정 순서·사진마다 설명) 원고를 1번 더 만들어 규칙 지표로 나란히 비교해요. AI 1번 더 써요.")
        if st.button("v2.1 방식으로도 써 보기", key="cmp_run", disabled=not cfg.ai_ready):
            with st.spinner("v2.1 방식 원고를 쓰는 중..."):
                try:
                    up = build_user_prompt(kw, sub_kws, post_type, info, full_memo, photos, _competitors(kw, cfg),
                                           style, guide, photo_names, can_see_photos=bool(images), photo_notes=photo_notes)
                    system = REVIEW_PROMPT_V21.replace("{lo}", f"{lo:,}").replace("{hi}", f"{hi:,}")
                    st.session_state["cmp_v21"] = {"post": write_post(cfg, up, system, kw, temperature=0.5, images=images),
                                                   "for": post.get("_ai_original", "")[:200]}
                except Exception as e:
                    st.error(f"v2.1 원고 생성 실패: {e}")
        old = st.session_state.get("cmp_v21")
        if not old:
            return
        if old["for"] != post.get("_ai_original", "")[:200]:
            st.caption("지금 원고와 다른 입력으로 만든 비교본이에요. 다시 눌러 주세요.")
            return
        intros, closings = recent_openings(recent_bodies(exclude=post["본문"], same_as=post))
        ctx = {"evidence": evidence, "memo": full_memo, "info": info, "photo_names": photo_names,
               "recent_intros": intros, "recent_closings": closings, "profile": current_profile(cfg)}
        st.dataframe(compare_versions(old["post"], post, pkw, ctx), hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**v2.1**")
            st.code(old["post"]["본문"], language=None, wrap_lines=True)
        with c2:
            st.markdown("**v3.0 (지금 원고)**")
            st.code(post["본문"], language=None, wrap_lines=True)


def render(cfg):
    demo, has_ai, has_naver = cfg.demo, cfg.has_ai, cfg.has_naver
    provider, nv_id, nv_sec, nv_kind = cfg.provider, cfg.nv_id, cfg.nv_sec, cfg.nv_kind
    # 지역 검색에서 고른 가게 정보를 입력칸에 반영 (위젯을 그리기 전에 적용해야 해요)
    if st.session_state.get("_pending_shop"):
        st.session_state.update(st.session_state.pop("_pending_shop"))

    left, right = st.columns([1, 1.3])
    with left:
        kw = st.text_input("메인 키워드", st.session_state.get("main_kw", ""), placeholder="예: 성수 방어회")
        sub_kws = st.session_state.get("sub_kws", [])
        if sub_kws:
            st.caption("보조 키워드: " + ", ".join(sub_kws))
        t1, t2 = st.columns(2)
        with t1:
            post_type = st.selectbox("글 유형", list(POST_TYPES.keys()))
        with t2:
            target_label = st.selectbox("분량 (공백 제외)", list(REVIEW_TARGETS.keys()), index=1)
        lo, hi = REVIEW_TARGETS[target_label]

        # ── 사진 → 사진 보드 (유사컷 묶기 · 추천 컷 · 메모 · 대표 썸네일 · 보정 · 콜라주) ──
        uploads = st.file_uploader("📷 이번에 찍은 사진 (여러 장, 메뉴판·영수증 사진도 좋아요 · 아이폰 HEIC 가능)",
                                   type=PHOTO_TYPES, accept_multiple_files=True, key="photo_up")
        board = photo_board(uploads, sort_by_time=st.session_state.get("sort_shot", True))
        all_photos = board["all"]                     # 콜라주 포함 전체 (ZIP에는 전부, 안 쓴 사진은 99_후보)
        files = board["selected"]                     # 원고·AI에 쓰는 사진
        if all_photos:
            st.toggle("📅 촬영 시각순으로 정렬", value=True, key="sort_shot",
                      help="사진 속 촬영 시각(EXIF) 순서대로 원고 흐름을 잡아요. 시각이 없는 사진은 맨 뒤로 가요.")
            if board["no_time"]:
                st.caption(f"촬영 시각이 없는 사진 {board['no_time']}장은 올린 순서대로 맨 뒤에 뒀어요 "
                           "(캡처·편집본은 시각이 지워져 있어요).")
        photo_notes = board["notes"]
        if len(files) > BODY_MAX:                    # 너무 많으면 본문용만 골라요 (나머지는 ZIP 99_후보)
            keep_all = st.toggle(f"고른 사진 {len(files)}장 모두 본문에 넣기", value=False, key="keep_all_photos",
                                 help=f"네이버 맛집 후기는 보통 15~30장이에요. 끄면 메모 단 사진은 꼭 넣고, 나머지는 촬영 순서에서 "
                                      f"고르게 {BODY_MAX}장을 골라요. 사진이 많을수록 글이 사진 나열처럼 보이고 AI 시간도 길어져요.")
            if not keep_all:
                body_files = pick_for_body(files, photo_notes, BODY_MAX)
                st.caption(f"📷 본문에는 {len(body_files)}장만 써요(메모 단 사진 우선, 촬영 순서에서 고르게). "
                           f"나머지 {len(files) - len(body_files)}장은 ZIP의 99_후보로 들어가요. "
                           "꼭 넣고 싶은 사진엔 보드에서 메모를 달아 주세요.")
                files = body_files
        photo_names = [f.name for f in files]
        records = photo_records(files, photo_notes, board.get("meta"))
        if all_photos:
            st.caption(f"원고에 쓸 사진 {len(files)}장 · " + ("Gemini·Claude는 사진을 직접 보고 써요 (메뉴판 가격도 읽어요)."
                                                        if provider != "Groq" else
                                                        "Groq는 사진을 볼 수 없어서 파일명·메모 순서대로 자리만 잡아요."))
            photos = len(files)
        else:
            photos = st.slider("사진 없이 쓸 때: 올릴 사진 장수", 5, 30, 12)

        # ── 영수증·메뉴판에서 가게 정보 뽑기 ──
        if all_photos:
            do_receipt = st.button("🧾 영수증·메뉴판에서 가게 정보 채우기", width="stretch", key="receipt_btn",
                                   disabled=not (cfg.can_see_photos or demo),
                                   help="사진 중 영수증·메뉴판·간판을 AI가 읽어 가게 이름, 먹은 메뉴와 가격, 총액을 채워요. "
                                        "이미 적어 둔 칸은 덮어쓰지 않아요.")
            if not cfg.can_see_photos:
                st.caption("Groq는 사진을 못 읽어요. 영수증 읽기는 Gemini를 고르세요.")
            if do_receipt:
                try:
                    if demo or not has_ai:
                        info = {"가게이름": "데모돈까스 공릉점", "먹은메뉴": [{"이름": "등심돈까스", "가격": "12,000원", "수량": 2},
                                                                    {"이름": "치즈돈까스", "가격": "13,500원", "수량": 1}],
                                "총결제금액": "37,500원", "근거사진": [all_photos[0].name]}
                    else:
                        with st.spinner("사진 속 영수증·메뉴판을 읽는 중..."):
                            info = extract_receipt(cfg, prepare_images(all_photos))
                    cur = {k: st.session_state.get(k, "") for k in ("f_shop", "f_menu", "f_addr", "f_tel", "f_hours")}
                    fields = receipt_to_fields(info, cur)
                    st.session_state["_receipt_info"] = info
                    receipt_shots = [n for n in (info.get("근거사진") or []) if n in {f.name for f in all_photos}]
                    if receipt_shots:                 # 영수증 사진은 발행할 때 아래 결제정보를 가려 둬요
                        queue_board_changes({n: {"blur": True} for n in receipt_shots})
                    if fields or receipt_shots:
                        if fields:
                            st.session_state["_pending_shop"] = fields
                        st.rerun()
                    else:
                        st.info("영수증·메뉴판 글자를 찾지 못했어요. 글자가 잘 보이게 찍은 사진을 함께 올려 주세요.")
                except Exception as e:
                    st.error(f"영수증 읽기 실패: {e}")
            rinfo = st.session_state.get("_receipt_info")
            if rinfo:
                menu_n = len(rinfo.get("먹은메뉴") or [])
                st.caption(f"🧾 읽은 내용: {rinfo.get('가게이름') or '가게 이름 없음'} · 메뉴 {menu_n}개 · "
                           f"총 {rinfo.get('총결제금액') or '-'} · 근거 사진: {', '.join(rinfo.get('근거사진') or []) or '-'} "
                           "— 잘못 읽은 곳은 아래 칸에서 고쳐 주세요.")

        # ── 가게 정보 + 지역 검색 자동 채우기 ──
        st.markdown("**가게 정보** — 아는 것만 적으세요.")
        s1, s2 = st.columns([3, 2])
        with s1:
            shop = st.text_input("가게 이름", key="f_shop")
        with s2:
            st.write("")
            find_shop = st.button("📍 자동 채우기", width="stretch", disabled=not (shop and has_naver and not demo),
                                  help="네이버 지역 검색으로 주소·카테고리를 채워요. (전화번호는 네이버가 제공하지 않아요)")
        if find_shop:
            try:
                st.session_state["_shop_results"] = naver_local(shop, nv_id, nv_sec, nv_kind)
                if not st.session_state["_shop_results"]:
                    st.info("검색 결과가 없어요. 지역명을 붙여 보세요 (예: 노량진 노량수산).")
            except requests.HTTPError as e:
                st.error(f"지역 검색 실패: {e.response.status_code} — API HUB Application에 '지역 검색'을 추가했는지 확인하세요.")
            except Exception as e:
                st.error(f"지역 검색 실패: {e}")
        results = st.session_state.get("_shop_results") or []
        if results:
            labels = [f"{r['이름']} · {r['도로명주소'] or r['지번주소']}" for r in results]
            pick_i = st.selectbox("어느 가게인가요?", range(len(results)), format_func=lambda i: labels[i])
            if st.button("이 가게로 채우기"):
                r = results[pick_i]
                st.session_state["_pending_shop"] = {
                    "f_shop": r["이름"], "f_addr": r["도로명주소"] or r["지번주소"],
                    "f_cat": r["카테고리"], "f_tel": r["전화"] or st.session_state.get("f_tel", "")}
                st.session_state["_shop_results"] = []
                st.rerun()
        i1, i2 = st.columns(2)
        with i1:
            addr = st.text_input("주소 / 가는 법", key="f_addr")
            cat = st.text_input("카테고리", key="f_cat")
            hours = st.text_input("영업시간 / 브레이크", key="f_hours")
        with i2:
            tel = st.text_input("전화번호", key="f_tel")
            menu = st.text_input("먹은 메뉴 + 가격", key="f_menu")
            park = st.text_input("주차 / 웨이팅", key="f_park")
        who = st.text_input("누구랑 / 방문 목적", key="f_who", placeholder="예: 남편이랑 연말 데이트")
        memo = st.text_area(
            "📝 내 경험 메모 (가장 중요!)", height=140,
            placeholder="생각나는 대로 막 적어도 돼요.\n예) 방어 두께 엄청 두꺼움. 대방어 2kg 8만원. 기름진데 안 느끼함. "
                        "7시 도착했는데 20분 웨이팅. 매운탕은 좀 짰음. 와인 가져감",
        )

        # 상위 노출 글은 버튼을 누르거나 인터뷰·원고를 만들 때만 불러와요 (키워드를 칠 때마다 API를 부르지 않게)
        competitors = _competitors(kw, cfg)
        if kw and has_naver and not demo and not competitors:
            if st.button(f"👀 '{kw}' 상위 노출 글 10개 미리 보기", key="load_comp",
                         help="안 눌러도 인터뷰·원고 만들기 때 자동으로 불러와요."):
                competitors = _competitors(kw, cfg, fetch=True)

        # ── 작성 방식 + 인터뷰 ──
        mode = st.radio("작성 방식", [HQ_MODE, FAST_MODE], horizontal=True, key="write_mode",
                        help="고품질: 사진 분석·글 기획 → 원고 → 사람처럼 편집 (AI 여러 번). 빠른: 원고 1번 (v2.1 방식).")
        hq = mode == HQ_MODE
        vision = cfg.can_see_photos
        st.caption(_estimate_calls(len(files), vision) if hq else "AI 1번 (원고만)")
        if hq and files and not vision:
            st.caption("⚠️ 지금 모델은 사진을 볼 수 없어요. 사진 내용은 분석하지 않고 파일명·메모로만 기획해요.")
        info_now = lambda: {"가게 이름": st.session_state.get("f_shop", ""), "주소/가는 법": st.session_state.get("f_addr", ""),
                            "카테고리": st.session_state.get("f_cat", ""), "영업시간": st.session_state.get("f_hours", ""),
                            "메뉴/가격": st.session_state.get("f_menu", ""), "주차/웨이팅": st.session_state.get("f_park", ""),
                            "동행/목적": st.session_state.get("f_who", "")}
        inp_for_q = lambda: {"kw": kw, "post_type": post_type, "info": info_now(), "memo": memo, "records": records,
                             "competitors": _competitors(kw, cfg, fetch=bool(kw))}
        answers = _interview_ui(cfg, demo, has_ai, inp_for_q, hq, vision, records,
                                lambda: _aligned_images(files, vision), bool(kw))

        use_my_style = st.toggle("✍️ 내 블로그 말투로 쓰기", value=True, key="use_style")
        style, guide = "", ""
        if use_my_style:
            base_guide, style_src = current_style(cfg)
            guide = base_guide
            with st.expander("말투 규칙 보기 / 이번 글만 고치기"):
                st.caption(style_src)
                guide = st.text_area("말투 규칙 (추상적인 톤 규칙만 · 예시 문장은 넣지 마세요)", base_guide, height=200,
                                     key=f"guide_{hashlib.md5(base_guide.encode()).hexdigest()[:8]}")
                st.caption("예전 글 원문은 AI에게 보내지 않아요. 원고가 예전 글과 겹치는지 검사하는 데만 써요.")

        if competitors:
            with st.expander(f"👀 지금 '{kw}' 상위 노출 글 {len(competitors)}개 (요약 포함)"):
                for c in competitors:
                    st.markdown(f"- [{c['title']}]({c['link']}) `{c['date']}`  \n  {c.get('desc', '')[:120]}")

        sponsor_on = st.toggle("🎁 체험단 원고", value=False, help="업체 가이드를 붙여넣으면 조건을 지켰는지 자동으로 체크해요.")
        sponsor_rules = {}
        if sponsor_on:
            sguide = st.text_area("업체 가이드 붙여넣기", height=130, key="sponsor_guide",
                                  placeholder="예) 필수 키워드: 공릉역 돈까스, 공릉 맛집 / 지도 첨부 / 사진 15장 이상 / 링크: https://...")
            if st.button("📋 가이드에서 조건 뽑기", disabled=not sguide.strip()):
                if demo or not has_ai:
                    st.session_state["sponsor_rules"] = {
                        "필수키워드": [kw] if kw else [], "최소사진": 15, "플랫폼": "데모 체험단",
                        "방문기한": (date.today() + timedelta(days=3)).isoformat(),
                        "포스팅마감": (date.today() + timedelta(days=10)).isoformat(), "제공가치": 35000}
                else:
                    with st.spinner("가이드를 읽는 중..."):
                        try:
                            st.session_state["sponsor_rules"] = extract_sponsor_rules(cfg, sguide)
                        except Exception as e:
                            st.error(f"조건 뽑기 실패: {e}")
                _apply_rules_to_widgets(st.session_state.get("sponsor_rules") or {})
                st.rerun()
            r0 = st.session_state.get("sponsor_rules", {})
            c1, c2 = st.columns(2)
            with c1:
                sk = st.text_input("필수 키워드 (쉼표)", key="sp_kw")
                sl = st.text_input("필수 링크 (쉼표)", key="sp_link")
                sph = st.text_input("필수 문구 (쉼표)", key="sp_phrase")
            with c2:
                sb = st.text_input("금지 표현 (쉼표)", key="sp_ban")
                smp = st.number_input("최소 사진 수", 0, 50, key="sp_photo")
                smc = st.number_input("최소 글자수", 0, 5000, step=100, key="sp_chars")
            disclosure = st.text_input("대가 표시 문구 (글 첫 부분에 넣어요)", DISCLOSURE, key="sp_disc")
            crm = _crm_fields()
            split = lambda t: [x.strip() for x in t.split(",") if x.strip()]
            sponsor_rules = {"필수키워드": split(sk), "필수링크": split(sl), "필수문구": split(sph),
                             "금지표현": split(sb), "최소사진": smp or None, "최소글자": smc or None,
                             "기타": r0.get("기타") or [], "대가표시": disclosure, "crm": crm}
            st.caption("공정위 추천·보증 심사지침에 따라 대가를 받은 글은 그 사실을 눈에 잘 띄게 밝혀야 해요.")
        st.session_state["_sponsor_active"] = sponsor_rules if sponsor_on else None

        gen = st.button("🪄 원고 만들기", type="primary", width="stretch", disabled=not kw)

    with right:
        full_memo = memo.strip() + ("\n\n" + "\n".join(answers) if answers else "")
        info = {"가게 이름": shop, "주소/가는 법": addr, "카테고리": cat, "전화번호": tel,
                "영업시간": hours, "메뉴/가격": menu, "주차/웨이팅": park, "동행/목적": who}
        evidence = ("[가게 정보]\n" + "\n".join(f"{k}: {v}" for k, v in info.items() if v.strip()) +
                    f"\n\n[메모와 인터뷰]\n{full_memo or '(없음)'}" +
                    ("\n\n[사진 파일명 - 1줄 메모]\n" + "\n".join(
                        f"[{n} - {photo_notes[n]}]" if photo_notes.get(n) else f"[{n}]" for n in photo_names)
                     if photo_names else ""))
        # 빠른 작성: 사진은 최대 12장만 직접 보여줘요(고르게). 나머지는 파일명·메모로 자리만 — 한 번에 너무 많이 보내면 시간 초과
        images = prepare_images(sample_evenly(files, 12), max_side=1280, quality=82) if (files and provider != "Groq") else None
        if gen:
            if body_len(full_memo) < 60 and not files and not demo:
                st.info("재료가 적어서 글이 짧게 나올 수 있어요. 인터뷰에 답하거나 사진을 올리면 좋아져요.")
            with st.spinner("원고 쓰는 중..."):
                try:
                    if demo or not has_ai:
                        if not demo:
                            st.warning("AI 키가 없어서 예시 원고를 보여드려요.")
                        commit_post("post", parse_post(demo_post(kw)), kw)
                    elif hq:
                        sp = st.session_state.get("_sponsor_active")
                        st.session_state["review_evidence_sp"] = f"\n\n[체험단 필수 문구]\n{sp['대가표시']}" if sp else ""
                        intros, closings = recent_openings(recent_bodies())
                        inp = {"kw": kw, "sub_kws": sub_kws, "post_type": post_type, "info": info, "memo": memo.strip(),
                               "answers": "\n".join(answers), "records": records,
                               "images": _aligned_images(files, vision), "vision": vision and bool(files),
                               "model": cfg.model, "style": guide, "competitors": _competitors(kw, cfg, fetch=True),
                               "sponsor": {k: v for k, v in (sp or {}).items() if k != "crm"} or None,
                               "lo": lo, "hi": hi, "recent_intros": intros, "recent_closings": closings}
                        h = input_hash(inp)
                        state = st.session_state.get("pipe_state")
                        if not state or state.get("hash") != h:
                            state = new_state(h)
                        st.session_state["pipe_state"] = state
                        ev = evidence + st.session_state["review_evidence_sp"]
                        edit_fn = lambda p: polish_post(cfg, p, ev, kw, None, mode="review", style=guide,
                                                        must=sponsor_must(), recent_intros=intros, recent_closings=closings)
                        with st.status("고품질 원고를 만드는 중...", expanded=True) as box:
                            done = [STAGES.index(x) for x in STAGES if x[0] in state["stages"]]
                            for i, (key, label) in enumerate(STAGES):
                                if key in state["stages"]:
                                    st.write(f"✅ {label} (이전 결과 사용)")

                            def note(key, label):
                                st.write(f"⏳ {label}...")
                            try:
                                post_hq = run_hq(_cfg_ask(cfg), inp, state, edit_fn=edit_fn,
                                                 cache=st.session_state.setdefault("_photo_ai_cache", {}), notify=note)
                                box.update(label="고품질 원고 완성", state="complete", expanded=False)
                            except StageError as se:
                                box.update(label=f"{STAGES[[k for k, _ in STAGES].index(se.stage)][1]} 단계에서 멈췄어요",
                                           state="error")
                                raise
                            del done
                        st.session_state["last_prompt"] = state["stages"]["write"]["prompt"]
                        st.session_state["last_system"] = state["stages"]["write"]["system"]
                        commit_post("post", post_hq, kw)
                    else:
                        up = build_user_prompt(kw, sub_kws, post_type, info, full_memo, photos,
                                               _competitors(kw, cfg, fetch=True),
                                               style, guide, photo_names, can_see_photos=bool(images),
                                               photo_notes=photo_notes)
                        sp = st.session_state.get("_sponsor_active")
                        if sp:
                            up += sponsor_text(sp)
                            evidence_sp = f"\n\n[체험단 필수 문구]\n{sp['대가표시']}"
                        else:
                            evidence_sp = ""
                        st.session_state["review_evidence_sp"] = evidence_sp
                        system = REVIEW_PROMPT.replace("{lo}", f"{lo:,}").replace("{hi}", f"{hi:,}")
                        st.session_state["last_prompt"] = up
                        st.session_state["last_system"] = system
                        fast = write_post(cfg, up, system, kw, temperature=0.5, images=images)
                        m = fast.get("_meta", {})
                        fast["_pipeline"] = {"mode": "빠른", "stages": [], "failed": None,
                                             "total": {"calls": 1, "seconds": m.get("seconds", 0),
                                                       "tokens_in": (m.get("usage") or {}).get("in", 0),
                                                       "tokens_out": (m.get("usage") or {}).get("out", 0),
                                                       "images": m.get("images_sent", 0)}}
                        commit_post("post", fast, kw)
                    st.session_state["post_photos"] = photos
                except StageError as e:
                    done = [lab for k, lab in STAGES if k in (st.session_state.get("pipe_state") or {}).get("stages", {})]
                    n_cached = len(st.session_state.get("_photo_ai_cache") or {})
                    timed_out = isinstance(e.cause, TimeoutError) or "시간 초과" in str(e.cause)
                    st.error(f"원고 생성 실패 — {e}")
                    st.info(("AI 응답이 너무 오래 걸렸어요(서버가 붐비거나 사진이 많을 때). " if timed_out else "") +
                            ("끝난 단계: " + ", ".join(done) + ". " if done else "") +
                            (f"분석이 끝난 사진 {n_cached}장도 저장돼 있어요. " if n_cached else "") +
                            "입력을 바꾸지 않고 '🪄 원고 만들기'를 다시 누르면 이어서 해요. 입력한 내용은 그대로예요." +
                            (" 계속 시간이 초과되면 사이드바에서 더 가벼운 모델(flash-lite)을 고르거나 '⚡ 빠른 작성'을 써 보세요."
                             if timed_out else ""))
                except Exception as e:
                    st.error(f"원고 생성 실패: {e} — 입력한 내용은 그대로예요.")

        post = st.session_state.get("post")
        if post:
            pkw = st.session_state.get("post_kw", kw)
            show_meta(post)
            _show_pipeline(post)
            autosave_note()
            sp = st.session_state.get("_sponsor_active")
            sp_checks = sponsor_checks(post["본문"], post["제목목록"], sp, len(photo_names) or
                                       quality_check(post["본문"], pkw, 0)["사진 표시"]) if sp else None
            q = show_post(post, pkw, "review", st.session_state.get("post_photos", photos), lo, sp_checks)
            if photo_names:
                u = photo_usage(post["본문"], photo_names, [f.name for f in all_photos])
                msg = []
                if u["missing"]:
                    msg.append(f"고른 사진 중 본문에 없는 사진 {len(u['missing'])}장: {', '.join(u['missing'][:6])}")
                if u["duplicate"]:
                    msg.append(f"두 번 이상 들어간 사진: {', '.join(u['duplicate'])}")
                if u["unknown"]:
                    msg.append(f"올리지 않은 파일명: {', '.join(u['unknown'][:4])}")
                if msg:
                    st.warning("📷 사진 사용 확인 — " + " · ".join(msg))
                else:
                    st.caption(f"📷 고른 사진 {len(photo_names)}장이 본문에 한 번씩 모두 들어갔어요"
                               + (f" · 보드에서 뺀 사진 {len(u['unused_uploaded'])}장은 ZIP의 99_후보로 들어가요"
                                  if u["unused_uploaded"] else ""))
            lp = layout_problems(post["본문"], (post.get("_photo_plan") or {}).get("plan"), lo)
            if lp:
                st.warning("🧩 **배치 확인**\n\n" + "\n".join(f"- {x}" for x in lp))
                if st.button("🧩 배치 다시 짜기 (AI 1번)", key="fix_layout", disabled=not cfg.ai_ready,
                             help="섹션마다 소제목, 사진 1~3장씩, 묶음마다 글 1~3문장으로 다시 짜요. 사진·가격·체험단 문구는 그대로."):
                    with st.spinner("배치를 다시 짜는 중..."):
                        try:
                            pp_ = post.get("_photo_plan") or {}
                            ptxt = plan_text(pp_["plan"], records) if pp_.get("plan") else ""
                            ctx_txt = (f"[근거 자료]\n{evidence}" + st.session_state.get("review_evidence_sp", ""))
                            commit_post("post", fix_layout(cfg, post, lp, ctx_txt, ptxt), pkw, "배치 다시 짜기")
                            st.rerun()
                        except Exception as e:
                            st.error(f"배치 다시 짜기 실패: {e}")
            score_up_tools("post", "last_prompt", "last_system", pkw, q,
                           max(8, min(st.session_state.get("post_photos", photos) or 8, 15)), False, images=images)
            show_polish_button("post", evidence + st.session_state.get("review_evidence_sp", ""), pkw, images)
            intros_q, closings_q = recent_openings(recent_bodies(exclude=post["본문"], same_as=post))
            quality_panel("post", pkw, {
                "evidence": evidence + st.session_state.get("review_evidence_sp", ""), "memo": full_memo, "info": info,
                "profile": current_profile(cfg), "style": guide, "competitors": _competitors(pkw, cfg),
                "photo_names": photo_names,
                "photo_usage": photo_usage(post["본문"], photo_names) if photo_names else None,
                "recent_intros": intros_q, "recent_closings": closings_q, "must": sponsor_must()}, commit_post)
            diff_panel("post")
            _compare_panel(cfg, post, pkw, kw, sub_kws, post_type, info, full_memo, photos, style, guide, photo_names,
                           photo_notes, images, lo, hi, evidence)
            related_links_box("post", pkw)

            with st.form("rewrite"):
                fb = st.text_input("🔁 이렇게 고쳐줘", placeholder="예: 도입부를 퇴근길 이야기로, 메뉴 설명 순서를 사진 순서대로")
                if st.form_submit_button("다시 쓰기") and fb.strip():
                    if demo or not has_ai or not st.session_state.get("last_prompt"):
                        st.warning("AI 키를 넣고 원고를 한 번 만든 뒤에 쓸 수 있어요.")
                    else:
                        with st.spinner("고쳐 쓰는 중..."):
                            try:
                                up = (st.session_state["last_prompt"] +
                                      f"\n\n[이전 원고]\n{post['본문']}\n\n[수정 요청]\n{fb}\n"
                                      "수정 요청을 반영해 같은 출력 형식으로 전체를 다시 써. 새 사실은 추가하지 마.")
                                commit_post("post", write_post(cfg, up, st.session_state["last_system"], pkw,
                                                               temperature=0.5, images=images), pkw, "다시 쓰기")
                                st.rerun()
                            except Exception as e:
                                st.error(f"다시 쓰기 실패: {e}")

            title_panel(post["제목목록"], pkw, "review")
            st.markdown("#### 본문")
            st.caption("복사 → 스마트에디터에 붙여넣기 → [📷 사진: 파일명] 자리에 그 사진 넣기 → [✍️] 빈칸 채우기")
            st.code(post["본문"], language=None, wrap_lines=True)
            st.markdown("#### 해시태그")
            st.code(post["해시태그"], language=None, wrap_lines=True)
            if post.get("차별화포인트"):
                with st.expander("💡 상위 글과 다른 점"):
                    st.markdown(post["차별화포인트"])
            thumb_png = review_thumbnail(post, pkw, board, cfg)
            sp_now = st.session_state.get("_sponsor_active")
            finishing_tools(post, pkw, "review", "방문 후기", all_photos,
                            {"sponsor": bool(sp_now), **((sp_now or {}).get("crm") or {})},
                            board={"tone": board["tone"], "blur": board["blur"],
                                   "extra": [("00_대표썸네일.png", thumb_png)] if thumb_png else []})
            if q["직접 채울 빈칸"]:
                with st.expander(f"✍️ 발행 전 채울 빈칸 {len(q['직접 채울 빈칸'])}곳"):
                    for i, b in enumerate(q["직접 채울 빈칸"]):
                        st.checkbox(b, key=f"blank_{i}")
            full = ("[제목 후보]\n" + "\n".join(post["제목목록"]) +
                    f"\n\n[본문]\n{post['본문']}\n\n[해시태그]\n{post['해시태그']}\n")
            st.download_button("⬇️ 원고 .txt 저장", full.encode("utf-8"),
                               f"{pkw.replace(' ', '_')}_{datetime.now():%m%d_%H%M}.txt")
        else:
            st.info("왼쪽에 키워드·사진·메모를 넣고 '원고 만들기'를 눌러주세요.")
