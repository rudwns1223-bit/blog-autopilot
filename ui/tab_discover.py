"""
ui/tab_discover.py — 🔥 1. 주제 발굴
시드 키워드 → 연관 키워드(검색광고) → 블로그 문서수(병렬 조회) → 상승률(데이터랩) → 점수화 → TOP 5
"""
import html
import re
import time
from datetime import date, datetime

import pandas as pd
import requests
import streamlit as st

from config import C, CATEGORY_SEEDS
from domain.analyzer import (VACANCY_EMPTY, VACANCY_MID, already_written, build_seeds, score_row, season_words,
                             split_region, used_keywords, vacancy_label, vacancy_stats)
from domain.demo import DEMO_TRENDS, demo_keywords
from domain.hunter import hunt
from domain.writer import suggest_seeds
from services.naver_api import blog_stats_parallel, datalab_growth, google_trends_kr, searchad_related
from ui.components import badge_row, kpi_card


class EmptyResult(Exception):
    pass


def _title_hit(title: str, kw: str) -> str:
    t, k = (title or "").replace(" ", ""), kw.replace(" ", "")
    if k and k in t:
        return "✅"
    toks = [x for x in kw.split() if len(x) >= 2]
    return "△" if toks and all(x in t for x in toks) else ""


def _evidence_table(ev: dict, kw: str):
    """키워드의 상위 10개 글: 작성일 · 경과일 · 제목 · 키워드 포함 여부"""
    rows_ev = []
    for d_, t_ in ev.get(kw, []):
        try:
            age = (date.today() - datetime.strptime(str(d_)[:8], "%Y%m%d").date()).days
        except ValueError:
            age = None
        rows_ev.append({"작성일": f"{str(d_)[:4]}-{str(d_)[4:6]}-{str(d_)[6:8]}" if d_ else "-",
                        "경과일": age, "제목": t_, "키워드 포함": _title_hit(t_, kw)})
    if rows_ev:
        st.dataframe(pd.DataFrame(rows_ev), hide_index=True, width="stretch",
                     column_config={"경과일": st.column_config.NumberColumn(format="%d일")})
        st.caption("✅ = 제목에 키워드가 그대로 · △ = 단어만 흩어져 있음 · 빈칸 = 이 키워드를 노린 글이 아님. "
                   "✅가 적을수록, 경과일이 길수록 새 글이 치고 들어갈 자리가 있어요.")
    else:
        st.caption("이 키워드는 상위 글 정보를 못 가져왔어요.")


