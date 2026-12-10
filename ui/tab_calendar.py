"""
ui/tab_calendar.py — 📅 시즌 캘린더
지금 써야 할 시즌 글(당일 2~3주 전) · 앞으로 10주 일정 · 이번 달/다음 달 제철 키워드
"""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from config import FOOD_SEASON_SEEDS, PAGE_INFO, PAGE_REVIEW
from domain.analyzer import already_written, upcoming_events, used_keywords
from services.storage import load_data
from ui.components import badge_row, go_to


def render(cfg):

    today = date.today()
    cal_region = st.text_input("내 주력 지역 (선택 · 키워드 앞에 붙여요)", key="cal_region", placeholder="예: 공릉역")
    used = used_keywords(cfg.blog_id)
    evs = upcoming_events(today)
    pre = (cal_region.strip() + " ") if cal_region.strip() else ""

    st.subheader("✍️ 지금 써야 할 시즌 글")
    now_evs = [e for e in evs if e["start"] <= today <= e["date"]]
    if not now_evs:
        st.caption("지금 바로 써야 할 시즌 글은 없어요. 아래 일정에서 다음 시즌을 미리 준비해 보세요.")
    cols = st.columns(max(len(now_evs), 1))
    for col, e in zip(cols, now_evs):
        with col, st.container(border=True):
            dleft = (e["date"] - today).days
            late = today > e["end"]
            st.markdown(f"**{e['name']}** · {e['date']:%m/%d} (D-{dleft})")
            st.caption("⚠️ 권장 시기를 지났어요. 지금이라도 빨리!" if late else f"권장 작성: {e['start']:%m/%d} ~ {e['end']:%m/%d}")
            for kw_ in e["kws"]:
                full_kw = pre + kw_
                done = already_written(full_kw, used)
                if st.button(("✔ " if done else "✏️ ") + full_kw, key=f"ev_{e['date']}_{kw_}", width="stretch",
                             help=("이미 쓴 글: " + done) if done else "누르면 이 키워드로 글쓰기 화면으로 바로 이동해요"):
                    to_review = any(w in full_kw for w in ("맛집", "카페", "식당", "브런치", "술집"))
                    go_to(PAGE_REVIEW if to_review else PAGE_INFO, full_kw,
                          f"'{full_kw}' → {'방문 후기' if to_review else '정보성 글'} 화면으로 왔어요")

    st.subheader("🗓 앞으로 10주 일정")
    all_posts = load_data()["posts"]
    plans = [p_ for p_ in all_posts if p_.get("planned")]
    sp_dues = [p_ for p_ in all_posts if p_.get("sponsor") and p_.get("post_due") and p_.get("status") != "발행 완료"]
    week0 = today - timedelta(days=today.weekday())
    rows = []
    for w in range(10):
        ws, we = week0 + timedelta(weeks=w), week0 + timedelta(weeks=w, days=6)
        write = [e["name"] for e in evs if e["start"] <= we and e["end"] >= ws]
        happen = [f"{e['name']} {e['date']:%m/%d}" for e in evs if ws <= e["date"] <= we]
        mine = [p_["title"][:20] for p_ in plans if ws.isoformat() <= p_["planned"] <= we.isoformat()]
        mine += [f"🎁 {p_['title'][:16]} 마감" for p_ in sp_dues if ws.isoformat() <= p_["post_due"][:10] <= we.isoformat()]
        rows.append({"주": f"{ws:%m/%d} ~ {we:%m/%d}" + (" (이번 주)" if w == 0 else ""),
                     "✏️ 써두면 좋은 글": ", ".join(write), "🎉 시즌 당일": ", ".join(happen),
                     "📌 내 발행 예정": ", ".join(mine)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("시즌 글은 당일 2~3주 전에 올려야 검색이 몰릴 때 자리를 잡아요. "
               "'📌 내 발행 예정'은 보관함에서 원고마다 발행 예정일을 정하면 나타나요 (🎁 = 체험단 포스팅 마감). 키워드 버튼을 누른 뒤 "
               "📚 3. 정보성 글(가격·예약 정리) 또는 ✍️ 2. 방문 후기 탭으로 이동하세요.")

    m_now, m_next = today.month, today.month % 12 + 1
    st.subheader("🍽 이번 달·다음 달 제철 키워드")
    for m_ in (m_now, m_next):
        chips = []
        for kw_ in FOOD_SEASON_SEEDS[m_]:
            done = already_written(pre + kw_, used)
            chips.append(((("✔ " if done else "") + pre + kw_), "secondary" if done else "outline"))
        st.caption(f"{m_}월")
        badge_row(chips, key=f"season_{m_}")
