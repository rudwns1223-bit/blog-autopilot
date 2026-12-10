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
from domain.prompts import REVIEW_PROMPT, build_user_prompt
from domain.writer import extract_receipt, extract_sponsor_rules, interview_questions, receipt_to_fields, write_post
from services.media import PHOTO_TYPES, make_magazine_thumbnail, prepare_images, process_photo
from services.naver_api import blog_search, naver_local
from services.storage import load_data
from ui.photo_board import photo_board, queue_board_changes
from ui.components import (autosave_note, commit_post, current_style, finishing_tools, related_links_box,
                           score_up_tools, show_meta, show_polish_button, show_post, title_panel)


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
        photo_names = [f.name for f in files]
        photo_notes = board["notes"]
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

        # ── 인터뷰 ──
        st.markdown("**🙋 AI 인터뷰** — 한두 단어씩만 답해도 재료가 풍부해져요.")
        if st.button("질문 받기", disabled=not kw):
            try:
                if demo or not has_ai:
                    qs = DEMO_QUESTIONS
                else:
                    qs = interview_questions(cfg, kw, post_type, memo, _competitors(kw, cfg, fetch=True))
                st.session_state["interview_qs"] = qs
                for i in range(10):
                    st.session_state.pop(f"ans_{i}", None)
            except Exception as e:
                st.error(f"질문 만들기 실패: {e}")
        answers = []
        for i, q in enumerate(st.session_state.get("interview_qs", [])):
            a = st.text_input(q, key=f"ans_{i}", placeholder="모르면 비워두기")
            if a.strip():
                answers.append(f"Q. {q}\nA. {a.strip()}")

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
        images = prepare_images(files) if (files and provider != "Groq") else None
        if gen:
            if body_len(full_memo) < 60 and not files and not demo:
                st.info("재료가 적어서 글이 짧게 나올 수 있어요. 인터뷰에 답하거나 사진을 올리면 좋아져요.")
            with st.spinner("원고 쓰는 중..."):
                try:
                    if demo or not has_ai:
                        if not demo:
                            st.warning("AI 키가 없어서 예시 원고를 보여드려요.")
                        commit_post("post", parse_post(demo_post(kw)), kw)
                    else:
                        up = build_user_prompt(kw, sub_kws, post_type, info, full_memo, photos,
                                               _competitors(kw, cfg, fetch=True),
                                               style, guide, photo_names, can_see_photos=bool(images),
                                               photo_notes=photo_notes)
                        sp = st.session_state.get("_sponsor_active")
                        if sp:
                            up += ("\n\n[체험단 원고 조건 — 반드시 지킬 것]\n"
                                   f"- 글 첫 부분(인사 바로 다음)에 이 문구를 그대로 넣어라: {sp['대가표시']}\n"
                                   f"- 필수 키워드(제목·본문에 자연스럽게): {', '.join(sp['필수키워드']) or '없음'}\n"
                                   f"- 필수 링크(본문 끝 방문 정보에): {', '.join(sp['필수링크']) or '없음'}\n"
                                   f"- 필수 문구: {', '.join(sp['필수문구']) or '없음'}\n"
                                   f"- 금지 표현(절대 쓰지 마): {', '.join(sp['금지표현']) or '없음'}\n"
                                   f"- 기타: {', '.join(sp.get('기타') or []) or '없음'}\n"
                                   "- 체험단이어도 메모·사진에 없는 칭찬이나 과장은 쓰지 마.")
                            evidence_sp = f"\n\n[체험단 필수 문구]\n{sp['대가표시']}"
                        else:
                            evidence_sp = ""
                        st.session_state["review_evidence_sp"] = evidence_sp
                        system = REVIEW_PROMPT.replace("{lo}", f"{lo:,}").replace("{hi}", f"{hi:,}")
                        st.session_state["last_prompt"] = up
                        st.session_state["last_system"] = system
                        commit_post("post", write_post(cfg, up, system, kw, temperature=0.5, images=images), kw)
                    st.session_state["post_photos"] = photos
                except Exception as e:
                    st.error(f"원고 생성 실패: {e}")

        post = st.session_state.get("post")
        if post:
            pkw = st.session_state.get("post_kw", kw)
            show_meta(post)
            autosave_note()
            sp = st.session_state.get("_sponsor_active")
            sp_checks = sponsor_checks(post["본문"], post["제목목록"], sp, len(photo_names) or
                                       quality_check(post["본문"], pkw, 0)["사진 표시"]) if sp else None
            q = show_post(post, pkw, "review", st.session_state.get("post_photos", photos), lo, sp_checks)
            score_up_tools("post", "last_prompt", "last_system", pkw, q,
                           max(8, min(st.session_state.get("post_photos", photos) or 8, 15)), False, images=images)
            show_polish_button("post", evidence + st.session_state.get("review_evidence_sp", ""), pkw, images)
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
