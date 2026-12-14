"""
services/naver_api.py — 네이버 API 모음
- 검색광고 키워드도구(검색량), 블로그·뉴스·지역 검색, 데이터랩 트렌드, 구글 트렌드 RSS
- 내 블로그 RSS, 블로그 검색 순위 확인, 팩트체크용 검색 요약
- NAVER API HUB(2026.7~ 새 키)와 개발자센터(예전 키) 둘 다 지원
"""
import base64
import hashlib
import hmac
import html
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta

import requests
import streamlit as st


def _num(v) -> int:
    """검색광고 API는 검색량이 적으면 '< 10' 문자열을 줍니다."""
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).replace(",", "").strip()
    if s.startswith("<"):
        return 5
    try:
        return int(float(s))
    except ValueError:
        return 0


@st.cache_data(ttl=3600, show_spinner=False)
def searchad_related(hints: tuple, customer_id: str, access: str, secret_key: str) -> list:
    """네이버 검색광고 키워드도구: 연관 키워드 + 월간 검색량 + 광고 경쟁도"""
    uri = "/keywordstool"
    rows = []
    for i in range(0, len(hints), 5):  # 한 번에 시드 5개까지
        chunk = [h.replace(" ", "") for h in hints[i:i + 5] if h.strip()]
        if not chunk:
            continue
        ts = str(int(time.time() * 1000))
        msg = f"{ts}.GET.{uri}"
        sig = base64.b64encode(
            hmac.new(secret_key.encode(), msg.encode(), hashlib.sha256).digest()
        ).decode()
        headers = {
            "X-Timestamp": ts, "X-API-KEY": access,
            "X-Customer": str(customer_id), "X-Signature": sig,
        }
        r = requests.get(
            "https://api.searchad.naver.com" + uri,
            params={"hintKeywords": ",".join(chunk), "showDetail": "1"},
            headers=headers, timeout=15,
        )
        r.raise_for_status()
        for k in r.json().get("keywordList", []):
            pc, mo = _num(k.get("monthlyPcQcCnt")), _num(k.get("monthlyMobileQcCnt"))
            rows.append({
                "키워드": k.get("relKeyword", ""),
                "PC": pc, "모바일": mo, "월간검색량": pc + mo,
                "광고경쟁도": k.get("compIdx", "-"),
            })
        time.sleep(0.3)
    return rows


# 네이버 검색·데이터랩 키는 2026년 7월 말부터 'NAVER API HUB'(네이버 클라우드)에서 새로 발급돼요.
# 그 전에 개발자센터에서 받은 키도 당분간 쓸 수 있어서 둘 다 지원합니다.
NAVER_ENDPOINTS = {
    "hub": {"blog": "https://naverapihub.apigw.ntruss.com/search/v1/blog",
            "news": "https://naverapihub.apigw.ntruss.com/search/v1/news",
            "local": "https://naverapihub.apigw.ntruss.com/search/v1/local",
            "trend": "https://naverapihub.apigw.ntruss.com/search-trend/v1/search",
            "id": "X-NCP-APIGW-API-KEY-ID", "secret": "X-NCP-APIGW-API-KEY"},
    "legacy": {"blog": "https://openapi.naver.com/v1/search/blog.json",
               "news": "https://openapi.naver.com/v1/search/news.json",
               "local": "https://openapi.naver.com/v1/search/local.json",
               "trend": "https://openapi.naver.com/v1/datalab/search",
               "id": "X-Naver-Client-Id", "secret": "X-Naver-Client-Secret"},
}


@st.cache_data(ttl=900, show_spinner=False)
def probe_kind(cid: str, csec: str, preferred: str = "hub") -> tuple:
    """키가 어느 쪽(API HUB / 개발자센터)에서 통하는지 블로그 검색 1건으로 확인 → (통하는 쪽 또는 "", {쪽: 결과})
    고른 쪽이 401 등으로 막히면 다른 쪽을 시도해요. 15분 동안 결과를 기억해요."""
    results = {}
    for k in [preferred] + [x for x in ("hub", "legacy") if x != preferred]:
        try:
            r = requests.get(NAVER_ENDPOINTS[k]["blog"], params={"query": "맛집", "display": 1},
                             headers=naver_headers(k, cid, csec), timeout=8)
        except Exception as e:
            results[k] = f"연결 실패 {type(e).__name__}"
            continue
        if r.status_code == 200:
            results[k] = 200
            return k, results
        results[k] = r.status_code
    return "", results


