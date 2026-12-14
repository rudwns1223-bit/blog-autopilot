"""
ui/performance_ui.py — 🗂 보관함의 '📈 성과 분석'
발행 완료 글의 조회수·7일/30일·애드포스트 수익을 직접 입력하거나 CSV로 올려요. 값을 지어내지 않아요.
"""
from datetime import date

import pandas as pd
import streamlit as st

from domain.performance import (CAUSATION_NOTE, METRICS, apply_csv, compare, parse_csv, renewal_candidates, table,
                                top_traits)


def performance_section(data: dict, save_data):
    posts = data["posts"]
    published = [p for p in posts if p.get("status") == "발행 완료"]
    with st.expander(f"📈 성과 분석 — 발행 완료 {len(published)}편", expanded=False):
        if not published:
            st.caption("발행 완료로 표시한 글이 생기면 여기서 조회수와 수익을 기록하고 비교할 수 있어요.")
            return
        st.caption("조회수·수익은 네이버 블로그 통계·애드포스트에서 확인한 값을 직접 넣거나 CSV로 올려 주세요. "
                   "앱이 값을 추정하거나 만들어 넣지 않아요.")
        rows = table(posts)
        df = pd.DataFrame(rows)
        edit_cols = [label for _, label in METRICS]
        shown = df[["id", "제목", "발행일", "콘텐츠 유형", "제목 유형", "본문 길이", "사진 수", "최근 순위", "순위 흐름"] + edit_cols]
        edited = st.data_editor(
            shown, hide_index=True, width="stretch", key="perf_editor",
            disabled=[c for c in shown.columns if c not in edit_cols],
            column_config={"id": None, "제목": st.column_config.TextColumn(width="medium"),
                           **{c: st.column_config.NumberColumn(min_value=0, step=1) for c in edit_cols}})
        c1, c2 = st.columns([1, 2])
        with c1:
            if st.button("💾 성과 저장", key="perf_save", type="primary", width="stretch"):
                by_id = {p["id"]: p for p in posts}
                for _, r in edited.iterrows():
                    p = by_id.get(r["id"])
                    if not p:
                        continue
                    perf = dict(p.get("perf") or {})
                    for k, label in METRICS:
                        v = r[label]
                        if pd.notna(v):
                            perf[k] = float(v)
                        else:
                            perf.pop(k, None)
                    perf["updated"] = date.today().isoformat()
                    p["perf"] = perf
                st.toast("성과를 저장했어요" if save_data(data) else "저장 실패 — 위 안내를 확인하세요")
                st.rerun()
        with c2:
            up = st.file_uploader("CSV로 한 번에 (열: 주소 또는 제목, 조회수, 7일, 30일, 수익)", type=["csv"], key="perf_csv")
            if up is not None and st.button("CSV 반영", key="perf_csv_go"):
                try:
                    n, miss = apply_csv(posts, parse_csv(up.getvalue()))
                    save_data(data)
                    st.success(f"{n}편에 반영했어요." + (f" 못 찾은 줄 {len(miss)}개: {', '.join(map(str, miss[:5]))}" if miss else ""))
                    st.rerun()
                except Exception as e:
                    st.error(f"CSV 읽기 실패: {e}")

        metric = st.radio("어떤 숫자로 비교할까요?", edit_cols, horizontal=True, key="perf_metric", index=2)
        n_have = sum(1 for r in rows if r.get(metric) is not None)
        if n_have < 3:
            st.info(f"'{metric}' 값이 있는 글이 {n_have}편이에요. 3편 이상 넣으면 묶음별로 비교해 드려요.")
        else:
            cols = st.columns(2)
            for i, by in enumerate(("제목 유형", "콘텐츠 유형", "길이 구간", "사진 구간")):
                with cols[i % 2]:
                    st.markdown(f"**{by}별 {metric} 중앙값**")
                    st.dataframe([{**g, "중앙값": "글 3편 미만" if g["중앙값"] is None else f"{g['중앙값']:,.0f}"}
                                  for g in compare(rows, metric, by)], hide_index=True, width="stretch")
            for t in top_traits(rows, metric):
                st.markdown(f"- {t}")
            st.caption("⚠️ " + CAUSATION_NOTE)
        rc = renewal_candidates(posts)
        if rc:
            st.markdown(f"**🔁 업데이트·리뉴얼 추천 {len(rc)}편**")
            for r in rc[:10]:
                st.markdown(f"- **{r['제목'][:40]}** — {r['이유']}")
