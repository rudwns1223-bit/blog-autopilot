"""
ui/photo_board.py — 📸 방문 후기 사진 보드 (v2.1 사진 반자동화)
- 업로드 사진을 촬영 시각순으로 놓고, 연사·유사컷을 묶어 가장 선명한 '✨ 추천 컷'만 처음에 골라 둬요.
- 사진마다: 사용 체크 · 1줄 맛·상황 메모 · ⭐ 대표 썸네일 · 🔒 아래 30% 가리기(영수증)
- 보정 프리셋 + Before/After · 2장 가로 콜라주(collage_01.jpg …)
상태는 st.session_state에 사진 지문(md5 앞 12자리)별로 보관해요 → 리런해도 선택·메모가 그대로예요.
"""
import streamlit as st

from config import C
from services.media import (HEIF_OK, PhotoItem, TONE_PRESETS, analyze_photos, file_digest, is_heic, shot_time,
                            make_collage_2up, sort_by_shot_time, thumb_jpeg)

COLS = 3


def _key(f) -> str:
    return file_digest(f.getvalue())[:12]


def queue_board_changes(changes: dict):
    """다른 버튼(영수증 읽기 등)에서 보드 상태를 바꿀 때: 다음 실행에 보드를 그리기 전 반영
    changes = {사진 파일명: {"blur": True, "selected": False}}"""
    st.session_state.setdefault("pb_pending_names", {}).update(changes)


def _apply_pending(items: list):
    by_name = {f.name: _key(f) for f in items}
    for name, ch in (st.session_state.pop("pb_pending_names", {}) or {}).items():
        k = by_name.get(name)
        if not k:
            continue
        if "blur" in ch:
            st.session_state[f"pbb_{k}"] = bool(ch["blur"])
        if "selected" in ch:
            st.session_state[f"ps_{k}"] = bool(ch["selected"])
    for k, ch in (st.session_state.pop("pb_pending_keys", {}) or {}).items():
        if "selected" in ch:
            st.session_state[f"ps_{k}"] = bool(ch["selected"])