def naver_headers(kind: str, cid: str, csec: str) -> dict:
    ep = NAVER_ENDPOINTS[kind]
    return {ep["id"]: cid, ep["secret"]: csec}


@st.cache_data(ttl=3600, show_spinner=False)
def blog_search(query: str, cid: str, csec: str, display: int = 10, kind: str = "hub") -> dict:
    """네이버 블로그 검색: 전체 문서수 + 상위 글 제목"""
    r = requests.get(
        NAVER_ENDPOINTS[kind]["blog"],
        params={"query": query, "display": display, "sort": "sim"},
        headers=naver_headers(kind, cid, csec),
        timeout=10,
    )
    r.raise_for_status()
    j = r.json()
    clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s or ""))
    return {
        "total": j.get("total", 0),
        "items": [{"title": clean(it.get("title")), "desc": clean(it.get("description")),
                   "link": it.get("link"), "date": it.get("postdate", "")} for it in j.get("items", [])],
    }


@st.cache_data(ttl=1800, show_spinner=False)
def naver_sources(query: str, cid: str, csec: str, kind: str = "hub") -> list:
    """정보성 글 재료: 최신 뉴스 10개 + 블로그 10개. 한쪽이 막혀도 나머지는 가져와요."""
    clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()
    out, errors = [], []
    for src, sort in (("news", "date"), ("blog", "sim")):
        try:
            r = requests.get(NAVER_ENDPOINTS[kind][src],
                             params={"query": query, "display": 10, "sort": sort},
                             headers=naver_headers(kind, cid, csec), timeout=10)
            r.raise_for_status()
        except requests.HTTPError as e:
            errors.append(f"{'뉴스' if src == 'news' else '블로그'} 검색 {e.response.status_code}")
            continue
        for it in r.json().get("items", []):
            d = it.get("pubDate") or it.get("postdate") or ""
            if src == "news" and d:
                try:
                    d = datetime.strptime(d[:16], "%a, %d %b %Y").strftime("%Y-%m-%d")
                except ValueError:
                    d = d[:16]
            elif len(d) == 8:
                d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            out.append({"종류": "뉴스" if src == "news" else "블로그", "제목": clean(it.get("title")),
                        "요약": clean(it.get("description")), "날짜": d,
                        "링크": it.get("originallink") or it.get("link", "")})
    if errors and not out:
        raise RuntimeError(" / ".join(errors) + " — API HUB Application에 '뉴스 검색'·'블로그 검색'이 추가돼 있는지 확인하세요.")
    if errors:
        out.insert(0, {"_warning": " / ".join(errors)})
    return out


@st.cache_data(ttl=3600, show_spinner=False)
def naver_local(query: str, cid: str, csec: str, kind: str = "hub") -> list:
    """네이버 지역 검색: 가게 이름 → 주소·카테고리 후보 (최대 5개). 전화번호는 API가 주지 않아요."""
    clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()
    r = requests.get(NAVER_ENDPOINTS[kind]["local"], params={"query": query, "display": 5},
                     headers=naver_headers(kind, cid, csec), timeout=10)
    r.raise_for_status()
    return [{"이름": clean(it.get("title")), "카테고리": it.get("category", ""),
             "도로명주소": it.get("roadAddress", ""), "지번주소": it.get("address", ""),
             "전화": it.get("telephone", ""), "링크": it.get("link", "")} for it in r.json().get("items", [])]


