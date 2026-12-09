"""
ui/tab_info.py — 📚 3. 정보성 글
가격·예약·지역 모음 글: 네이버 자료/Google 검색 → 원고 → 숫자 자동 확인 → 매거진 썸네일·카드·무드 사진
"""
from datetime import date, datetime

import pandas as pd
import requests
import streamlit as st

from config import IMAGE_NEG, INFO_TYPES
from domain.demo import DEMO_SOURCES, demo_info_post
from domain.parser import extract_tables, parse_image_plan, parse_post, section_cards, strip_cites
from domain.prompts import INFO_PROMPT
from domain.writer import section_image_prompts, write_post
from services.llm import generate_ai_image
from services.media import cards_zip, make_card, make_magazine_thumbnail, safe_name
from services.naver_api import naver_sources
from ui.components import (autosave_note, commit_post, current_style, finishing_tools, font_notice,
                           related_links_box, score_up_tools, show_meta, show_polish_button, show_post)


def render(cfg):
    demo, has_ai, has_naver = cfg.demo, cfg.has_ai, cfg.has_naver
    provider, nv_id, nv_sec, nv_kind = cfg.provider, cfg.nv_id, cfg.nv_sec, cfg.nv_kind
    img_key, img_model = cfg.img_key, cfg.img_model
    st.caption("가격·예약·지역 맛집 모음처럼 사진 없이도 쓸 수 있는 글이에요. 애드포스트 체류시간에 유리하도록 "
               "핵심 요약 → 비교 정리 → 자주 묻는 질문 → 체크리스트 순서로 써요.")
    ileft, iright = st.columns([1, 1.3])
    with ileft:
        ikw = st.text_input("메인 키워드", st.session_state.get("main_kw", ""), key="info_kw",
                            placeholder="예: 크리스마스 케이크 예약")
        it1, it2 = st.columns(2)
        with it1:
            itype = st.selectbox("글 형식", list(INFO_TYPES.keys()))
        with it2:
            ilabel = st.selectbox("분량 (공백 제외)", ["1,800~2,300자", "2,300~2,800자", "2,800~3,300자"], index=1,
                                  key="info_len")
        ilo, ihi = {"1,800~2,300자": (1800, 2300), "2,300~2,800자": (2300, 2800),
                    "2,800~3,300자": (2800, 3300)}[ilabel]

        use_search = False
        if provider == "Gemini":
            use_search = st.toggle("🌐 실시간 Google 검색으로 최신 정보 반영", value=True,
                                   help="최신 가격·예약 일정을 Google 검색으로 확인해요. 무료 한도에서 막히면 자동으로 검색 없이 써요.")
        else:
            st.caption("🌐 실시간 Google 검색은 Gemini를 고르면 쓸 수 있어요. 지금은 아래 네이버 자료로 써요.")

        if st.button("🔎 네이버 자료 모으기 (최신 뉴스 10 + 블로그 10)", disabled=not ikw):
            try:
                if demo:
                    st.session_state["info_sources"] = DEMO_SOURCES
                elif has_naver:
                    got = naver_sources(ikw, nv_id, nv_sec, nv_kind)
                    warn = [g["_warning"] for g in got if "_warning" in g]
                    if warn:
                        st.warning(f"일부 자료를 못 가져왔어요 ({warn[0]}). 뉴스가 401이면 NAVER API HUB Application에 "
                                   "'뉴스 검색'을 추가해 주세요. 블로그 자료로는 계속 쓸 수 있어요.")
                    st.session_state["info_sources"] = [g for g in got if "_warning" not in g]
                else:
                    st.warning("네이버 검색 키가 없어서 자료를 모을 수 없어요.")
                for k in list(st.session_state.keys()):
                    if str(k).startswith("src_"):
                        del st.session_state[k]
            except requests.HTTPError as e:
                st.error(f"자료 모으기 실패: {e.response.status_code} {e.response.text[:200]}")
            except Exception as e:
                st.error(f"자료 모으기 실패: {e}")

        sources = st.session_state.get("info_sources", [])
        picked = []
        if sources:
            st.markdown(f"**쓸 자료 고르기** — 상관없거나 오래된 건 체크를 빼세요 ({len(sources)}개)")
            with st.container(height=300):
                for i, src in enumerate(sources):
                    if st.checkbox(f"[{src['종류']}] {src['제목']} · {src['날짜']}", value=True, key=f"src_{i}"):
                        picked.append(src)
                    st.caption(src["요약"][:120])

        inotes = st.text_area("📝 내가 직접 조사한 내용 (가장 정확해요)", height=110, key="info_notes",
                              placeholder="공식 사이트·매장에 확인한 가격, 예약 기간 등")
        iexp = st.text_input("내 경험 한 줄 (있으면)", key="info_exp", placeholder="예) 작년 12월에 노량진에서 대방어 2kg 사봤어요")
        iuse_style = st.toggle("✍️ 내 블로그 말투로 쓰기", value=True, key="info_style",
                               help=current_style(cfg)[1])
        igen = st.button("🪄 정보성 원고 만들기", type="primary", width="stretch", disabled=not ikw)

    with iright:
        ievidence = "\n".join(f"[{n}] ({x['종류']}, {x['날짜']}) {x['제목']} — {x['요약']}" for n, x in enumerate(picked, 1))
        evidence_all = (f"[출처 자료]\n{ievidence or '(없음)'}\n\n[내 조사 메모]\n{inotes.strip() or '(없음)'}\n\n"
                        f"[내 경험]\n{iexp.strip() or '(없음)'}")
        if igen:
            if not picked and not inotes.strip() and not use_search and not demo:
                st.info("자료·메모·검색이 모두 없어서 숫자는 대부분 '최신 확인 필요'로 나와요.")
            with st.spinner("정보성 원고 쓰는 중..." + (" (Google 검색 포함)" if use_search else "")):
                try:
                    if demo or not has_ai:
                        if not demo:
                            st.warning("AI 키가 없어서 예시 원고를 보여드려요.")
                        commit_post("info_post", parse_post(demo_info_post(ikw)), ikw)
                    else:
                        guide_block = f"\n[말투 가이드]\n{current_style(cfg)[0]}\n" if iuse_style else ""
                        search_note = ("\n[Google 검색] 사용 가능 — 최신 가격·일정·주차 정보를 검색해서 확인하고 써.\n"
                                       if use_search else "")
                        up = (f"메인 키워드: {ikw}\n글 형식: {itype} — {INFO_TYPES[itype]}\n"
                              f"오늘 날짜: {date.today().isoformat()}\n{search_note}\n{evidence_all}\n{guide_block}\n"
                              "위 규칙대로 정보 정리 원고를 써줘.")
                        isystem = (INFO_PROMPT.replace("{lo}", f"{ilo:,}").replace("{hi}", f"{ihi:,}")
                                   .replace("{today}", f"{date.today().month}월 {date.today().day}일"))
                        st.session_state["info_prompt"] = up
                        st.session_state["info_system"] = isystem
                        st.session_state["info_search"] = use_search
                        commit_post("info_post", write_post(cfg, up, isystem, ikw, temperature=0.4, search=use_search),
                                    ikw)
                except Exception as e:
                    st.error(f"원고 생성 실패: {e}")

        ipost = st.session_state.get("info_post")
        if ipost:
            pkw = st.session_state.get("info_post_kw", ikw)
            show_meta(ipost)
            autosave_note()
            iq = show_post(ipost, pkw, "info", 6, ilo, info_mode=True)
            score_up_tools("info_post", "info_prompt", "info_system", pkw, iq, 6, True, search_key="info_search")
            grounding = (ipost.get("_meta") or {}).get("sources") or []
            show_polish_button("info_post", evidence_all + (
                "\n\n[Google 검색 출처]\n" + "\n".join(f"- {g['title']} {g['uri']}" for g in grounding)
                if grounding else ""), pkw)
            related_links_box("info_post", pkw)

            with st.form("info_rewrite"):
                ifb = st.text_input("🔁 이렇게 고쳐줘", placeholder="예: 비교 정리를 가격 낮은 순으로, Q&A에 주차 질문 추가")
                if st.form_submit_button("다시 쓰기") and ifb.strip():
                    if demo or not has_ai or not st.session_state.get("info_prompt"):
                        st.warning("AI 키를 넣고 원고를 한 번 만든 뒤에 쓸 수 있어요.")
                    else:
                        with st.spinner("고쳐 쓰는 중..."):
                            try:
                                up = (st.session_state["info_prompt"] +
                                      f"\n\n[이전 원고]\n{ipost['본문']}\n\n[수정 요청]\n{ifb}\n"
                                      "수정 요청을 반영해 같은 출력 형식으로 전체를 다시 써.")
                                commit_post("info_post", write_post(
                                    cfg, up, st.session_state["info_system"], pkw, temperature=0.4,
                                    search=st.session_state.get("info_search", False)), pkw, "다시 쓰기")
                                st.rerun()
                            except Exception as e:
                                st.error(f"다시 쓰기 실패: {e}")

            st.markdown("#### 제목 후보")
            for t in ipost["제목목록"][:5]:
                st.code(t, language=None)
            st.markdown("#### 본문")
            st.caption("복사 → 스마트에디터에 붙여넣기 → [✍️] 빈칸 확인 → [🖼️] 자리에 아래 이미지 카드 넣기 → [1] 같은 번호는 지우기")
            st.code(ipost["본문"], language=None, wrap_lines=True)

            tables = extract_tables(ipost["본문"])
            if tables:
                st.markdown("#### 표 미리보기")
                for tb in tables:
                    st.markdown(tb)

            st.markdown("#### 🖼️ 대표 썸네일 · 이미지")
            font_notice()
            plan_rows = parse_image_plan(ipost.get("이미지기획", ""))
            mood_prompts = [r["prompt"] for r in plan_rows if r["prompt"]]
            footer = f"{cfg.blog_id or 'noori_world'} · {date.today():%Y.%m.%d} 기준"
            title0 = (ipost["제목목록"] or [pkw])[0]

            # ① 매거진 썸네일
            th1, th2 = st.columns([1, 1.15])
            with th2:
                thumb_title = st.text_input("썸네일 제목 (3줄 이내)", title0, key="thumb_title")
                thumb_badge = st.text_input("상단 배지", f"{date.today():%Y.%m} · {itype.split('·')[0]}", key="thumb_badge")
                bg_file = st.file_uploader("배경 사진 올리기 (직접 찍은 사진이 가장 좋아요)",
                                           type=["jpg", "jpeg", "png", "webp"], key="thumb_bg")
                bg_prompt = st.text_area("AI 배경 프롬프트 (영문)", mood_prompts[0] if mood_prompts else
                                         f"Cozy editorial food photography for a Korean lifestyle blog about {pkw}, "
                                         "warm soft window light, shallow depth of field, festive mood",
                                         height=90, key="thumb_prompt")
                if st.button("🎨 AI 감성 배경 사진 생성", width="stretch", key="gen_bg"):
                    with st.spinner("배경 사진 만드는 중... (최대 1분)"):
                        img_bytes, msg = generate_ai_image(bg_prompt, img_key, img_model)
                    st.session_state["thumb_bg_ai"] = img_bytes
                    (st.success if img_bytes else st.info)(msg)
                if st.session_state.get("thumb_bg_ai") and not bg_file and st.button("AI 배경 지우기", key="clr_bg"):
                    st.session_state.pop("thumb_bg_ai", None)
                    st.rerun()
            bg_bytes = bg_file.getvalue() if bg_file else st.session_state.get("thumb_bg_ai")
            try:
                thumb_png = make_magazine_thumbnail(thumb_title, bg_bytes, badge=thumb_badge, watermark=cfg.blog_id or "noori_world")
            except Exception as e:
                thumb_png = None
                th1.caption(f"썸네일을 만들지 못했어요: {e}")
            with th1:
                if thumb_png:
                    st.image(thumb_png, caption="대표 썸네일 (블로그 대표 이미지로 설정하세요)")
                    if not bg_bytes:
                        st.caption("지금은 그라데이션 배경이에요. 사진을 올리거나 AI 배경을 만들면 클릭률이 더 좋아져요.")

            # ② 카드: 기본은 요약 카드 1장, 섹션 카드는 골라서 1~2장만
            card_lines = [l.strip(" -•·◾") for l in ipost.get("요약카드", "").splitlines() if l.strip(" -•·◾")]
            sec = section_cards(strip_cites(ipost["본문"]))
            sec_titles = [t_ for t_, _ in sec]
            picked_sec = st.multiselect("추가할 섹션 카드 (1~2장만 고르면 충분해요)", sec_titles, max_selections=2,
                                        key="pick_sec_cards")
            sec_photos = st.session_state.setdefault("sec_photos", {})
            if picked_sec:
                sp_all = st.session_state.get("sec_prompts", {})
                if st.button("🎨 섹션 카드용 이미지 프롬프트 만들기", key="mk_sec_prompts",
                             help="섹션 내용에 어울리는 사진 프롬프트를 영어로 만들어요. 사진을 넣으면 카드 위쪽에 들어가요."):
                    with st.spinner("섹션마다 어울리는 사진을 구상하는 중..."):
                        sp_all = section_image_prompts(cfg, [x for x in sec if x[0] in picked_sec], pkw)
                    st.session_state["sec_prompts"] = {**st.session_state.get("sec_prompts", {}), **sp_all}
                for j_, t_ in enumerate(picked_sec):
                    with st.container(border=True):
                        st.markdown(f"**📌 {t_}** 카드 사진")
                        pc1, pc2 = st.columns([2.2, 1])
                        with pc1:
                            prm = sp_all.get(t_)
                            if prm:
                                st.code(prm + IMAGE_NEG, language=None, wrap_lines=True)
                            else:
                                st.caption("위 버튼으로 프롬프트를 만들거나, 바로 사진을 올려도 돼요.")
                            up_ = st.file_uploader("이 카드에 넣을 사진", type=["jpg", "jpeg", "png", "webp"],
                                                   key=f"sec_up_{j_}_{safe_name(t_)}", label_visibility="collapsed")
                            if up_:
                                sec_photos[t_] = up_.getvalue()
                        with pc2:
                            if st.button("🎨 사진 생성", key=f"sec_gen_{j_}", width="stretch", disabled=not prm):
                                with st.spinner("만드는 중..."):
                                    img_bytes, msg = generate_ai_image(prm, img_key, img_model)
                                if img_bytes:
                                    sec_photos[t_] = img_bytes
                                    st.rerun()
                                else:
                                    st.info(msg)
                            if sec_photos.get(t_) and st.button("사진 빼기", key=f"sec_clr_{j_}", width="stretch"):
                                sec_photos.pop(t_, None)
                                st.rerun()
            cards = []
            if thumb_png:
                cards.append(("대표 썸네일", thumb_png))
            try:
                cards.append(("한눈에 요약", make_card("한눈에 보는 핵심 요약", card_lines or ["[요약카드 내용 없음]"], footer)))
                for t_, lines_ in sec:
                    if t_ in picked_sec:
                        cards.append((t_, make_card(t_, lines_, footer, photo=sec_photos.get(t_))))
            except Exception as e:
                st.caption(f"카드를 만들지 못했어요: {e}")
            moods = st.session_state.get("mood_imgs", {})
            for i_, r_ in enumerate(plan_rows):
                if moods.get(i_):
                    cards.append((f"무드 사진 {r_['no'] or i_ + 1}", moods[i_]))

            show_cards = cards[1:] if thumb_png else cards
            for row_start in range(0, len(show_cards), 3):
                cols_ = st.columns(3)
                for offset, (col_, (label_, png_)) in enumerate(zip(cols_, show_cards[row_start:row_start + 3])):
                    n_ = row_start + offset + (2 if thumb_png else 1)
                    with col_:
                        st.image(png_, caption=label_)
                        st.download_button("⬇️ PNG", png_, f"{n_:02d}_{safe_name(label_)}.png", "image/png",
                                           key=f"card_dl_{n_}_{safe_name(label_)}")
            if thumb_png:
                st.download_button("⬇️ 대표 썸네일 PNG", thumb_png, f"01_{safe_name(thumb_title)}.png", "image/png",
                                   key="thumb_dl")
            st.download_button(f"🗂 이미지 {len(cards)}장 전부 ZIP으로 받기", cards_zip(cards), f"{safe_name(pkw)}_이미지.zip",
                               "application/zip", width="stretch", key="cards_zip")

            # ③ 이미지 기획표 + 무드 사진 프롬프트·생성
            if plan_rows:
                with st.expander("📋 이미지 기획표 (사진·캡처·카드 배치)", expanded=True):
                    st.dataframe(pd.DataFrame([{"번호": r["no"], "들어갈 소제목": r["where"], "종류": r["kind"],
                                                "담을 내용": r["what"], "구하는 법": r["how"]} for r in plan_rows]),
                                 hide_index=True, width="stretch")
                    st.caption("공식 캡처는 예약 페이지·앱 화면을 캡처하고 이미지 아래에 '출처: ○○ 공식 홈페이지'를 꼭 적어주세요.")
                    mood_rows = [(i_, r_) for i_, r_ in enumerate(plan_rows) if r_["prompt"]]
                    if mood_rows:
                        st.markdown("**🎨 무드 사진 만들기** — 프롬프트를 복사해 Gemini 앱에서 만들거나, 버튼으로 바로 생성해요.")
                    for i_, r_ in mood_rows:
                        mc1, mc2 = st.columns([3, 1])
                        with mc1:
                            st.caption(f"#{r_['no']} · {r_['where']} · {r_['what']}")
                            st.code(r_["prompt"] + IMAGE_NEG, language=None, wrap_lines=True)
                        with mc2:
                            if st.button("🎨 생성", key=f"mood_gen_{i_}", width="stretch"):
                                with st.spinner("만드는 중..."):
                                    img_bytes, msg = generate_ai_image(r_["prompt"], img_key, img_model)
                                if img_bytes:
                                    moods[i_] = img_bytes
                                    st.session_state["mood_imgs"] = moods
                                    st.rerun()
                                else:
                                    st.info(msg)
                            if moods.get(i_):
                                st.image(moods[i_])
                                st.download_button("⬇️ 받기", moods[i_], f"mood_{r_['no'] or i_ + 1}.png", "image/png",
                                                   key=f"mood_dl_{i_}")
            elif ipost.get("이미지기획"):
                with st.expander("📋 이미지 기획표"):
                    st.markdown(ipost["이미지기획"])

            st.markdown("#### 해시태그")
            st.code(ipost["해시태그"], language=None, wrap_lines=True)

            # 참고 링크: 복사 영역 밖
            st.markdown("#### 📎 참고한 자료 (본문 복사 영역 밖)")
            if grounding:
                st.caption("🌐 Google 검색에서 참고한 페이지")
                for g in grounding:
                    st.markdown(f"- [{g['title'] or g['uri']}]({g['uri']})")
            if picked:
                st.caption("🔎 네이버 자료 (본문의 [번호]와 연결)")
                for i, x in enumerate(picked, 1):
                    st.markdown(f"- [{i}] [{x['제목']}]({x['링크']})")
            if not grounding and not picked:
                st.caption("참고한 외부 자료가 없어요.")

            finishing_tools(ipost, pkw, "info", "정보성 글")
            full = ("[제목 후보]\n" + "\n".join(ipost["제목목록"]) + f"\n\n[본문]\n{ipost['본문']}\n\n"
                    f"[해시태그]\n{ipost['해시태그']}\n")
            st.download_button("⬇️ 원고 .txt 저장", full.encode("utf-8"),
                               f"{pkw.replace(' ', '_')}_info_{datetime.now():%m%d_%H%M}.txt", key="info_dl")
        else:
            st.info("① 키워드 → ② (Gemini면) Google 검색 켜기 / 네이버 자료 모으기 → ③ 내가 확인한 정보 → ④ '정보성 원고 만들기'")