def _hunter_section(cfg):
    """🏚 주제 하나 → 빈집 키워드 자동 탐색"""
    with st.container(border=True):
        st.markdown("### 🏚 빈집 키워드 자동 찾기")
        st.caption("주제 하나만 넣으면 실제로 검색되는 연관 키워드를 넓게 모은 뒤, 키워드마다 상위 10개 글을 조사해서 "
                   "'상위 글이 이 키워드를 제대로 노리지 않았거나 오래된' 빈집을 골라줘요. (30초~1분)")
        h1, h2, h3 = st.columns([2.4, 1, 1.1])
        with h1:
            topic = st.text_input("주제", key="hunt_topic", placeholder="예: 공릉 맛집, 성수 카페, 노량진 방어회",
                                  label_visibility="collapsed")
        with h2:
            hmin = st.number_input("최소 월간 검색량", 0, 100_000, 50, step=50, key="hunt_min", label_visibility="collapsed",
                                   help="이보다 검색이 적은 키워드는 빼요. 동네 키워드는 50~100이 적당해요.")
        with h3:
            go = st.button("🏚 빈집 찾기", type="primary", width="stretch", disabled=not topic.strip(), key="hunt_go")
        st.caption(f"최소 월간 검색량 {hmin:,}회 · 검색광고 키가 있으면 실제 검색량 기준, 없으면 상위 글 제목에서 조합을 만들어요.")
        if go:
            prog = st.progress(0, "준비 중...")
            try:
                res = hunt(cfg, topic.strip(), min_vol=int(hmin), on_progress=lambda p_, m_: prog.progress(p_, m_))
                st.session_state["hunt_result"] = {"topic": topic.strip(), **res}
            except Exception as e:
                st.error(f"빈집 찾기 실패: {e}")
            prog.empty()

        res = st.session_state.get("hunt_result")
        if not res:
            return
        for n_ in res.get("notes", []):
            st.caption("ℹ️ " + n_)
        rows = res.get("rows", [])
        if not rows:
            st.info("조사할 수 있는 후보가 없었어요. 주제를 더 넓게(예: '공릉 맛집') 하거나 최소 검색량을 낮춰 보세요.")
            return
        good = [r for r in rows if r["빈집"] == "🏚 빈집"]
        st.markdown(f"**'{res['topic']}' 후보 {len(rows)}개 중 🏚 빈집 {len(good)}개** — 기회 점수 순 (빈집 55% + 경쟁 낮음 25% + 검색량 20%)")
        for i, r in enumerate(rows[:8]):
            c1, c2, c3 = st.columns([5, 1, 1])
            with c1:
                tag = {"🏚 빈집": C["olive"], "보통": C["accent"]}.get(r["빈집"], C["muted"])
                done = f' · <span style="color:{C["muted"]}">✔ 이미 씀</span>' if r.get("이미 씀") else ""
                st.markdown(
                    f'<div class="np-card" style="padding:10px 14px;height:auto;">'
                    f'<div style="display:flex;justify-content:space-between;gap:8px;align-items:baseline;">'
                    f'<div><b style="font-size:1.02rem;">{i + 1}. {html.escape(r["키워드"])}</b>'
                    f' <span style="color:{tag};font-weight:700;font-size:.85rem;">{r["빈집"]}</span>{done}</div>'
                    f'<div style="color:{C["accent"]};font-weight:800;white-space:nowrap;">{r["기회점수"]}점</div></div>'
                    f'<div class="d" style="color:{C["muted"]};font-size:.82rem;margin-top:4px;">{html.escape(r["이유"])}</div>'
                    f'</div>', unsafe_allow_html=True)
            with c2:
                if st.button("✍️ 후기", key=f"hunt_rv_{i}", width="stretch", help="방문 후기 탭 키워드로 넣어요"):
                    st.session_state["_pending_kw"] = r["키워드"]
                    st.toast(f"'{r['키워드']}' → 위쪽 ✍️ 2. 방문 후기 탭을 눌러주세요")
                    st.rerun()
            with c3:
                if st.button("📚 정보", key=f"hunt_in_{i}", width="stretch", help="정보성 글 탭 키워드로 넣어요"):
                    st.session_state["_pending_kw"] = r["키워드"]
                    st.toast(f"'{r['키워드']}' → 위쪽 📚 3. 정보성 글 탭을 눌러주세요")
                    st.rerun()
        with st.expander(f"📋 후보 {len(rows)}개 전체 표 · 🔎 근거 보기"):
            df_h = pd.DataFrame(rows)[["기회점수", "키워드", "빈집", "빈집점수", "제목일치", "평균경과일", "월간검색량",
                                       "블로그문서수", "이미 씀"]]
            st.dataframe(df_h, hide_index=True, width="stretch",
                         column_config={"기회점수": st.column_config.ProgressColumn("기회점수", min_value=0, max_value=100,
                                                                                  format="%d"),
                                        "평균경과일": st.column_config.NumberColumn("평균 경과일", format="%d일")})
            pick_h = st.selectbox("근거를 볼 키워드", [r["키워드"] for r in rows], key="hunt_ev")
            _evidence_table(res.get("evidence", {}), pick_h)
            st.download_button("⬇️ 빈집 후보 CSV", df_h.to_csv(index=False).encode("utf-8-sig"),
                               f"vacancy_{res['topic'].replace(' ', '_')}_{date.today()}.csv", "text/csv", key="hunt_csv")

