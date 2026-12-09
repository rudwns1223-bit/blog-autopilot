"""
ui/tab_archive.py — 🗂 보관함
저장한 원고 관리(상태·주소·발행 예정일) · 네이버 블로그 검색 순위 추적 · 자동 임시저장 원고 복구 · 백업
"""
import json
import time
from datetime import date

import pandas as pd
import streamlit as st

from config import C, STATUSES
from domain.analyzer import rank_label
from services.naver_api import check_rank, my_recent_posts
from services.storage import (EMPTY_DATA, delete_draft, load_data, new_post_record, save_data, store_label,
                              store_mode)
from ui.components import SLOT_KW, badge_row, kpi_card


SLOT_TAB = {"post": "✍️ 2. 방문 후기", "info_post": "📚 3. 정보성 글"}


def _drafts_section(data: dict, cfg):
    """원고를 만들거나 고칠 때마다 자동으로 남는 임시저장본 (최근 15개)"""
    drafts = data.get("drafts", [])
    with st.expander(f"🕘 자동 임시저장 원고 {len(drafts)}개 — 실수로 새로고침했거나 이전 버전이 필요할 때", expanded=False):
        if not drafts:
            st.caption("원고를 만들거나 고치면 여기에 자동으로 남아요 (데모 모드 제외, 최근 15개).")
            return
        for d in drafts:
            c1, c2, c3, c4 = st.columns([3.2, 1, 1, 0.8])
            with c1:
                st.markdown(f"**{d.get('title', '')[:40]}**  \n"
                            f"<span style='color:{C['muted']};font-size:.82rem'>{d.get('saved', '')} · {d.get('kind', '')} · "
                            f"{d.get('reason', '')} · {d.get('chars', 0):,}자</span>", unsafe_allow_html=True)
            with c2:
                if st.button("이어서 쓰기", key=f"dr_open_{d['id']}", width="stretch",
                             help="이 원고를 글쓰기 탭에 다시 불러와요."):
                    slot = d.get("slot", "post")
                    st.session_state[slot] = d.get("post", {})
                    st.session_state[SLOT_KW.get(slot, slot + "_kw")] = d.get("keyword", "")
                    st.toast(f"불러왔어요! 위쪽 {SLOT_TAB.get(slot, '글쓰기')} 탭을 눌러주세요.")
            with c3:
                if st.button("보관함에 저장", key=f"dr_keep_{d['id']}", width="stretch"):
                    data["posts"].insert(0, new_post_record(d.get("post", {}), d.get("keyword", ""), d.get("kind", "")))
                    save_data(data)
                    st.toast("보관함에 저장했어요 🗂")
                    st.rerun()
            with c4:
                if st.button("삭제", key=f"dr_del_{d['id']}", width="stretch"):
                    delete_draft(d["id"])
                    st.rerun()