def photo_board(files, sort_by_time: bool = True) -> dict:
    """사진 보드를 그리고 결과를 돌려줘요
    → {"all": 전체 사진(콜라주 포함, PhotoItem), "selected": 사용할 사진, "notes": {이름: 1줄 메모},
       "blur": {가릴 이름}, "tone": 보정 프리셋, "thumb": 대표 썸네일 사진 또는 None, "no_time": 촬영시각 없는 장수}"""
    originals = [PhotoItem(f.name, f.getvalue()) for f in (files or [])]
    seen, uniq = set(), []
    for f in originals:                                  # 같은 사진을 두 번 올리면 하나만
        k = _key(f)
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    no_time = 0
    if sort_by_time and uniq:
        uniq, no_time = sort_by_shot_time(uniq)
    collages = [PhotoItem(c["name"], c["data"]) for c in st.session_state.get("pb_collages", [])]
    items = uniq + collages
    result = {"all": items, "selected": [], "notes": {}, "blur": set(), "tone": TONE_PRESETS[0], "thumb": None,
              "no_time": no_time, "meta": {}}
    if not items:
        return result

    info = analyze_photos(uniq)
    _apply_pending(items)
    if st.session_state.pop("pb_reset_pick", False):
        st.session_state.pop("collage_pick", None)
    for f in items:                                      # 처음 보는 사진만 기본값 (추천 컷·콜라주는 선택)
        k = _key(f)
        st.session_state.setdefault(f"ps_{k}", info.get(f.name, {}).get("is_best", True))
        st.session_state.setdefault(f"pbb_{k}", False)
    keys = {f.name: _key(f) for f in items}
    if st.session_state.get("pb_thumb") not in keys.values():
        best_sel = [f for f in uniq if st.session_state[f"ps_{keys[f.name]}"]]
        st.session_state["pb_thumb"] = keys[(best_sel or items)[0].name]

    groups = sorted({v["group_id"] for v in info.values() if v["group_id"]})
    sel_n = sum(1 for f in items if st.session_state[f"ps_{keys[f.name]}"])
    heic_n = sum(1 for f in uniq if is_heic(f.name))
    with st.expander(f"📸 사진 보드 — {len(items)}장 중 {sel_n}장 사용"
                     + (f" · 유사컷 {len(groups)}묶음" if groups else ""), expanded=True):
        if groups:
            st.caption("비슷한 사진(연사·같은 구도)끼리 묶고, 가장 선명한 '✨ 추천 컷'만 처음에 골라 뒀어요. "
                       "체크를 바꾸면 원고·ZIP에 쓸 사진이 바뀌어요.")
        if heic_n and not HEIF_OK:
            st.warning(f"HEIC 사진 {heic_n}장을 열 도구(pillow-heif)가 없어요. requirements.txt 확인 후 Reboot 해주세요.")
        for row in range(0, len(items), COLS):
            cols = st.columns(COLS)
            for col, f in zip(cols, items[row:row + COLS]):
                k = keys[f.name]
                meta = info.get(f.name, {})
                with col:
                    thumb = thumb_jpeg(f, 360, "원본 유지", st.session_state[f"pbb_{k}"])
                    if thumb:
                        st.image(thumb, width="stretch")
                    else:
                        st.caption("미리보기 불가")
                    tags = []
                    if st.session_state.get("pb_thumb") == k:
                        tags.append("⭐ 대표")
                    if meta.get("group_id"):
                        tags.append(f"유사컷 #{meta['group_id']}")
                        if meta.get("is_best"):
                            tags.append("✨ 추천 컷")
                    if f.name.startswith("collage_"):
                        tags.append("🖼️ 콜라주")
                    st.markdown(f'<div style="font-size:.74rem;color:{C["accent"]};font-weight:700;min-height:1.1rem;">'
                                f'{" · ".join(tags)}</div><div style="font-size:.72rem;color:{C["muted"]};'
                                f'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{f.name}</div>',
                                unsafe_allow_html=True)
                    st.checkbox("사용", key=f"ps_{k}")
                    st.text_input("메모", key=f"pm_{k}", placeholder="1줄 메모: 맛·상황", label_visibility="collapsed")
                    st.checkbox("🔒 아래 가리기", key=f"pbb_{k}", help="아래 30%를 흐리게 해요 (영수증 카드번호·결제정보)")
                    if st.session_state.get("pb_thumb") != k:
                        if st.button("⭐ 대표로", key=f"pbt_{k}", width="stretch"):
                            st.session_state["pb_thumb"] = k
                            st.rerun()

        # ── 보정 프리셋 + Before / After ──
        st.markdown("**🎨 보정** — 고른 프리셋이 ZIP의 모든 사진과 대표 썸네일에 똑같이 들어가요.")
        tone = st.radio("보정 프리셋", TONE_PRESETS, horizontal=True, key="tone_preset", label_visibility="collapsed")
        sel_items = [f for f in items if st.session_state[f"ps_{keys[f.name]}"]]
        if tone != TONE_PRESETS[0] and (sel_items or items):
            pv_name = st.selectbox("미리 볼 사진", [f.name for f in (sel_items or items)], key="tone_pv")
            pv = next(f for f in items if f.name == pv_name)
            b1, b2 = st.columns(2)
            with b1:
                st.image(thumb_jpeg(pv, 480, "원본 유지"), caption="Before", width="stretch")
            with b2:
                st.image(thumb_jpeg(pv, 480, tone), caption=f"After · {tone}", width="stretch")

        # ── 2장 가로 콜라주 ──
        st.markdown("**🖼️ 세로 2컷 → 가로 1장** — 메뉴 두 개·앞뒤 사진을 나란히 붙여요.")
        pair = st.multiselect("합칠 사진 2장", [f.name for f in items if not f.name.startswith("collage_")],
                              max_selections=2, key="collage_pick", label_visibility="collapsed",
                              placeholder="합칠 사진 2장 고르기")
        if st.button("🖼️ 2장 가로로 합치기", key="collage_go", disabled=len(pair) != 2):
            a = next(f for f in items if f.name == pair[0])
            b = next(f for f in items if f.name == pair[1])
            n = len(st.session_state.get("pb_collages", [])) + 1
            data = make_collage_2up(a.getvalue(), b.getvalue())
            st.session_state.setdefault("pb_collages", []).append({"name": f"collage_{n:02d}.jpg", "data": data})
            st.session_state["pb_pending_keys"] = {keys[pair[0]]: {"selected": False},
                                                   keys[pair[1]]: {"selected": False}}
            st.session_state["pb_reset_pick"] = True
            st.toast(f"collage_{n:02d}.jpg를 만들었어요. 원본 2장은 '사용'에서 뺐어요.")
            st.rerun()
        if collages and st.button("콜라주 모두 지우기", key="collage_clear"):
            st.session_state["pb_collages"] = []
            st.rerun()

    result.update({
        "selected": [f for f in items if st.session_state[f"ps_{keys[f.name]}"]],
        "notes": {f.name: st.session_state.get(f"pm_{keys[f.name]}", "").strip() for f in items
                  if st.session_state.get(f"pm_{keys[f.name]}", "").strip()},
        "blur": {f.name for f in items if st.session_state[f"pbb_{keys[f.name]}"]},
        "tone": st.session_state.get("tone_preset", TONE_PRESETS[0]),
        "thumb": next((f for f in items if keys[f.name] == st.session_state.get("pb_thumb")), None),
        "meta": {f.name: {"group": info.get(f.name, {}).get("group_id"), "best": info.get(f.name, {}).get("is_best", True),
                          "time": shot_time(f), "digest": file_digest(f.getvalue())} for f in items},
    })
    return result
