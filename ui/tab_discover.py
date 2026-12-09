"""
ui/tab_discover.py — 🔥 1. 주제 발굴
시드 키워드 → 연관 키워드(검색광고) → 블로그 문서수(병렬 조회) → 상승률(데이터랩) → 점수화 → TOP 5
"""
import re
import time
from datetime import date

import pandas as pd
import requests
import streamlit as st

from config import CATEGORY_SEEDS, FOOD_SEASON_SEEDS
from domain.analyzer import (VACANCY_EMPTY, VACANCY_MID, already_written, score_row, used_keywords, vacancy_label,
                             vacancy_stats)
from domain.demo import DEMO_TRENDS, demo_keywords
from domain.writer import suggest_seeds
from services.naver_api import blog_stats_parallel, datalab_growth, google_trends_kr, searchad_related
from ui.components import badge_row, kpi_card


class EmptyResult(Exception):
    pass


def render(cfg):
    demo, has_ai, has_naver, has_searchad = cfg.demo, cfg.has_ai, cfg.has_naver, cfg.has_searchad
    sa_cid, sa_acc, sa_sec = cfg.sa_cid, cfg.sa_acc, cfg.sa_sec
    nv_id, nv_sec, nv_kind = cfg.nv_id, cfg.nv_sec, cfg.nv_kind
    c1, c2, c3 = st.columns([1.2, 1, 1.4])
    with c1:
        category = st.selectbox("블로그 카테고리", list(CATEGORY_SEEDS.keys()))
        month = st.selectbox("시즌(월)", list(range(1, 13)), index=date.today().month - 1,
                             format_func=lambda m: f"{m}월")
    with c2:
        region = st.text_input("지역 (선택)", placeholder="예: 성수, 공릉역, 일산",
                               help="동네·역 이름만 적으세요. '돈까스' 같은 메뉴는 오른쪽 시드 키워드에 넣어요.")
        if len(region.split()) > 1:
            st.caption("⚠️ 지역에는 동네 이름만 적어주세요. 메뉴는 오른쪽 시드 키워드 칸에 넣어야 키워드가 자연스럽게 조합돼요.")
        min_vol = st.number_input("최소 월간 검색량", 0, 1_000_000, 1000, step=500)
    with c3:
        sig = (category, month, region)
        if st.session_state.get("seed_sig") != sig:
            st.session_state["seed_sig"] = sig
            st.session_state.pop("seed_override", None)
        base = FOOD_SEASON_SEEDS[month] if category == "맛집·카페" else CATEGORY_SEEDS[category]
        default_seeds = [f"{region} {s}" if region and category == "맛집·카페" else s for s in base]
        if region and category == "맛집·카페":
            default_seeds = [f"{region} 맛집", f"{region} 카페"] + default_seeds[:4]
        seed_text = st.text_area("시드 키워드 (쉼표로 구분, 최대 15개)",
                                 ", ".join(st.session_state.get("seed_override", default_seeds)),
                                 height=100)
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
                # '공릉역' → '공릉' 으로 줄여서 공릉동맛집·공릉맛집도 함께 잡아요
                reg_core = re.sub(r"(역|동|구|시)$", "", reg) if len(reg) > 2 else reg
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
            docs, growth, dates = [], {}, [[] for _ in range(len(df))]
            if demo:
                docs = df.get("_docs", pd.Series([None] * len(df))).tolist()
                growth = dict(zip(df["키워드"], df.get("_growth", [None] * len(df))))
                dates = df.get("_dates", pd.Series([[]] * len(df))).tolist()
            elif has_naver:
                # 최대 40개 키워드를 동시에 5개씩 조회 (예전보다 약 4~5배 빨라요)
                def _tick(done_n, total_n, kw_):
                    prog.progress(35 + int(40 * done_n / total_n), f"문서수·상위글 날짜 확인 중... {done_n}/{total_n} · {kw_}")
                stats, doc_err = blog_stats_parallel(df["키워드"].tolist(), nv_id, nv_sec, nv_kind,
                                                     on_progress=_tick)
                docs = [(stats.get(k) or {}).get("total") if stats.get(k) else None for k in df["키워드"]]
                dates = [(stats.get(k) or {}).get("dates", []) for k in df["키워드"]]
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
            vac = [vacancy_stats(d_ if isinstance(d_, list) else []) for d_ in dates]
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
                   "빈집 점수 = 상위 10개 글의 평균 경과일(4개월이면 만점) + 3·6개월 넘은 글 비율 (55 이상 '빈집', 25 이상 '보통')")
        used = used_keywords(cfg.blog_id)
        df = df.copy()
        df["이미 씀"] = df["키워드"].apply(lambda k: ("✔ " + already_written(k, used)[:24]) if already_written(k, used) else "")
        show = ["등급", "점수", "키워드", "이미 씀", "월간검색량", "모바일", "블로그문서수", "경쟁비율", "상승률",
                "빈집", "빈집점수", "평균경과일", "노후비율", "광고경쟁도"]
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