def render(cfg):
    demo, has_naver = cfg.demo, cfg.has_naver
    nv_id, nv_sec, nv_kind = cfg.nv_id, cfg.nv_sec, cfg.nv_kind
    data = load_data()
    posts = data["posts"]
    mode = store_mode()
    icon, msg = store_label()
    top = st.columns([3, 1.2])
    with top[0]:
        (st.success if mode == "github" else st.info if mode == "local" else st.warning)(f"{icon} {msg}")
    with top[1]:
        st.download_button("⬇️ 백업 파일 받기", json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"),
                           f"blog_autopilot_backup_{date.today()}.json", "application/json", width="stretch")
    up_file = st.file_uploader("백업 파일 불러오기 (.json)", type=["json"], key="restore", label_visibility="collapsed")
    if up_file and st.button("이 백업으로 덮어쓰기"):
        try:
            restored = json.loads(up_file.getvalue().decode("utf-8"))
            for k, v in EMPTY_DATA.items():
                restored.setdefault(k, list(v))
            save_data(restored)
            st.success("백업을 불러왔어요.")
            st.rerun()
        except Exception as e:
            st.error(f"불러오기 실패: {e}")

    _drafts_section(data, cfg)

    published = [p_ for p_ in posts if p_["status"] == "발행 완료" and p_.get("keyword")]
    top10 = sum(1 for p_ in published if p_["ranks"] and (p_["ranks"][-1].get("rank") or 101) <= 10)
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("전체 글", f"{len(posts)}개", key="box_k1")
    with k2:
        kpi_card("발행 완료", f"{len(published)}개", key="box_k2")
    with k3:
        kpi_card("상위 10위 안", f"{top10}개", "네이버 블로그 검색 기준", key="box_k3")
    with k4:
        drafts = sum(1 for p_ in posts if p_["status"] in ("초안", "사진 넣는 중", "수정 필요"))
        kpi_card("손볼 글", f"{drafts}개", "초안·사진·수정 필요", key="box_k4")

    # ── 순위 확인 ──
    last_dates = [r["date"] for p_ in published for r in p_["ranks"]]
    last = max(last_dates) if last_dates else ""
    rc1, rc2 = st.columns([1.3, 2])
    with rc1:
        do_rank = st.button("📈 발행 글 순위 한 번에 확인", type="primary", width="stretch",
                            disabled=not (published and (has_naver or demo)))
    with rc2:
        if last:
            days = (date.today() - date.fromisoformat(last)).days
            st.caption(f"마지막 확인: {last} ({days}일 전)" + (" — 일주일이 지났어요. 다시 확인해 보세요!" if days >= 7 else ""))
        else:
            st.caption("발행 완료 글에 키워드와 글 주소를 넣고 순위를 확인해 보세요. 일주일에 한 번이 적당해요.")
    if do_rank:
        import random
        prog = st.progress(0, "순위 확인 중...")
        for i, p_ in enumerate(published):
            try:
                if demo:
                    rk = random.choice([None, 3, 7, 12, 25, 48])
                else:
                    rk = check_rank(p_["keyword"], cfg.blog_id, p_.get("url", ""), nv_id, nv_sec, nv_kind)
                p_["ranks"] = [r for r in p_["ranks"] if r["date"] != date.today().isoformat()]
                p_["ranks"].append({"date": date.today().isoformat(), "rank": rk})
            except Exception as e:
                st.warning(f"'{p_['keyword']}' 확인 실패: {e}")
            prog.progress((i + 1) / len(published), f"순위 확인 중... {p_['keyword']}")
            time.sleep(0.15)
        prog.empty()
        save_data(data)
        st.rerun()
    st.caption("순위는 네이버 블로그 검색(정확도순) 상위 100개 기준이에요. 통합검색 화면 순서와는 조금 다를 수 있어요.")

    # ── 목록 ──
    f1, f2 = st.columns([2, 1])
    with f1:
        pick_status = st.multiselect("상태", STATUSES, default=STATUSES, label_visibility="collapsed")
    with f2:
        q_text = st.text_input("검색", placeholder="키워드·제목 검색", label_visibility="collapsed")
    shown = [p_ for p_ in posts if p_["status"] in pick_status and
             (not q_text or q_text in p_.get("keyword", "") or q_text in p_.get("title", ""))]
    if not posts:
        st.info("아직 저장한 원고가 없어요. 방문 후기·정보성 글 탭에서 원고를 만든 뒤 '💾 보관함에 저장'을 눌러주세요.")
    for p_ in shown:
        cur_t, change, tip = rank_label(p_["ranks"])
        head = f"{p_['title'][:42]}  ·  {p_['status']}  ·  {cur_t} {change}"
        with st.expander(head):
            badge_row([(p_["kind"], "secondary"), (p_["keyword"] or "-", "outline"), (f"작성 {p_['created']}", "outline")]
                      + ([("체험단", "default")] if p_.get("sponsor") else []), key=f"bd_{p_['id']}")
            e1, e2, e3 = st.columns([1, 2, 1])
            with e1:
                new_status = st.selectbox("상태", STATUSES, index=STATUSES.index(p_["status"]), key=f"st_{p_['id']}")
            with e2:
                new_url = st.text_input("발행한 글 주소", p_.get("url", ""), key=f"url_{p_['id']}",
                                        placeholder="https://blog.naver.com/아이디/글번호")
            with e3:
                planned = st.date_input("발행 예정일", value=date.fromisoformat(p_["planned"]) if p_.get("planned") else None,
                                        key=f"pl_{p_['id']}")
            b1, b2, b3, _ = st.columns([1, 1.3, 1, 2])
            with b1:
                if st.button("저장", key=f"sv_{p_['id']}", type="primary"):
                    p_.update({"status": new_status, "url": new_url.strip(),
                               "planned": planned.isoformat() if planned else ""})
                    save_data(data)
                    st.rerun()
            with b2:
                if st.button("🔎 내 블로그에서 주소 찾기", key=f"fd_{p_['id']}"):
                    found = next((r for r in my_recent_posts(cfg.blog_id)
                                  if p_["keyword"].replace(" ", "") in r["title"].replace(" ", "")
                                  or r["title"][:12] == p_["title"][:12]), None)
                    if found:
                        p_.update({"url": found["link"], "status": "발행 완료"})
                        save_data(data)
                        st.success(f"찾았어요: {found['title']}")
                        st.rerun()
                    else:
                        st.info("최근 글에서 못 찾았어요. 주소를 직접 붙여넣어 주세요.")
            with b3:
                if st.button("삭제", key=f"del_{p_['id']}"):
                    data["posts"] = [x for x in posts if x["id"] != p_["id"]]
                    save_data(data)
                    st.rerun()
            if p_["ranks"]:
                rdf = pd.DataFrame(p_["ranks"]).rename(columns={"date": "날짜", "rank": "순위"})
                rdf["순위"] = rdf["순위"].fillna(101)
                st.line_chart(rdf.set_index("날짜")["순위"], height=160, color=C["accent"])
                st.caption("순위는 숫자가 낮을수록 좋아요 (101 = 100위 밖)" + (f" · 💡 {tip}" if tip else ""))
            with st.expander("원고 보기"):
                for t in p_.get("titles", [])[:5]:
                    st.code(t, language=None)
                st.code(p_.get("body", ""), language=None, wrap_lines=True)
                if p_.get("tags"):
                    st.code(p_["tags"], language=None, wrap_lines=True)