@st.cache_data(ttl=3600, show_spinner=False)
def datalab_growth(keywords: tuple, cid: str, csec: str, kind: str = "hub") -> dict:
    """네이버 데이터랩: 최근 7일 평균 ÷ 그 이전 28일 평균 = 상승률"""
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=34)
    out = {}
    for i in range(0, len(keywords), 5):  # 한 번에 키워드 그룹 5개까지
        chunk = keywords[i:i + 5]
        body = {
            "startDate": start.isoformat(), "endDate": end.isoformat(), "timeUnit": "date",
            "keywordGroups": [{"groupName": k, "keywords": [k]} for k in chunk],
        }
        r = requests.post(
            NAVER_ENDPOINTS[kind]["trend"],
            headers={**naver_headers(kind, cid, csec), "Content-Type": "application/json"},
            data=json.dumps(body), timeout=15,
        )
        r.raise_for_status()
        for res in r.json().get("results", []):
            ratios = [d["ratio"] for d in res.get("data", [])]
            if len(ratios) < 10:
                out[res["title"]] = None
                continue
            recent = sum(ratios[-7:]) / 7
            prev = sum(ratios[:-7]) / max(len(ratios[:-7]), 1)
            out[res["title"]] = round(recent / prev, 2) if prev > 0 else None
        time.sleep(0.2)
    return out


@st.cache_data(ttl=1800, show_spinner=False)
def google_trends_kr() -> list:
    """구글 트렌드 '지금 뜨는 검색어' (한국) RSS"""
    r = requests.get("https://trends.google.com/trending/rss?geo=KR", timeout=10)
    r.raise_for_status()
    ns = {"ht": "https://trends.google.com/trending/rss"}
    root = ET.fromstring(r.content)
    out = []
    for item in root.iter("item"):
        news = item.find("ht:news_item", ns)
        out.append({
            "키워드": item.findtext("title", ""),
            "검색량": item.findtext("ht:approx_traffic", "", ns),
            "관련 뉴스": news.findtext("ht:news_item_title", "", ns) if news is not None else "",
        })
    return out


