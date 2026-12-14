"""
services/storage.py — 보관함 저장소 (GitHub 비공개 저장소 / 이 서버 파일 / 세션)
- load_data() / save_data(data): 어느 저장소든 같은 방법으로 읽고 써요.
- autosave_draft(): 원고를 만들거나 고칠 때마다 자동 임시저장 (최근 15개)
- 저장소 선택 순서
  1) github  : Secrets에 DATA_REPO + GITHUB_TOKEN → 비공개 저장소 JSON (영구 보관)
  2) local   : APP_PASSWORD(또는 LOCAL_STORAGE="on")가 있을 때 → 이 서버의 파일 (재부팅 전까지 보관)
  3) session : 그 외 → 이번 접속 동안만
"""
import base64
import copy
import json
import os
from datetime import date, datetime
from pathlib import Path

import requests
import streamlit as st

from config import secret

DATA_PATH = "blog_autopilot_data.json"
EMPTY_DATA = {"posts": [], "plans": [], "drafts": [], "profile": {}, "edit_history": []}
MAX_DRAFTS = 15
LOCAL_FILE = Path(__file__).resolve().parent.parent / ".blog_autopilot" / DATA_PATH


def data_repo() -> str:
    return secret("DATA_REPO")          # 예: 아이디/blog-data  (반드시 비공개 저장소)


def _token() -> str:
    return secret("GITHUB_TOKEN")


def _gh_headers() -> dict:
    return {"Authorization": f"Bearer {_token()}", "Accept": "application/vnd.github+json"}


def _gh_url() -> str:
    return f"https://api.github.com/repos/{data_repo()}/contents/{DATA_PATH}"


def _local_allowed() -> bool:
    """공개 앱에서 남이 내 원고를 보지 못하게, 비밀번호가 있을 때만 서버 파일에 저장해요."""
    return bool(secret("APP_PASSWORD")) or str(secret("LOCAL_STORAGE")).lower() in ("1", "true", "on", "yes")


def store_mode() -> str:
    if data_repo() and _token():
        return "github"
    if _local_allowed() and not st.session_state.get("_local_failed"):
        return "local"
    return "session"


def store_label() -> tuple:
    """(상태 아이콘, 안내 문장) — 보관함·사이드바 표시용"""
    mode = store_mode()
    if mode == "github":
        return "🔒", f"비공개 저장소 `{data_repo()}`에 자동 저장 중이에요. 새로고침해도 남아 있어요."
    if mode == "local":
        return "💽", ("이 서버에 저장 중이에요. 새로고침해도 남지만, 앱이 재부팅되면(코드 수정·오래 안 씀) 사라질 수 있어요. "
                     "운영 가이드의 '보관함 영구 저장 설정'을 하면 GitHub 비공개 저장소에 영구 보관돼요.")
    return "⏳", ("지금은 임시 보관 상태라 새로고침하면 사라져요. 운영 가이드 탭의 '보관함 영구 저장 설정'을 따라 하면 "
                 "GitHub 비공개 저장소에 자동 저장돼요. 그 전에는 아래 백업 파일로 보관하세요.")


def _normalize(data: dict) -> dict:
    for k, v in EMPTY_DATA.items():
        data.setdefault(k, copy.deepcopy(v))
    return data


normalize_data = _normalize


def _read_github() -> dict:
    r = requests.get(_gh_url(), headers=_gh_headers(), timeout=15)
    if r.status_code == 200:
        j = r.json()
        st.session_state["_data_sha"] = j["sha"]
        return json.loads(base64.b64decode(j["content"]).decode("utf-8"))
    if r.status_code != 404:
        st.session_state["_store_error"] = f"보관함 불러오기 실패 ({r.status_code}): {r.text[:150]}"
    return {}


def _write_github(data: dict) -> bool:
    payload = base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode()).decode()
    for attempt in range(2):
        body = {"message": f"보관함 업데이트 {datetime.now():%Y-%m-%d %H:%M}", "content": payload}
        if st.session_state.get("_data_sha"):
            body["sha"] = st.session_state["_data_sha"]
        r = requests.put(_gh_url(), headers=_gh_headers(), json=body, timeout=20)
        if r.status_code in (200, 201):
            st.session_state["_data_sha"] = r.json()["content"]["sha"]
            st.session_state.pop("_store_error", None)
            return True
        if r.status_code in (409, 422) and attempt == 0:   # 다른 창에서 먼저 저장함 → 최신 sha로 한 번 더
            g = requests.get(_gh_url(), headers=_gh_headers(), timeout=15)
            st.session_state["_data_sha"] = g.json().get("sha") if g.status_code == 200 else None
            continue
        st.session_state["_store_error"] = f"보관함 저장 실패 ({r.status_code}): {r.text[:150]}"
        return False
    return False