def render(cfg):
    demo, has_ai, has_naver, has_searchad = cfg.demo, cfg.has_ai, cfg.has_naver, cfg.has_searchad
    sa_cid, sa_acc, sa_sec = cfg.sa_cid, cfg.sa_acc, cfg.sa_sec
    nv_id, nv_sec, nv_kind = cfg.nv_id, cfg.nv_sec, cfg.nv_kind
    _hunter_section(cfg)
    st.markdown("### 🔍 시드로 직접 찾기")
    c1, c2, c3 = st.columns([1.2, 1, 1.4])
    with c1:
        category = st.selectbox("블로그 카테고리", list(CATEGORY_SEEDS.keys()))
        month = st.selectbox("시즌(월)", list(range(1, 13)), index=date.today().month - 1,
                             format_func=lambda m: f"{m}월")
    with c2:
        region = st.text_input("지역 (선택)", placeholder="예: 성수, 공릉역, 공릉 배달",
                               help="동네·역 이름. '공릉 배달'처럼 상황 단어를 붙이면 지역과 나눠서 조합해요.")
        r_place, r_mod, r_core = split_region(region)
        if r_mod:
            st.caption(f"📍 지역 **{r_place}** + 상황 **{r_mod}**로 나눠서 조합해요. "
                       f"'{r_core}'이 들어간 키워드는 전부 찾아요.")
        min_vol = st.number_input("최소 월간 검색량", 0, 1_000_000, 1000, step=500)
    with c3:
        sig = (category, month, region)
        if st.session_state.get("seed_sig") != sig:
            st.session_state["seed_sig"] = sig
            st.session_state.pop("seed_override", None)
        default_seeds = build_seeds(category, month, region)
        seed_text = st.text_area("시드 키워드 (쉼표로 구분, 최대 15개 · 자유롭게 고쳐도 돼요)",
                                 ", ".join(st.session_state.get("seed_override", default_seeds)),
                                 height=100,
                                 help="시드는 출발점이에요. 검색광고 API가 시드마다 실제로 검색되는 연관 키워드를 수십~수백 개씩 찾아와요. "
                                      "아무도 안 치는 긴 조합보다 '공릉 맛집'처럼 짧고 많이 치는 말이 더 많이 찾아요.")
    seeds = [s.strip() for s in seed_text.split(",") if s.strip()][:15]

    b1, b2, b3 = st.columns([1, 1, 2])
    with b1:
        run = st.button("🔍 황금 키워드 찾기", type="primary", width="stretch")
    with b2:
        ai_seed = st.button("🤖 AI로 시드 추천받기", width="stretch",
                            disabled=not (has_ai and not demo))
    with b3:
        only_related = st.checkbox("시드 단어가 들어간 키워드만 보기 (주제 이탈 방지)", value=True)

    if ai_seed:
        with st.spinner("시즌 시드 키워드 고르는 중..."):
            try:
                st.session_state["seed_override"] = suggest_seeds(cfg, month, category, region)
                st.rerun()
            except Exception as e:
                st.error(f"AI 시드 추천 실패: {e}")

    if run:
        prog = st.progress(0, "연관 키워드 수집 중...")
        try:
            if demo:
                raw = demo_keywords(seeds)
            elif has_searchad:
                raw = searchad_related(tuple(seeds), sa_cid, sa_acc, sa_sec)
            else:
                st.warning("검색광고 API 키가 없어서 시드 키워드만 분석해요. 연관 키워드 확장은 키를 넣으면 됩니다.")
                raw = [{"키워드": s, "PC": 0, "모바일": 0, "월간검색량": 0, "광고경쟁도": "-"} for s in seeds]

            df = pd.DataFrame(raw).drop_duplicates("키워드")
            if only_related and not df.empty:
                # '맛집·카페·추천' 같은 흔한 단어만 겹치는 키워드(예: 여의도맛집)는 빼고,
                # 지역명이나 메뉴명처럼 핵심 단어가 들어간 키워드만 남겨요.
                GENERIC = {"맛집", "카페", "추천", "후기", "가격", "메뉴", "예약", "주차", "웨이팅",
                           "포장", "배달", "근처", "주변", "데이트", "모임", "디저트", "브런치"}
                core = {t for s_ in seeds for t in re.split(r"\s+", s_) if len(t) >= 2 and t not in GENERIC}
                reg = region.replace(" ", "")
                # '공릉역'·'공릉배달' → '공릉' 으로 줄여서 공릉동맛집·공릉역돈까스·공릉배달도 함께 잡아요
                reg_core = split_region(region)[2]
                def _keep(k):
                    k2 = k.replace(" ", "")
                    if reg and category == "맛집·카페":
                        return reg_core in k2
                    return any(t in k2 for t in core) if core else True
                df = df[df["키워드"].apply(_keep)]
            related_n = len(df)
            if has_searchad or demo:
                big = df[df["월간검색량"] >= min_vol]
                if big.empty and related_n:
                    st.info(f"월 검색량 {min_vol:,} 이상인 키워드가 없어서, 관련 키워드 {related_n}개를 검색량 순으로 보여드려요. "
                            "동네 키워드는 월 수백 회가 보통이고, 대신 경쟁이 적어 상위 노출이 쉬워요. "
                            "다음부터는 최소 검색량을 100~300으로 낮춰 보세요.")
                else:
                    df = big
            df = df.sort_values("월간검색량", ascending=False).head(40).reset_index(drop=True)

            if df.empty:
                raise EmptyResult("관련 키워드를 찾지 못했어요. 시드를 넓혀 보세요 "
                                  "(예: 공릉역 돈까스 → 공릉역 맛집, 공릉동 맛집, 노원 돈까스).")

            prog.progress(35, "블로그 문서수 확인 중...")
            docs, growth, dates, titles = [], {}, [[] for _ in range(len(df))], [[] for _ in range(len(df))]
            if demo:
                docs = df.get("_docs", pd.Series([None] * len(df))).tolist()
                growth = dict(zip(df["키워드"], df.get("_growth", [None] * len(df))))
                dates = df.get("_dates", pd.Series([[]] * len(df))).tolist()
                titles = df.get("_titles", pd.Series([[]] * len(df))).tolist()
            elif has_naver:
                # 최대 40개 키워드를 동시에 5개씩 조회 (예전보다 약 4~5배 빨라요)
                def _tick(done_n, total_n, kw_):
                    prog.progress(35 + int(40 * done_n / total_n), f"문서수·상위글 날짜 확인 중... {done_n}/{total_n} · {kw_}")
                stats, doc_err = blog_stats_parallel(df["키워드"].tolist(), nv_id, nv_sec, nv_kind,
                                                     on_progress=_tick)
                docs = [(stats.get(k) or {}).get("total") if stats.get(k) else None for k in df["키워드"]]
                dates = [(stats.get(k) or {}).get("dates", []) for k in df["키워드"]]
                titles = [(stats.get(k) or {}).get("titles", []) for k in df["키워드"]]
                if doc_err is not None:
                    code = getattr(getattr(doc_err, "response", None), "status_code", "")
                    st.error(f"블로그 문서수를 못 가져왔어요 ({code}). 사이드바 '🔑 네이버 검색·데이터랩'에서 "
                             "'키를 어디서 받았나요?'가 키 발급처와 맞는지, Client ID·Secret이 정확한지 확인하세요. "
                             f"지금 설정: {'NAVER API HUB' if nv_kind == 'hub' else '네이버 개발자센터(예전 키)'}")
                prog.progress(80, "최근 상승률 계산 중...")
                try:
                    growth = datalab_growth(tuple(df["키워드"].head(20)), nv_id, nv_sec, nv_kind)
                except Exception as e:
                    st.caption(f"데이터랩 상승률 생략: {e}")
            else:
                docs = [None] * len(df)

            df["블로그문서수"] = docs
            df["상승률"] = df["키워드"].map(growth)
            scored = [score_row(v, d if pd.notna(d) else None, g if pd.notna(g) else None)
                      for v, d, g in zip(df["월간검색량"], df["블로그문서수"], df["상승률"])]
            df["점수"] = [s[0] for s in scored]
            df["등급"] = [s[1] for s in scored]
            df["경쟁비율"] = [s[2] for s in scored]
            # 빈집 분석: 상위 10개 글이 얼마나 오래됐는지 → 새 글이 치고 들어갈 자리
            vac = [vacancy_stats(d_ if isinstance(d_, list) else [], t_ if isinstance(t_, list) else [], k_)
                   for d_, t_, k_ in zip(dates, titles, df["키워드"])]
            df["제목일치"] = [v["제목일치"] for v in vac]
            st.session_state["kw_evidence"] = {
                k_: list(zip(d_ if isinstance(d_, list) else [], t_ if isinstance(t_, list) else []))
                for k_, d_, t_ in zip(df["키워드"], dates, titles)}
            sw = season_words(month)
            df["시즌"] = df["키워드"].apply(lambda k_: "🎄" if any(w.replace(" ", "") in k_.replace(" ", "") for w in sw) else "")
            df["평균경과일"] = [v["평균경과일"] for v in vac]
            df["노후비율"] = [v["노후비율"] for v in vac]
            df["빈집점수"] = [v["빈집점수"] for v in vac]
            df["빈집"] = [vacancy_label(v["빈집점수"]) for v in vac]
            df = df.drop(columns=[c for c in df.columns if c.startswith("_")])
            df = df.sort_values("점수", ascending=False).reset_index(drop=True)
            st.session_state["kw_df"] = df
            prog.progress(100, "완료!")
            time.sleep(0.3)
            prog.empty()
        except EmptyResult as e:
            prog.empty()
            st.session_state.pop("kw_df", None)
            st.warning(str(e))
        except requests.HTTPError as e:
            prog.empty()
            st.error(f"API 호출 실패: {e.response.status_code} {e.response.text[:300]}")
        except Exception as e:
            prog.empty()
            st.error(f"오류: {e}")

    df = st.session_state.get("kw_df")
    if df is not None and not df.empty:
        has_vac = "빈집점수" in df.columns and df["빈집점수"].notna().any()
        h1, h2 = st.columns([3, 1.3])
        with h1:
            st.subheader("🏆 오늘의 추천 TOP 5")
        with h2:
            sort_by = st.radio("정렬", ["종합 점수", "빈집 점수"], horizontal=True, key="kw_sort",
                               disabled=not has_vac, help="빈집 점수 = 상위 10개 글이 오래돼 새 글이 치고 들어가기 쉬운 정도")
        if sort_by == "빈집 점수" and has_vac:
            df = df.sort_values(["빈집점수", "점수"], ascending=False, na_position="last").reset_index(drop=True)
        cols = st.columns(5)
        for i, (col, (_, r)) in enumerate(zip(cols, df.head(5).iterrows())):
            with col:
                trend = f" · 상승 {r['상승률']}배" if pd.notna(r["상승률"]) else ""
                vac_t = ""
                if has_vac and pd.notna(r.get("빈집점수")):
                    vac_t = f" · {r['빈집']} {int(r['빈집점수'])} · 평균 {int(r['평균경과일'])}일 · 노후 {int(r['노후비율'])}%"
                kpi_card(f"{r['등급']}등급 · {r['점수']}점", r["키워드"],
                         f"월 검색 {r['월간검색량']:,}{trend}{vac_t}", key=f"top5_{i}")
        s_n = int((df["등급"] == "S").sum())
        blue = int((pd.to_numeric(df["경쟁비율"], errors="coerce") < 1).sum())
        rising = int((pd.to_numeric(df["상승률"], errors="coerce") >= 1.2).sum())
        empty_n = int((pd.to_numeric(df.get("빈집점수", pd.Series(dtype=float)), errors="coerce") >= VACANCY_EMPTY).sum())
        badge_row([(f"S등급 {s_n}개", "default"), (f"블루오션 {blue}개", "secondary"),
                   (f"뜨는 중 {rising}개", "outline"), (f"빈집 {empty_n}개", "outline")], key="kw_badges")

        if has_vac:
            ages = pd.to_numeric(df["평균경과일"], errors="coerce").dropna()
            if len(ages):
                oldest = df.loc[pd.to_numeric(df["평균경과일"], errors="coerce").idxmax()]
                st.caption(f"🏚 이번 목록 상위 10개 글의 평균 경과일: 짧게 {int(ages.min())}일 ~ 길게 {int(ages.max())}일 · "
                           f"가장 오래된 글이 버티는 키워드는 **{oldest['키워드']}** (평균 {int(oldest['평균경과일'])}일). "
                           + ("전부 '꽉 참'이면 이 동네 키워드는 최근 글(체험단 등)이 계속 올라오고 있다는 뜻이에요. "
                              "더 좁은 메뉴·상황 키워드(예: '공릉 돈까스 혼밥')로 바꿔 보세요." if empty_n == 0 and
                              (pd.to_numeric(df["빈집점수"], errors="coerce") < VACANCY_MID).all() else ""))

        st.subheader("📊 전체 키워드")
        st.caption("경쟁비율 = 블로그 문서수 ÷ 월간 검색량 (1 미만이면 검색 대비 글이 부족한 '블루오션') · "
                   "상승률 = 최근 7일 ÷ 이전 4주 검색 추이 (1.2 이상이면 뜨는 중) · "
                   "빈집 점수 = 상위 10개 글 중 제목에 이 키워드가 없는 비율(40) + 평균 경과일(35) + 3개월 넘은 글 비율(25) · "
                   "50 이상 '빈집': 상위 글이 이 키워드를 제대로 노리지 않았거나 오래돼서 새 글이 들어가기 쉬워요 · 🎄 = 이번 달 시즌 키워드")
        used = used_keywords(cfg.blog_id)
        df = df.copy()
        df["이미 씀"] = df["키워드"].apply(lambda k: ("✔ " + already_written(k, used)[:24]) if already_written(k, used) else "")
        show = ["등급", "점수", "키워드", "시즌", "이미 씀", "월간검색량", "블로그문서수", "경쟁비율", "빈집", "빈집점수",
                "제목일치", "평균경과일", "상승률", "노후비율", "모바일", "광고경쟁도"]
        show = [c for c in show if c in df.columns]
        if (df["이미 씀"] != "").any():
            st.caption("✔ 이미 씀 = 보관함이나 내 블로그 최근 글에 같은 키워드가 있어요. 같은 키워드로 또 쓰면 내 글끼리 순위를 나눠 가져요.")
        st.dataframe(
            df[show], width="stretch", hide_index=True,
            column_config={
                "점수": st.column_config.ProgressColumn("점수", min_value=0, max_value=100, format="%d"),
                "월간검색량": st.column_config.NumberColumn(format="%d"),
                "모바일": st.column_config.NumberColumn(format="%d"),
                "블로그문서수": st.column_config.NumberColumn(format="%d"),
                "빈집점수": st.column_config.ProgressColumn("빈집점수", min_value=0, max_value=100, format="%d"),
                "평균경과일": st.column_config.NumberColumn("평균 경과일", format="%d일"),
                "노후비율": st.column_config.NumberColumn("6개월+ 노후", format="%d%%"),
            },
        )
        st.download_button("⬇️ 키워드 표 CSV 저장", df[show].to_csv(index=False).encode("utf-8-sig"),
                           f"keywords_{date.today()}.csv", "text/csv")

        ev = st.session_state.get("kw_evidence") or {}
        if ev and has_vac:
            with st.expander("🔎 빈집 근거 보기 — 이 키워드 상위 10개 글", expanded=False):
                pick_ev = st.selectbox("키워드", df["키워드"].tolist(), key="ev_kw", label_visibility="collapsed")
                _evidence_table(ev, pick_ev)
        st.divider()
        pick_col, sub_col = st.columns([1, 1])
        with pick_col:
            pick = st.selectbox("원고 쓸 메인 키워드", df["키워드"].tolist())
        with sub_col:
            subs = st.multiselect("보조 키워드 (같이 넣을 키워드 1~2개)",
                                  [k for k in df["키워드"] if k != pick], max_selections=2)
        if st.button("✅ 이 키워드로 원고 쓰기", type="primary"):
            st.session_state["main_kw"] = pick
            st.session_state["sub_kws"] = subs
            st.success(f"'{pick}' 선택 완료! 직접 다녀온 곳이면 위쪽 ✍️ 2. 방문 후기, 가격·예약·리스트 정리면 📚 3. 정보성 글 탭을 눌러주세요.")

    st.divider()
    with st.expander("⚡ 지금 구글에서 뜨는 이슈 키워드 보기 (참고용)"):
        st.caption("연예·사건 이슈는 조회수가 반짝 오르지만, 맛집 블로그에 섞이면 블로그 주제 전문성이 흐려져요. "
                   "내 카테고리와 맞는 것만 시드로 가져가세요.")
        if st.button("불러오기"):
            try:
                st.session_state["gtrends"] = DEMO_TRENDS if demo else google_trends_kr()
            except Exception as e:
                st.error(f"구글 트렌드 불러오기 실패: {e}")
        if st.session_state.get("gtrends"):
            st.dataframe(pd.DataFrame(st.session_state["gtrends"]), width="stretch", hide_index=True)