@st.cache_data(ttl=1800, show_spinner=False)
def blog_rss(blog_id: str) -> list:
    """내 블로그 최근 글 (네이버 RSS) — 제목·링크·날짜·요약·태그"""
    r = requests.get(f"https://rss.blog.naver.com/{blog_id}.xml", timeout=10,
                     headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    root = ET.fromstring(r.content)
    clean = lambda s: html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()
    out = []
    for it in root.iter("item"):
        d = it.findtext("pubDate", "")
        try:
            d = datetime.strptime(d[:16], "%a, %d %b %Y").strftime("%Y-%m-%d")
        except ValueError:
            pass
        out.append({"title": clean(it.findtext("title")), "link": it.findtext("link", ""),
                    "date": d, "desc": clean(it.findtext("description")), "tags": it.findtext("tag", "")})
    return out


def post_no(url: str) -> str:
    m = re.search(r"(?:logNo=|/)(\d{9,})", url or "")
    return m.group(1) if m else ""


def check_rank(kw: str, blog_id: str, url: str, cid: str, csec: str, kind: str):
    """네이버 블로그 검색(정확도순) 상위 100개 중 내 글 순위. 없으면 None"""
    r = requests.get(NAVER_ENDPOINTS[kind]["blog"], params={"query": kw, "display": 100, "sort": "sim"},
                     headers=naver_headers(kind, cid, csec), timeout=15)
    r.raise_for_status()
    no = post_no(url)
    for i, it in enumerate(r.json().get("items", []), 1):
        link = (it.get("link") or "") + " " + (it.get("bloggerlink") or "")
        if no and no in link:
            return i
        if not no and blog_id and blog_id.lower() in link.lower():
            return i
    return None


@st.cache_data(ttl=3600, show_spinner=False)
def _short_date(v: str) -> str:
    """'Mon, 30 Nov 2026 10:00:00 +0900' / '20261130' → '2026-11-30'"""
    v = (v or "").strip()
    if re.fullmatch(r"\d{8}", v):
        return f"{v[:4]}-{v[4:6]}-{v[6:]}"
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(v).strftime("%Y-%m-%d")
    except Exception:
        return ""


def verify_snippets(query: str, cid: str, csec: str, kind: str) -> list:
    clean = lambda x: html.unescape(re.sub(r"<[^>]+>", "", x or "")).strip()
    out = []
    for src, sort, n in (("news", "sim", 6), ("blog", "sim", 4)):
        try:
            r = requests.get(NAVER_ENDPOINTS[kind][src], params={"query": query, "display": n, "sort": sort},
                             headers=naver_headers(kind, cid, csec), timeout=10)
            r.raise_for_status()
            for it in r.json().get("items", []):
                out.append({"title": clean(it.get("title")), "desc": clean(it.get("description")),
                            "link": it.get("originallink") or it.get("link", ""),
                            "date": _short_date(it.get("pubDate") or it.get("postdate") or "")})
        except Exception:
            continue
    return out


# ════════════════════════════════════════════════════════════════
# 블로그 문서수 + 상위 10개 글 날짜 병렬 조회 (주제 발굴 탭 최대 40개 키워드)
# ════════════════════════════════════════════════════════════════
_TOTAL_CACHE: dict = {}          # (kind, 키워드) → (저장 시각, {문서수, 상위글 날짜})  · 서버 메모리에 1시간 보관
_TOTAL_LOCK = threading.Lock()
_TOTAL_TTL = 3600


def blog_stats_raw(query: str, cid: str, csec: str, kind: str = "hub") -> dict:
    """블로그 전체 문서수 + 상위 10개 글 작성일 (한 번 호출로 둘 다).
    스레드 안에서 부르므로 Streamlit 기능은 쓰지 않아요."""
    key = (kind, query)
    with _TOTAL_LOCK:
        hit = _TOTAL_CACHE.get(key)
    if hit and time.time() - hit[0] < _TOTAL_TTL:
        return hit[1]
    last = None
    for attempt in range(3):                      # 초당 호출 한도(429)면 잠깐 쉬고 다시
        r = requests.get(NAVER_ENDPOINTS[kind]["blog"], params={"query": query, "display": 10, "sort": "sim"},
                         headers=naver_headers(kind, cid, csec), timeout=10)
        if r.status_code == 429 and attempt < 2:
            last = r
            time.sleep(0.6 * (attempt + 1))
            continue
        r.raise_for_status()
        j = r.json()
        items = j.get("items", [])
        clean = lambda x: html.unescape(re.sub(r"<[^>]+>", "", x or "")).strip()
        stats = {"total": int(j.get("total", 0)),
                 "dates": [it.get("postdate", "") for it in items],
                 "titles": [clean(it.get("title")) for it in items],
                 "links": [it.get("link", "") for it in items]}
        with _TOTAL_LOCK:
            _TOTAL_CACHE[key] = (time.time(), stats)
        return stats
    last.raise_for_status()
    return {"total": 0, "dates": []}


def blog_stats_parallel(keywords: list, cid: str, csec: str, kind: str = "hub",
                        on_progress=None, max_workers: int = 5) -> tuple:
    """키워드 여러 개의 문서수·상위글 날짜를 동시에 5개씩 조회 → ({키워드: stats|None}, 첫 오류|None)
    on_progress(끝난 개수, 전체 개수, 키워드)는 메인 스레드에서 불러요 (진행률 표시용)."""
    out, first_err = {}, None
    kws = list(dict.fromkeys(keywords))
    if not kws:
        return out, None
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(blog_stats_raw, k, cid, csec, kind): k for k in kws}
        for done_n, fut in enumerate(as_completed(futs), 1):
            k = futs[fut]
            try:
                out[k] = fut.result()
            except Exception as e:
                out[k] = None
                first_err = first_err or e
            if on_progress:
                on_progress(done_n, len(kws), k)
    return out, first_err


def my_recent_posts(blog_id: str) -> list:
    """내 블로그 최근 글. 실패하면 이번 접속 동안은 다시 시도하지 않아요 (화면이 느려지지 않게)"""
    if not blog_id or st.session_state.get("_rss_failed") == blog_id:
        return []
    try:
        return blog_rss(blog_id)
    except Exception:
        st.session_state["_rss_failed"] = blog_id
        return []