def _read_local() -> dict:
    if LOCAL_FILE.exists():
        return json.loads(LOCAL_FILE.read_text(encoding="utf-8"))
    return {}


def _write_local(data: dict) -> bool:
    LOCAL_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = LOCAL_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, LOCAL_FILE)                     # 쓰는 도중 꺼져도 파일이 깨지지 않게
    return True


def load_data() -> dict:
    """보관함 데이터 읽기 (한 번 읽으면 세션에 보관)"""
    if "_data" in st.session_state:
        return st.session_state["_data"]
    data = {}
    mode = store_mode()
    try:
        if mode == "github":
            data = _read_github()
        elif mode == "local":
            data = _read_local()
    except Exception as e:
        st.session_state["_store_error"] = f"보관함 불러오기 실패: {e}"
        if mode == "local":
            st.session_state["_local_failed"] = True
    data = _normalize(data if isinstance(data, dict) else {})
    st.session_state["_data"] = data
    return data


def save_data(data: dict) -> bool:
    st.session_state["_data"] = data
    mode = store_mode()
    try:
        if mode == "github":
            return _write_github(data)
        if mode == "local":
            return _write_local(data)
        return True
    except Exception as e:
        st.session_state["_store_error"] = f"보관함 저장 실패: {e}"
        if mode == "local":
            st.session_state["_local_failed"] = True
        return False


def new_post_record(post: dict, kw: str, kind: str, extra: dict = None) -> dict:
    return {
        "id": datetime.now().strftime("%Y%m%d%H%M%S%f"),
        "created": date.today().isoformat(), "kind": kind, "keyword": kw,
        "title": (post.get("제목목록") or [kw])[0], "titles": post.get("제목목록", []),
        "body": post.get("본문", ""), "tags": post.get("해시태그", ""),
        "status": "초안", "url": "", "planned": "", "ranks": [],
        "ai_original": post.get("_ai_original", ""),          # v3: 최초 AI 원고 (수정 이력 학습용)
        "ai_title": (post.get("_ai_titles") or post.get("제목목록") or [""])[0] if post.get("_ai_original") else "",
        **(extra or {}),
    }


def new_sponsor_record(shop: str, kw: str, agency: str = "", visit_due: str = "", post_due: str = "",
                       benefit_value: int = 0, memo: str = "") -> dict:
    """원고 없이 먼저 등록하는 체험단 일정 (상태: 방문 예정)"""
    rec = new_post_record({"제목목록": [shop or kw]}, kw, "방문 후기",
                          {"sponsor": True, "agency": agency, "visit_due": visit_due, "post_due": post_due,
                           "benefit_value": int(benefit_value or 0), "memo": memo})
    rec["status"] = "방문 예정"
    return rec


# ════════════════════════════════════════════════════════════════
# 말투 프로필
# ════════════════════════════════════════════════════════════════
def load_profile() -> dict:
    return load_data().get("profile") or {}


def save_profile(profile: dict) -> bool:
    data = load_data()
    data["profile"] = profile
    return save_data(data)


# ════════════════════════════════════════════════════════════════
# 자동 임시저장 (Draft Auto-save)
# ════════════════════════════════════════════════════════════════
def _jsonable(post: dict) -> dict:
    """사진 bytes 같은 저장할 수 없는 값은 빼고 글 내용만"""
    out = {}
    for k, v in (post or {}).items():
        try:
            json.dumps(v, ensure_ascii=False)
            out[k] = v
        except (TypeError, ValueError):
            continue
    return out


def autosave_draft(slot: str, post: dict, kw: str, kind: str, reason: str = "") -> bool:
    """원고 생성·수정 직후 자동으로 임시저장. 같은 칸(slot)의 같은 본문이면 다시 저장하지 않아요."""
    if not post or not post.get("본문"):
        return False
    data = load_data()
    drafts = data.setdefault("drafts", [])
    body = post.get("본문", "")
    if drafts and drafts[0].get("slot") == slot and drafts[0].get("post", {}).get("본문") == body:
        return True
    drafts.insert(0, {
        "id": datetime.now().strftime("%Y%m%d%H%M%S%f"), "saved": f"{datetime.now():%Y-%m-%d %H:%M}",
        "slot": slot, "kind": kind, "keyword": kw, "reason": reason,
        "title": (post.get("제목목록") or [kw])[0], "chars": len(body.replace(" ", "")),
        "post": _jsonable(post),
    })
    del drafts[MAX_DRAFTS:]
    ok = save_data(data)
    st.session_state["_last_autosave"] = (f"{datetime.now():%H:%M}", ok, store_mode())
    return ok


def delete_draft(draft_id: str) -> bool:
    data = load_data()
    data["drafts"] = [d for d in data.get("drafts", []) if d.get("id") != draft_id]
    return save_data(data)
