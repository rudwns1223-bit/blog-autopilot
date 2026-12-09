"""
블로그 오토파일럿 — 네이버 블로그 황금 키워드 발굴 + 원고 초안 생성기
------------------------------------------------------------------
1) 주제 발굴 : 시드 키워드 → 연관 키워드(검색광고 API) → 블로그 문서수(검색 API)
               → 최근 상승률(데이터랩) → 점수화해서 "지금 쓰면 노출되기 쉬운" 키워드 추천
2) 원고 작성 : 선택한 키워드 + 내 경험 메모 → 네이버 블로그용 원고 초안(제목 5개·본문·해시태그)
3) 품질 검사 : 글자수 / 키워드 반복 / AI 말투 / 직접 채울 빈칸 체크

API 키가 하나도 없어도 '데모 모드'로 화면과 흐름을 먼저 확인할 수 있습니다.
"""

import base64
import hashlib
import hmac
import html
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="블로그 오토파일럿", page_icon="📝", layout="wide")

# ════════════════════════════════════════════════════════════════
# 디자인: noori_world 블로그 톤 — 따뜻한 크림 + 테라코타
# ════════════════════════════════════════════════════════════════
try:
    import streamlit_shadcn_ui as ui   # shadcn/ui 컴포넌트 (없으면 아래 HTML 카드로 대신)
    HAS_SHADCN = True
except Exception:
    ui = None
    HAS_SHADCN = False

C = {"bg": "#FAF5EC", "surface": "#FFFDF8", "sand": "#F3EADB", "line": "#E8DCC8", "ink": "#3B2F27",
     "muted": "#8A7765", "accent": "#C8693F", "accent_soft": "#F6E3D6", "olive": "#6B8E4E"}

st.markdown(f"""
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css');
html, body, [class*="st-"], .stApp, button, input, textarea, select {{
  font-family: 'Pretendard Variable', Pretendard, -apple-system, sans-serif !important;
}}
[data-testid="stIconMaterial"], .material-symbols-rounded, [class*="material-symbols"] {{
  font-family: 'Material Symbols Rounded' !important;
}}
.stApp {{ background: {C['bg']}; color: {C['ink']}; }}
.block-container {{ padding-top: 2.2rem; max-width: 1280px; }}
header[data-testid="stHeader"] {{ background: transparent; }}

/* shadcn 컴포넌트 색을 블로그 톤으로 */
.stBidiComponentIsolated {{
  --background:{C['bg']}; --foreground:{C['ink']}; --card:{C['surface']}; --card-foreground:{C['ink']};
  --popover:{C['surface']}; --popover-foreground:{C['ink']};
  --primary:{C['accent']}; --primary-foreground:#fff; --secondary:{C['sand']}; --secondary-foreground:#5A4636;
  --muted:{C['sand']}; --muted-foreground:{C['muted']}; --accent:{C['accent_soft']}; --accent-foreground:{C['ink']};
  --border:{C['line']}; --input:{C['line']}; --ring:{C['accent']}; --radius:14px;
  --font-sans:'Pretendard Variable', Pretendard, sans-serif;
}}

/* 사이드바 */
section[data-testid="stSidebar"] {{ background: {C['sand']}; border-right: 1px solid {C['line']}; }}

/* 탭: 알약 모양 */
.stTabs [role="tablist"] {{ gap: 6px; background: {C['sand']}; padding: 6px; border-radius: 999px;
  width: fit-content; border: none; }}
.stTabs [role="tab"] {{ border-radius: 999px; padding: 8px 18px; color: {C['muted']}; font-weight: 600; border: none; }}
.stTabs [role="tab"][aria-selected="true"] {{ background: {C['surface']}; box-shadow: 0 1px 3px rgba(59,47,39,.10); }}
.stTabs [role="tab"][aria-selected="true"] p {{ color: {C['accent']}; font-weight: 700; }}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{ display: none; }}
.stTabs [role="tab"]::after, .stTabs [role="tab"]::before {{ display: none !important; }}
.stTabs [role="tab"] {{ border-bottom: none !important; box-shadow: none; }}
.stTabs [role="tab"][aria-selected="true"] {{ box-shadow: 0 1px 3px rgba(59,47,39,.10) !important; }}

/* 버튼 */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 12px; border: 1px solid {C['line']}; background: {C['surface']}; color: {C['ink']};
  font-weight: 600; transition: all .15s ease;
}}
.stButton > button:hover, .stDownloadButton > button:hover {{ border-color: {C['accent']}; color: {C['accent']}; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{
  background: {C['accent']}; border-color: {C['accent']}; color: #fff; box-shadow: 0 2px 8px rgba(200,105,63,.25);
}}
.stButton > button[kind="primary"]:hover {{ background: #B45B34; color: #fff; }}

/* 입력칸 */
.stTextInput input, .stTextArea textarea, .stNumberInput input, [data-baseweb="select"] > div {{
  background: {C['surface']} !important; border-radius: 10px !important;
}}
[data-testid="stFileUploaderDropzone"] {{ background: {C['surface']}; border: 1.5px dashed {C['line']}; border-radius: 14px; }}

/* 카드형 묶음: 펼치기, 테두리 컨테이너, 폼 */
[data-testid="stExpander"] details, [data-testid="stForm"] {{
  background: {C['surface']}; border: 1px solid {C['line']} !important; border-radius: 14px;
}}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 14px; }}

/* 원고 복사 박스 */
[data-testid="stCode"] pre, .stCode pre {{
  background: {C['surface']} !important; border: 1px solid {C['line']}; border-radius: 12px;
  font-family: 'Pretendard Variable', Pretendard, sans-serif !important; line-height: 1.8;
}}
[data-testid="stCode"] code {{ font-family: inherit !important; color: {C['ink']}; }}

/* 알림 상자 */
[data-testid="stAlert"] {{ border-radius: 12px; }}

/* 제목 */
h1, h2, h3, h4 {{ color: {C['ink']}; letter-spacing: -0.02em; }}
h4 {{ font-weight: 700; margin-top: 1.2rem; }}

/* 헤더 */
.np-hero {{ display:flex; align-items:center; justify-content:space-between; gap:16px;
  background: linear-gradient(135deg, {C['surface']} 0%, {C['accent_soft']} 100%);
  border:1px solid {C['line']}; border-radius:20px; padding:22px 28px; margin-bottom:18px; }}
.np-hero h1 {{ font-size:1.9rem; font-weight:800; margin:0; padding:0; }}
.np-hero p {{ margin:6px 0 0; color:{C['muted']}; font-size:.95rem; }}
.np-chip {{ display:inline-block; background:{C['surface']}; border:1px solid {C['line']}; color:{C['accent']};
  border-radius:999px; padding:4px 12px; font-size:.8rem; font-weight:700; white-space:nowrap; }}
.np-card {{ background:{C['surface']}; border:1px solid {C['line']}; border-radius:14px; padding:14px 16px; height:100%; }}
.np-card .l {{ color:{C['muted']}; font-size:.8rem; }}
.np-card .v {{ font-size:1.15rem; font-weight:800; margin:4px 0; color:{C['ink']}; }}
.np-card .d {{ color:{C['muted']}; font-size:.8rem; }}
.np-status {{ display:flex; flex-direction:column; gap:6px; font-size:.88rem; }}
.np-dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:8px; }}
</style>
""", unsafe_allow_html=True)


def kpi_card(label: str, value, desc: str = "", key: str = None):
    """shadcn 지표 카드 (패키지가 없으면 같은 모양의 HTML 카드)"""
    if HAS_SHADCN:
        try:
            ui.metric_card(label, str(value), description=desc or None, key=key, size="sm")
            return
        except Exception:
            pass
    st.markdown(f'<div class="np-card"><div class="l">{html.escape(label)}</div>'
                f'<div class="v">{html.escape(str(value))}</div><div class="d">{html.escape(desc)}</div></div>',
                unsafe_allow_html=True)


def badge_row(items: list, key: str = None):
    """[(텍스트, 'default'|'secondary'|'outline'|'destructive')] 배지 줄"""
    if HAS_SHADCN:
        try:
            ui.badges(items, key=key)
            return
        except Exception:
            pass
    st.markdown(" ".join(f'<span class="np-chip">{html.escape(t)}</span>' for t, _ in items), unsafe_allow_html=True)


# ════════════════════════════════════════════════════════════════
# 0. 설정값 · 시즌 시드
# ════════════════════════════════════════════════════════════════

GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash"]
GEMINI_FALLBACK = "gemini-3.5-flash-lite"
IMAGE_MODELS = ["gemini-3.1-flash-lite-image", "gemini-3.1-flash-image", "gemini-nano-banana-2.1"]
GROQ_MODELS = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]
CLAUDE_MODELS = ["claude-sonnet-5-5", "claude-haiku-5-5"]

# 월별 맛집·카페 시즌 시드 (지역명을 넣으면 '지역+시드'로 조합됩니다)
FOOD_SEASON_SEEDS = {
    1: ["방어회", "굴국밥", "신년 모임", "설날 선물", "딸기 디저트", "곰탕"],
    2: ["딸기뷔페", "발렌타인 디저트", "졸업식 외식", "샤브샤브", "꼬막비빔밥", "주꾸미"],
    3: ["주꾸미", "도다리쑥국", "봄 브런치", "벚꽃 카페", "입학 외식", "냉이"],
    4: ["벚꽃 맛집", "피크닉 도시락", "봄나들이 카페", "멍게", "루프탑 카페", "브런치"],
    5: ["어버이날 외식", "가정의달 한정식", "루프탑", "야장", "애플망고 빙수", "테라스 카페"],
    6: ["빙수", "냉면", "콩국수", "물회", "야장 맛집", "수박 주스"],
    7: ["삼계탕", "복날", "냉면", "물회", "빙수", "장어"],
    8: ["보양식", "장어", "냉모밀", "휴가 맛집", "빙수", "막국수"],
    9: ["전어", "대하", "추석 선물", "꽃게", "가을 카페", "송편"],
    10: ["대하구이", "꽃게찜", "단풍 카페", "할로윈 디저트", "새우", "가을 브런치"],
    11: ["방어", "굴보쌈", "과메기", "빼빼로", "수능 끝 맛집", "어묵탕"],
    12: ["방어회", "크리스마스 케이크", "연말 모임", "딸기 디저트", "굴찜", "송년회"],
}

CATEGORY_SEEDS = {
    "맛집·카페": None,  # 월별 시즌 시드 사용
    "여행·나들이": ["국내여행", "당일치기", "가볼만한곳", "축제", "캠핑", "호캉스"],
    "생활정보·꿀팁": ["연말정산", "대청소", "다이어트 식단", "살림템", "절약", "정부지원금"],
}

AI_TONE_PATTERNS = [
    "알아보겠습니다", "알아볼까요", "살펴보겠습니다", "살펴볼까요", "결론적으로", "요약하자면",
    "마무리하며", "도움이 되셨길", "도움이 되었으면", "것이 중요합니다", "다양한", "완벽한",
    "최고의 선택", "놓치지 마세요", "에 대해 이야기", "이번 포스팅에서는", "오늘은 .{1,20}에 대해",
    "만족스러운 경험", "잊지 못할", "특별한 경험", "강력 추천합니다",
    "이야기꽃", "온기가 채워", "묵직한 존재감", "중복으로 먹일", "포근한 성탄", "행복한 연말 만드",
    "코끝을 강타", "입안이 리셋", "감탄했답니다", "준비돼 있답니다", "보상해 주었답니다",
    "풍미가 폭발", "입안 가득 퍼지", "환상적인", "황홀한", "미각을 자극", "오감을 만족",
]


class EmptyResult(Exception):
    pass


def secret(name: str, default: str = "") -> str:
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


# ════════════════════════════════════════════════════════════════
# 1. 외부 API
# ════════════════════════════════════════════════════════════════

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


# 마지막 AI 호출 정보 (실제 쓴 모델, Google 검색 출처 등) — 화면 안내용
LLM_META = {}


RETRY_CODES = {429, 500, 502, 503, 504, 529}   # 한도 초과 + 서버 붐빔(일시적)


def _post_with_retry(do_request, label: str, retries: int = 2):
    """무료 한도(429)·서버 붐빔(503 등)이면 몇 초 쉬고 최대 2번 더 시도"""
    for attempt in range(retries + 1):
        r = do_request()
        if r.status_code not in RETRY_CODES or attempt == retries:
            return r
        why = "무료 한도에 걸렸어요" if r.status_code == 429 else "서버가 붐벼요"
        wait = 4 + attempt * 2
        st.toast(f"⏳ {label} {why}. {wait}초 뒤 다시 시도할게요 ({attempt + 1}/{retries})")
        time.sleep(wait)
    return r


def _gemini_once(model, api_key, system, user, temperature, max_tokens, images, search):
    parts = [{"text": user}]
    for name, b64 in images or []:
        parts.append({"text": f"[사진 파일명: {name}]"})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    if search:
        body["tools"] = [{"google_search": {}}]
    return _post_with_retry(lambda: requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=body, timeout=180), f"Gemini({model})", retries=0 if search else 2)


def _gemini(model, api_key, system, user, temperature, max_tokens, images, search, fallback):
    tries = [(model, search)]
    if search:
        tries.append((model, False))            # Google 검색 한도가 막히면 검색 없이
    if fallback and model != GEMINI_FALLBACK:
        tries.append((GEMINI_FALLBACK, False))  # 그래도 막히면 가벼운 모델로
    r = None
    for m, srch in tries:
        r = _gemini_once(m, api_key, system, user, temperature, max_tokens, images, srch)
        if r.status_code in RETRY_CODES:
            continue
        break
    if r.status_code >= 400:
        raise RuntimeError(f"Gemini 오류 {r.status_code}: {r.text[:300]}")
    j = r.json()
    cands = j.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini가 답을 주지 않았어요: {json.dumps(j.get('promptFeedback', {}), ensure_ascii=False)[:200]}")
    cand = cands[0]
    text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []) if not p.get("thought"))
    chunks = cand.get("groundingMetadata", {}).get("groundingChunks", []) or []
    LLM_META.update({
        "model": m, "search_requested": search, "search_used": srch,
        "sources": [{"title": c["web"].get("title", ""), "uri": c["web"].get("uri", "")}
                    for c in chunks if "web" in c],
    })
    return text


def call_llm(provider: str, model: str, api_key: str, system: str, user: str,
             temperature: float = 0.5, max_tokens: int = 6000, images: list = None,
             search: bool = False, fallback: bool = True) -> str:
    LLM_META.clear()
    LLM_META.update({"model": model, "search_requested": search, "search_used": False, "sources": []})
    if provider == "Gemini":
        return _gemini(model, api_key, system, user, temperature, max_tokens, images, search, fallback)
    if provider == "Groq":
        body = {
            "model": model, "temperature": temperature, "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        if model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "medium"
        r = _post_with_retry(lambda: requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=body, timeout=120), "Groq")
        if r.status_code >= 400:
            raise RuntimeError(f"Groq 오류 {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"] or ""
    # Claude
    content = [{"type": "text", "text": user}]
    for name, b64 in images or []:
        content += [{"type": "text", "text": f"[사진 파일명: {name}]"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}}]
    r = _post_with_retry(lambda: requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": max_tokens, "temperature": temperature,
              "system": system, "messages": [{"role": "user", "content": content}]},
        timeout=120), "Claude")
    if r.status_code >= 400:
        raise RuntimeError(f"Claude 오류 {r.status_code}: {r.text[:300]}")
    return "".join(b.get("text", "") for b in r.json().get("content", []))


def prepare_images(files) -> list:
    """업로드 사진 → 긴 변 1600px·품질 85 JPEG(base64)로 줄여 전송"""
    from PIL import Image, ImageOps
    import io
    out = []
    for f in files or []:
        try:
            im = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
            im.thumbnail((1600, 1600))   # 메뉴판·키오스크·안내문 글자가 뭉개지지 않게
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=85)
            out.append((f.name, base64.b64encode(buf.getvalue()).decode()))
        except Exception:
            continue
    return out


# ════════════════════════════════════════════════════════════════
# 1-1. 보관함 저장 · 내 블로그 RSS · 순위 확인
# ════════════════════════════════════════════════════════════════

BLOG_ID = secret("BLOG_ID", "noori_world")
DATA_REPO = secret("DATA_REPO")          # 예: rudwns1223-bit/blog-data  (반드시 비공개 저장소)
GITHUB_TOKEN = secret("GITHUB_TOKEN")
DATA_PATH = "blog_autopilot_data.json"
EMPTY_DATA = {"posts": [], "plans": []}


def _gh_headers():
    return {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}


def store_mode() -> str:
    return "github" if (DATA_REPO and GITHUB_TOKEN) else "session"


def load_data() -> dict:
    """보관함 데이터 읽기 (한 번 읽으면 세션에 보관)"""
    if "_data" in st.session_state:
        return st.session_state["_data"]
    data = json.loads(json.dumps(EMPTY_DATA))
    if store_mode() == "github":
        try:
            r = requests.get(f"https://api.github.com/repos/{DATA_REPO}/contents/{DATA_PATH}",
                             headers=_gh_headers(), timeout=15)
            if r.status_code == 200:
                j = r.json()
                data = json.loads(base64.b64decode(j["content"]).decode("utf-8"))
                st.session_state["_data_sha"] = j["sha"]
            elif r.status_code != 404:
                st.session_state["_store_error"] = f"보관함 불러오기 실패 ({r.status_code}): {r.text[:150]}"
        except Exception as e:
            st.session_state["_store_error"] = f"보관함 불러오기 실패: {e}"
    for k, v in EMPTY_DATA.items():
        data.setdefault(k, list(v))
    st.session_state["_data"] = data
    return data


def save_data(data: dict) -> bool:
    st.session_state["_data"] = data
    if store_mode() != "github":
        return True
    body = {"message": f"보관함 업데이트 {datetime.now():%Y-%m-%d %H:%M}",
            "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode()).decode()}
    if st.session_state.get("_data_sha"):
        body["sha"] = st.session_state["_data_sha"]
    try:
        r = requests.put(f"https://api.github.com/repos/{DATA_REPO}/contents/{DATA_PATH}",
                         headers=_gh_headers(), json=body, timeout=20)
        if r.status_code in (200, 201):
            st.session_state["_data_sha"] = r.json()["content"]["sha"]
            st.session_state.pop("_store_error", None)
            return True
        st.session_state["_store_error"] = f"보관함 저장 실패 ({r.status_code}): {r.text[:150]}"
    except Exception as e:
        st.session_state["_store_error"] = f"보관함 저장 실패: {e}"
    return False


def new_post_record(post: dict, kw: str, kind: str, extra: dict = None) -> dict:
    return {
        "id": datetime.now().strftime("%Y%m%d%H%M%S%f"),
        "created": date.today().isoformat(), "kind": kind, "keyword": kw,
        "title": (post.get("제목목록") or [kw])[0], "titles": post.get("제목목록", []),
        "body": post.get("본문", ""), "tags": post.get("해시태그", ""),
        "status": "초안", "url": "", "planned": "", "ranks": [], **(extra or {}),
    }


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


def my_recent_posts() -> list:
    """실패하면 이번 접속 동안은 다시 시도하지 않아요 (화면이 느려지지 않게)"""
    if not BLOG_ID or st.session_state.get("_rss_failed"):
        return []
    try:
        return blog_rss(BLOG_ID)
    except Exception:
        st.session_state["_rss_failed"] = True
        return []


def used_keywords() -> dict:
    """이미 쓴 키워드 → 글 제목 (보관함 + 내 블로그 최근 글 제목)"""
    used = {}
    for p in load_data()["posts"]:
        if p.get("keyword"):
            used[p["keyword"].replace(" ", "")] = p.get("title", "")
    for r in my_recent_posts():
        used.setdefault("__title__" + r["title"], r["title"])
    return used


def already_written(kw: str, used: dict) -> str:
    k = kw.replace(" ", "")
    if k in used:
        return used[k]
    for key, title in used.items():
        if key.startswith("__title__") and k and k in title.replace(" ", ""):
            return title
    return ""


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


# ════════════════════════════════════════════════════════════════
# 2. 점수 계산
# ════════════════════════════════════════════════════════════════

def score_row(vol: int, docs, growth) -> tuple:
    """100점 만점: 검색량 40 + 경쟁 낮음 40 + 상승세 20"""
    v = min(math.log10(max(vol, 1)) / 5, 1) * 40  # 10만 이상이면 만점
    if docs is None or vol == 0:
        c = 12
        ratio = None
    else:
        ratio = docs / vol
        c = 40 if ratio < 0.5 else 32 if ratio < 1 else 24 if ratio < 3 else 14 if ratio < 10 else 5
    g = 10 if growth is None else max(0, min((growth - 0.9) * 40, 20))
    total = round(v + c + g)
    grade = "S" if total >= 75 else "A" if total >= 62 else "B" if total >= 48 else "C"
    return total, grade, (round(ratio, 2) if ratio is not None else None)


# ════════════════════════════════════════════════════════════════
# 3. 데모 데이터 (API 키 없이 흐름 확인용)
# ════════════════════════════════════════════════════════════════

def demo_keywords(seeds: list) -> list:
    import random
    rnd = random.Random("|".join(seeds))
    tails = ["", " 맛집", " 추천", " 가격", " 후기", " 웨이팅", " 예약", " 주차", " 메뉴", " 포장"]
    rows = []
    for s in seeds:
        for t in tails:
            kw = (s + t).strip()
            vol = int(rnd.lognormvariate(8.3, 1.2))
            pc = int(vol * rnd.uniform(0.1, 0.3))
            rows.append({"키워드": kw, "PC": pc, "모바일": vol - pc, "월간검색량": vol,
                         "광고경쟁도": rnd.choice(["낮음", "중간", "높음"]),
                         "_docs": int(vol * rnd.uniform(0.2, 12)),
                         "_growth": round(rnd.uniform(0.7, 1.9), 2)})
    return rows


DEMO_TRENDS = [
    {"키워드": "크리스마스 케이크 예약", "검색량": "20,000+", "관련 뉴스": "(데모) 호텔 케이크 사전예약 시작"},
    {"키워드": "방어회 제철", "검색량": "10,000+", "관련 뉴스": "(데모) 대방어 시세 상승"},
    {"키워드": "첫눈", "검색량": "50,000+", "관련 뉴스": "(데모) 서울 첫눈 관측"},
    {"키워드": "연말정산 미리보기", "검색량": "20,000+", "관련 뉴스": "(데모) 연말정산 미리보기 서비스 오픈"},
]


def demo_post(kw: str) -> str:
    return f"""===제목===
1. {kw} 다녀왔어요, 웨이팅 30분 해도 괜찮았던 이유
2. {kw} 솔직 후기｜메뉴·가격·주차 한 번에 정리
3. {kw} 처음 가는 분들 이것만 알고 가세요
4. {kw} 두 명이서 4만 원대로 배부르게 먹은 후기
5. {kw} 재방문 의사 있는지 솔직하게 말해볼게요
===본문===
(데모 모드 예시 원고입니다. AI 키를 넣으면 실제 원고가 만들어져요.)

{kw} 찾다가 동네 친구 추천으로 다녀왔어요.
결론부터 말하면 [✍️ 직접 채우기: 한 줄 총평]이었어요.

[📷 사진: 가게 외관 정면]

▶ 위치랑 가는 길
[✍️ 직접 확인: 주소 / 가까운 역 / 도보 몇 분]
골목 안쪽이라 처음엔 조금 헤맸어요.

[📷 사진: 입구 간판]

▶ 메뉴랑 가격
[✍️ 직접 확인: 대표 메뉴 + 가격]

[📷 사진: 메뉴판]

▶ 직접 먹어본 맛
[✍️ 직접 채우기: 첫입 느낌, 식감, 양]

[📷 사진: 대표 메뉴 클로즈업]

▶ 방문 전에 알아두면 좋은 점
- 웨이팅: [✍️ 직접 확인]
- 주차: [✍️ 직접 확인]

📍 방문 정보 요약
- 주소: [✍️ 직접 확인]
- 영업시간: [✍️ 직접 확인]
- 주차: [✍️ 직접 확인]
===해시태그===
#{kw.replace(' ', '')} #맛집추천 #내돈내산 #솔직후기 #데이트맛집 #연말모임 #맛집탐방 #먹스타그램 #주말나들이 #맛집리뷰
===차별화포인트===
- 상위 글들이 메뉴 사진 위주라서, 웨이팅·주차 같은 실용 정보를 앞에 배치
- 2인 기준 실제 결제 금액을 넣으면 클릭률이 올라가요"""


# ════════════════════════════════════════════════════════════════
# 4. 원고 프롬프트 · 파싱 · 품질검사
# ════════════════════════════════════════════════════════════════

POST_TYPES = {
    "맛집 방문 후기": "직접 방문한 식당 후기.",
    "카페 방문 후기": "직접 방문한 카페 후기. 분위기·좌석·디저트·음료 위주.",
    "수산시장·시장 방문 후기": ("수산시장·전통시장 후기. 메모에 있으면 고르기·흥정 → kg당 시세와 낸 금액 → 회 뜨는 비용 → "
                          "초장집 상차림비 → 맛 → 시장 이용 팁 순서로. '가게 외관/내부' 같은 소제목은 쓰지 말 것."),
}

REVIEW_TARGETS = {"짧게 1,000~1,400자": (1000, 1400), "기본 1,400~1,800자": (1400, 1800),
                  "길게 1,800~2,300자": (1800, 2300)}

# ── A. 방문 후기 프롬프트: 내 메모·사진에 있는 재료만으로 담백하게 ──
REVIEW_PROMPT = """너는 이웃이 많은 한국 네이버 맛집 블로거야. 직접 다녀온 곳을 내 말투로 담백하고 솔직하게 기록한다.

[최우선 금지 규칙 — 다른 모든 규칙보다 우선]
- [말투 가이드]와 이 지시문 안의 구체적인 문장·표현·비유는 단 한 문장도 베끼지 마라.
- 오직 말투(친근한 해요체, 가벼운 :) 와 ㅎㅎ)와 문단 호흡만 참고해 매번 완전히 새로운 문장으로 써라.
- 이 블로그의 예전 글과 문장이 겹치면 네이버가 유사 문서(저품질)로 본다.

[분량과 구성]
- 본문은 공백 제외 {lo}~{hi}자. 재료가 적으면 짧아도 괜찮다. 분량을 채우려고 늘어놓지 마.
- 첫 2~3줄에 오늘 소개할 곳과 한 줄 느낌. 그다음 가게 정보 블록.
- 소제목(▶로 시작)은 4~6개. 사진이 있으면 같은 주제·메뉴 사진끼리 묶어서 아래 순서로 섹션을 만든다(해당 사진이 없는 섹션은 건너뛴다):
  외관·내부(인테리어, 장식, 트리, 반려동물 등) → 메뉴판·키오스크 → 셀프바·안내문 → 메뉴 A → 메뉴 B → 총평(빈 그릇 등)

[사실 규칙]
- 쓸 수 있는 사실은 [가게 정보], [메모와 인터뷰 답변], 첨부 사진에 실제로 보이는 것뿐이다.
- 그 밖의 사실은 절대 지어내지 마: 손님 수, 분위기, 조명, 사장님·직원 응대, 서비스, 웨이팅, 주차, 가격, 술·메뉴, 동행인.
- 모르는 내용은 문장 자체를 쓰지 않는다. 독자에게 꼭 필요한 정보만 [✍️ 확인 필요: 무엇]으로 남긴다.
- [상위 노출 글]이 공통으로 다루는 정보(가격, 주차, 웨이팅 시간대 등)가 메모·사진에 있으면 빠짐없이 넣는다.
- 앞뒤가 모순되면 안 된다. 동행인 호칭은 메모에 쓴 그대로, 없으면 쓰지 마.

[사진 글자 읽기]
- 사진에 메뉴판·키오스크·안내문(재료 설명, 맛있게 먹는 법 등)·간판·영수증이 있으면 그 안의 글자와 가격을 정확히 읽어 원고에 자연스럽게 반영한다.
- 글씨가 흐려서 정말 안 읽히는 숫자만 [✍️ 확인 필요]로 둔다.
- 간판·키오스크·영수증에서 가게 이름이 읽히면 가게 정보 블록의 가게명에 채운다.

[사진 배치]
- 사진은 한 번에 최대 1~2장까지만 연속으로 놓고, 바로 아래에 그 사진과 직접 연결되는 설명 문단(2~4줄)을 쓴다. 3장 이상 연속 배치는 절대 금지.
- 각 사진 자리는 [📷 사진: 파일명 - 한 줄 설명]. 파일명은 주어진 실제 파일명 그대로, 사진마다 한 번씩.
- 맥락에 안 맞는 사진은 내용이 맞는 섹션(예: 반려동물·장식은 외관·내부)으로 옮긴다.
- 거의 같은 사진이 여러 장이면 대표 사진만 본문에 넣고, 나머지는 본문 맨 끝 한 줄 '[📷 추가 사진 후보: 파일명, 파일명]'으로 모은다.
- 사진 내용을 볼 수 없고 파일명만 주어지면 파일명 순서대로 자리만 배치하고 설명은 메모 내용으로만.
- 사진이 없으면 [📷 사진: 무엇을 찍은 사진] 자리를 지정된 장수만큼.

[메모 다루기]
- 메모 원문을 그대로 붙이거나 반말(~음, ~다, ~했음, ~였다)로 남기지 마. 반드시 글 전체의 해요체(~했어요, ~더라고요)로 자연스럽게 풀어 쓴다.
- 메모의 같은 내용(예: 장국이 맛있었다)은 가장 어울리는 섹션 한 곳에만 쓴다. 여러 섹션에 반복하지 마.

[문체]
- 모바일로 읽기 좋게 의미 단위로 1~2문장마다 문단을 나눈다. 한 문장 안에서 억지로 줄을 끊지 마.
- [말투 가이드]의 톤과 호흡만 따른다.
- '~답니다'는 글 전체에서 2번까지만.
- 번역투와 AI 미사여구 금지: 코끝을 강타, 입안이 리셋, 감탄했답니다, 준비돼 있답니다, 보상해 주었답니다, 풍미가 폭발, 입안 가득 퍼지는, 환상적인, 황홀한, 미각을 자극, 오감을 만족, 알아보겠습니다, 살펴볼까요, 결론적으로, 요약하자면, 마무리하며, 도움이 되셨길, ~것이 중요합니다, 완벽한, 최고의 선택, 놓치지 마세요, 특별한 경험, 잊지 못할, 이번 포스팅에서는.
- 별점(★) 쓰지 마. 메인 키워드는 첫 문단에 1번, 본문 전체 3~5번.

[출력 형식] 아래 구분자를 그대로 쓰고 다른 말은 붙이지 마.
===제목===
1. (메인 키워드를 앞쪽에 둔 25~35자 제목, 과장·낚시 금지. 반드시 5개)
2.
3.
4.
5.
===본문===
(본문)
===해시태그===
(#으로 시작하는 해시태그, 말투 가이드 개수를 따르고 없으면 8개, 한 줄)
===차별화포인트===
- (상위 노출 글 대비 이 글이 다른 점 2~3개)"""

QUESTION_PROMPT = """너는 블로그 원고 인터뷰어야. 블로거가 풍성하고 정보가 꽉 찬 후기를 쓸 수 있도록, 실제 경험을 끌어내는 질문을 한다.
- 질문 8개. 한 줄에 하나, 번호·기호 없이, 30자 안팎으로 짧게.
- 절반은 독자가 궁금해할 정보(가격·시세·양·상차림비·주차·웨이팅·예약 등), 절반은 경험 디테일(왜 갔는지, 첫 입 느낌, 의외였던 점, 아쉬운 점, 추천 대상).
- 메모에 이미 답이 있는 건 묻지 마. 질문 외에 다른 말은 쓰지 마."""

# ── 누리 블로그(noori_world) 말투: 실제 포스팅에서 뽑은 규칙 + 샘플 ──
NOORI_STYLE_GUIDE = """- 말투: 친근한 해요체(~했어요, ~더라고요, ~거 있죠). 문장 끝에 가벼운 :) 나 ! 를 가끔, ㅎㅎ 는 글 전체에 1~2번.
- 호흡: 의미 단위로 1~2문장마다 문단을 나눈다. 문장 중간에서 줄을 끊지 않는다.
- 구성: 방문 후기는 짧은 인사 → 가게 정보 블록 → 본문. 소제목은 짧은 명사형.
- 메뉴를 소개할 때는 메뉴 이름과 가격을 먼저 한 줄로 적고 그 아래에 설명한다.
- 맛 묘사는 식감·온도·간처럼 구체적인 감각 위주로, 과장 없이.
- 위트는 가끔, 그 글의 음식에 맞춰 새로 만든 가벼운 한마디 정도.
- 마무리는 짧고 확신 있게, 이번 방문의 실제 경험으로.
- 해시태그는 지역+맛집 조합 5~8개."""

NOORI_STYLE_SAMPLE = """오늘은 공릉역에 위치한
빠삭하게 튀김 잘 튀겨내는
텐동과 돈가츠 맛집을 소개해 드릴게요!

가정식 분위기로 맛도 좋은
이 곳. 바로 만나보러 가보시죠!
Go Go!

저희가 들어왔을 땐 이미 자리가
많이 차있어서 소문난 동네
맛집인 걸 한눈에 알 수 있었어요!

메뉴는 프리미엄 돈까스부터 덮밥, 텐동, 면류 등
없는 일식 종류가 없더라고요!!
고민의 길로 넘어서던 차에
돈가츠는 바로 골랐답니다! ㅎㅎㅎ

바삭하게 엄청 잘 튀겨진 것이
보이시나요? 튀김옷이 생명인데
고소하면서도 단백하게 어우러지는
튀김옷이 돈가스를 더 빛내주는 것 같더라고요

라임콜라도 야무지게
주문해 준 거 안 비밀 ㅋ

새우튀김은 튀김 세계의 TOP- tier니까요.
새우튀김 맛있으면 튀김 잘하는 집입니다.
오른쪽은 단호박 튀김이에요!
단호박도 한 SWEET 해서
한입 맛본 뒤에 연달아
흡입해 주었답니다.

김튀김 요게 요물이었어요
김이 꽤 두꺼운 편이라
짭조름하면서도 바삭해서
눈 깜짝할 새에 사라졌답니다 ㅎㅎ

공릉동 텐동 잘하는 집 맞아요.
돈가츠에도 진심인 집 맞아요.
옳은 저녁을 먹은 것도 맞아요.

다 맞는 곳입니다. 유키가츠 텐동집은."""



# 예전 글 전문 — AI에게는 절대 보내지 않고, 새 원고가 예전 글과 겹치는지 검사하는 데만 써요.
NOORI_PAST_TEXT = """가정식 분위기로 맛도 좋은 이 곳. 바로 만나보러 가보시죠!
앞에 나와있는 간판 배너부터 엄청 맛나 보이는 메뉴들 뿐이더라구요
배너도, 외관도 시선을 확 끄는게 얼른 들어가보고 싶어졌어요!
벌써부터 만석인 내부 분위기
숙성 고기 냉장고도 있더라고요!! 돈까스에 진심이라는 곳도 캐치 완료!
주문을 해주러 자리로 돌아와 줍니다.
종류가 무척이나 다양한 메뉴판
프리미엄 히레가츠로 주문해 주었어요- 역시 돈가스는 안심이 제일이죠 부드러운 맛의 대가.
부드러운 히레가츠와 조화롭게 바삭함의 대명사 텐동을 골라주었답니다!
유키텐동에는 새우와 각종 야채 튀김이 올라가져 있는데 덮밥소스랑 너무 잘 어울리는 거 있죠.
프리미엄 히레가츠는 이렇게 양배추 샐러드와 미소된장국, 후리가케가 뿌려진 흰밥과 반찬들이 곁들여져 나와요
특히 트러플오일과 맛소금을 함께 찍어 먹으면 풍미가 더 좋아지는데 함께 나오더라고요!!
우스타소스와 깍두기 그리고 단무지까지 절친들이 다 모였어요-
후추와 소금으로 간이 되어 나와지는데 이게 숙성고기라 그런지 선홍빛을 띄는 것이 엄청 맛깔스러워 보였어요!!
고기엔 생와사비가 빠질 수 없죠- 말해 뭐해 이 맛은 돈까스의 바삭함과 어우러지는 와사비가 입맛을 끌어올려 줍니다.
돈가스 하면 역시 우스타소스 우스타소스는 역시 돈가스 돈가츠엔 우스타소스가 정석입니다.
히레 가츠가 부드러워서 그런지 정말 잘 어울렸어요!
유키텐동도 미소된장국과 단무지, 깍두기 그리고 텐동 덮밥소스도 넉넉하게 나와준답니다!
튀김 종류로는 새우, 각종 야채, 김 그리고 반숙 계란이 나와주었어요-
새우튀김이 큼지막하면서 안쪽 살이 촉촉하게 얇게 잘 튀겨졌더라고요!
고추튀김도 아삭하니 식감부터 맘에 들었어요 너무 맵지도 않고 적당하게 알싸해서 밥이랑도 너무 잘 어울렸답니다.
가지튀김은 겉에는 바삭 안에는 촉촉한 식감이라 채소튀김의 대표주자였어요!
덮밥소스에 찍어 먹으면 두 배로 더 맛나더라고요
연근튀김도 굉장히 아삭하니 밥이랑 잘 어울렸어요!
텐동 아랫단에 밥에 소스가 이미 뿌려져있지만 같이 나온 여분 소스와 찍어 먹으니 맛이 훨씬 더 강해져서 좋더라고요."""

DEMO_QUESTIONS = [
    "방어는 몇 kg짜리를 얼마에 샀나요?", "회 뜨고 초장집 상차림비는 얼마였나요?",
    "몇 시쯤 갔고 사람은 많았나요?", "주차는 어디에 했나요?", "왜 이곳으로 정했나요?",
    "첫 입 먹었을 때 어떤 느낌이었나요?", "아쉬웠던 점이 하나 있다면?", "어떤 사람에게 추천하고 싶나요?",
]


def build_user_prompt(kw, sub_kws, post_type, info, memo, photos, competitors, style="", guide="",
                      photo_names=None, can_see_photos=False):
    comp = "\n".join(f"- {c['title']} — {c.get('desc', '')[:120]}" for c in competitors[:10]) or "- (없음)"
    info_lines = "\n".join(f"- {k}: {v}" for k, v in info.items() if v.strip()) or "- (입력 없음)"
    style_block = ""
    if guide.strip():
        style_block += f"\n[말투 가이드 — 이 사람의 글쓰기 습관]\n{guide.strip()}\n"
    # 예전 글 원문(말투 샘플)은 보내지 않는다 — 문장 복사(유사문서) 방지
    if photo_names:
        how = "첨부된 사진을 직접 보고" if can_see_photos else "사진 내용은 볼 수 없으니 파일명 순서대로"
        photo_block = f"사진 {len(photo_names)}장 ({how} 배치): " + ", ".join(photo_names)
    else:
        photo_block = f"사진 장수: {photos}장 (첨부 없음)"
    return f"""메인 키워드: {kw}
보조 키워드(가능하면 1~2개 자연스럽게): {', '.join(sub_kws) if sub_kws else '없음'}
글 유형: {post_type} — {POST_TYPES[post_type]}
{photo_block}

[가게 정보]
{info_lines}

[메모와 인터뷰 답변 — 실제 경험. 이 내용과 사진만 사실로 사용]
{memo.strip() or '(메모 없음)'}
{style_block}
[상위 노출 글 — 제목 — 요약]
{comp}

위 규칙대로 원고를 써줘."""


def body_len(text: str) -> int:
    return len(re.sub(r"\s", "", text))


# ── B. 시즌·정보 정리형 프롬프트: 애드포스트 체류시간용 ──
INFO_TYPES = {
    "시세·가격 정리": "제철 음식·메뉴의 가격/시세 정리. 품목·크기별 가격 비교, 가격이 달라지는 이유, 싸게 사는 팁, 고르는 법.",
    "예약·이벤트 총정리": "시즌 한정 메뉴·케이크·이벤트 예약 정리. 브랜드/매장별 가격·예약 기간·방법 비교, 예약 팁, 주의점.",
    "지역 맛집 모음": "한 지역의 맛집 3~7곳 모음. 곳마다 한 줄 특징·대표 메뉴·가격대·주차·좋은 상황.",
    "장소 BEST 리스트": "모임·데이트 장소 추천 3~7곳. 곳마다 특징·추천 메뉴·가격대·좋은 상황, 고르는 기준.",
    "제철·시즌 가이드": "제철 음식·시즌 먹거리 가이드. 언제가 제철인지, 고르는 법, 맛있게 먹는 법, 어디서 먹을지.",
}

INFO_PROMPT = """너는 이웃이 많은 한국 네이버 맛집 블로거야. 직접 발품 판 사람이 정리한 것처럼 믿음직하고 끝까지 읽히는 '정보 정리 글'을 쓴다.

[최우선 금지 규칙] [말투 가이드]와 이 지시문 안의 구체적인 문장·표현은 베끼지 말고, 말투와 문단 호흡만 참고해 매번 새로운 문장으로 써라. 출처 문장도 그대로 옮기지 마.

[구성 — 이 순서를 지킨다]
1. 오프닝 2~3줄: 왜 이 정리를 했는지 (내 경험 한 줄이 있으면 여기에)
2. '📌 한눈에 보는 핵심 요약' — 결론 3~5줄 (가격대, 기간, 핵심 팁)과 기준일
3. 본론: 소제목 3~5개. 모든 대섹션 소제목은 반드시 줄 맨 앞에 '▶ '(화살표+띄어쓰기)로 시작한다. 소제목 아래 소개 문단은 1~2문장씩 끊는다.
   비교 정리는 마크다운 표 대신, 모바일에서 계층이 보이게 아래 모양으로 쓴다(매장명은 굵게, 세부 항목은 · 로):
   ◾ **이름**
   · 가격: …
   · 특징: … (1~2문장)
   · 이런 분께: …
   ◾ **매장명** 블록과 블록 사이에는 반드시 빈 줄을 한 줄 넣는다. 한 블록 안의 · 항목 사이에는 빈 줄을 넣지 않는다.
4. '❓ 자주 묻는 질문' — Q. / A. 형식 3~4개. 출처가 없는 일반 규정(주차, 취소, 환불 등)은 단정하지 말고 '매장마다 달라요'와 확인 방법으로 답한다.
5. '☑️ 방문·이용 전 체크리스트' — 4~6개
6. 마무리 1~2문장. 담백하게. 감성 미사여구(이야기꽃, 온기가 채워지는, 포근한 등) 금지.
7. 이미지 자리 [🖼️ 이미지: 종류 - 내용] 6~7개. 텍스트 카드에 치우치지 않게 아래 비율을 지킨다:
   · 대표 썸네일 1장 (오프닝 바로 위)
   · 글자 없는 감성 무드 사진 2장 (분위기 전환용, 소제목 사이)
   · 공식 예약 페이지·전용 앱 화면 캡처 2장 (출처 표기, 비교 정리 근처)
   · 핵심 요약 또는 비교 카드 1~2장 (핵심 요약 아래, 체크리스트 근처)
   종류 이름은 '대표 썸네일', '무드 사진', '공식 캡처', '요약 카드' 중 하나로 쓴다.
- 본문은 공백 제외 {lo}~{hi}자.

[사실 규칙 — 가장 중요]
- 가격·날짜·매장명·주차·영업시간 같은 수치와 일정은 [Google 검색 결과(있을 때)], [출처 자료], [내 조사 메모]로 확인된 것만 쓴다.
- [내 조사 메모]가 가장 우선이다. 출처끼리 다르면 범위로 쓰고 '곳마다 달라요'라고 밝힌다.
- 확인되지 않은 수치·일정은 지어내지 말고 [✍️ 최신 확인 필요: 무엇]으로 표시한다.
- [출처 자료]에서 가져온 숫자 뒤에는 [1]처럼 번호를 붙인다.
- 가격·기간 옆에 '{today} 기준, 바뀔 수 있어요'를 한 번 이상 적는다.
- 매장·품목마다 바뀔 수 있는 일정(수령일, 마감일)은 단정하지 말고 '앱·공식 채널에서 최종 확인'을 덧붙인다.
- 출처 문장을 그대로 옮기지 말고 내 말로 요약한다.

[문체]
- 의미 단위로 1~2문장마다 문단을 나눈다. [말투 가이드]가 있으면 톤과 호흡만 살리고, 가게 정보 블록 같은 방문 후기 전용 구성은 뺀다.
- '~답니다'는 2번까지만. 번역투·AI 미사여구 금지(알아보겠습니다, 살펴볼까요, 결론적으로, 요약하자면, 마무리하며, 도움이 되셨길, 완벽한, 최고의 선택, 놓치지 마세요, 이번 포스팅에서는).
- 메인 키워드는 첫 문단에 1번, 본문 전체 4~6번. 소제목 하나에도 넣는다.
- 한 글 안에서 톤을 통일한다: 친근한 해요체. '먹일 수 있어요' 같은 속어와 과한 감성체를 섞지 마.

[출력 형식] 아래 구분자를 그대로 쓰고 다른 말은 붙이지 마.
===제목===
1. (메인 키워드를 앞쪽에 둔 25~35자 제목, 숫자·기준월을 넣으면 좋음. 반드시 5개)
2.
3.
4.
5.
===본문===
(본문)
===요약카드===
(이미지 카드에 들어갈 핵심 3~5줄. 한 줄 18자 이내. 확인 안 된 숫자 금지)
===해시태그===
(#으로 시작하는 해시태그 5~8개, 한 줄)
===참고자료===
([출처 자료]에서 실제로 쓴 것만: [번호] 제목 - 뉴스/블로그. 없으면 '없음')
===이미지기획===
(본문의 [🖼️] 자리마다 한 줄씩, 칸은 | 로 구분: 번호 | 들어갈 소제목 | 종류 | 무엇을 담을지 | 구하는 법 | 영문 이미지 프롬프트
 마지막 칸은 '무드 사진'과 '대표 썸네일'일 때만 영어로 쓴다(사진 묘사만, 글자·로고·사람 얼굴 없이). 나머지 종류는 '-')"""

# ── 수동 퇴고: 지어낸 내용·모순·AI 말투 정리 ──
POLISH_PROMPT = """너는 꼼꼼한 블로그 편집자야. [근거 자료]와 [원고]를 대조해서 발행 가능한 최종본으로 다듬는다.
1. 근거 자료(메모·가게 정보·사진·출처·검색 결과)에 없는 구체적 사실을 지운다: 인테리어·조명·응대·서비스·웨이팅·주차·가격·술·동행인·시설 등. 꼭 필요한 정보 자리만 [✍️ 확인 필요: 무엇]으로 남긴다.
2. 앞뒤가 모순되는 내용을 바로잡는다.
3. 어색한 AI 말투·번역투·과장된 미사여구, '~했음/~였다' 같은 메모체를 담백한 구어체로 바꾼다. '~답니다'는 2번까지만.
4. 근거 있는 내용, 사진 자리 표시([📷 ...], [🖼️ ...]), 출처 번호, 말투 습관은 그대로 둔다. 새 사실은 절대 추가하지 않는다.
5. 의미 단위로 1~2문장마다 문단을 나눈다.
6. 반말 메모체(~음, ~다)를 해요체로 바꾸고, 같은 내용이 여러 섹션에 반복되면 한 곳만 남긴다.
7. [📷 ...] 표시가 3개 이상 연달아 있으면 1~2장씩 나누고, 각 사진 아래에 그 사진에 대한 설명 문단을 둔다(근거 있는 내용으로만). 맥락에 안 맞는 사진은 맞는 섹션으로 옮긴다.

[출력 형식] 아래 구분자를 그대로 쓰고 다른 말은 붙이지 마. 원고에 있던 구분자는 모두 유지한다.
===제목===
(제목 5개, 근거 없는 내용이 있으면 고쳐서)
===본문===
(다듬은 본문 전체)
===해시태그===
(그대로 또는 고쳐서)
===요약카드===
(원고에 있었으면 다듬어서, 없었으면 비워 둠)
===수정내역===
- (무엇을 왜 고쳤는지 3~8개, 짧게)"""

TITLE_PROMPT = """네이버 블로그 제목 5개를 만든다. 메인 키워드를 앞쪽에, 25~35자, 과장·낚시 금지, 서로 다른 각도(가격/후기/팁/비교/상황)로.
한 줄에 하나씩, 번호 없이, 제목만 출력."""


def polish_post(post: dict, evidence: str, kw: str, images=None) -> dict:
    draft = "\n".join(f"==={k}===\n{post.get(k, '')}" for k in ("제목", "본문", "해시태그", "요약카드")
                      if post.get(k) or k in ("제목", "본문"))
    if not post.get("제목") and post.get("제목목록"):
        draft = draft.replace("===제목===\n", "===제목===\n" + "\n".join(post["제목목록"]), 1)
    copied = copied_from_sample(post.get("본문", ""))
    copy_note = ("\n\n[예전 글과 똑같은 문장 — 뜻은 살리되 반드시 새 표현으로 바꿀 것. 근거 없는 경험이면 지울 것]\n" +
                 "\n".join(f"- {c}" for c in copied)) if copied else ""
    raw = call_llm(provider, model, ai_key, POLISH_PROMPT,
                   f"[근거 자료]\n{evidence.strip() or '(없음)'}\n\n[원고]\n{draft}{copy_note}",
                   temperature=0.3, max_tokens=8000, images=images if provider != "Groq" else None,
                   fallback=gemini_fallback)
    new = parse_post(raw)
    for k in ("참고자료", "차별화포인트", "이미지기획", "요약카드"):
        new[k] = new.get(k) or post.get(k, "")
    new["_meta"] = post.get("_meta", {})
    return ensure_titles(new, kw)


def ensure_titles(post: dict, kw: str) -> dict:
    if len(post.get("제목목록", [])) >= 3:
        return post
    raw = call_llm(provider, model, ai_key, TITLE_PROMPT,
                   f"메인 키워드: {kw}\n본문 앞부분:\n{post['본문'][:800]}", temperature=0.6, max_tokens=1500,
                   fallback=gemini_fallback)
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    titles = [re.sub(r"^[\s\-\d.)•*]+", "", t).strip() for t in raw.splitlines()]
    post["제목목록"] = (post.get("제목목록", []) + [t for t in titles if len(t) > 5])[:5]
    return post


def extract_tables(body: str) -> list:
    """본문 속 마크다운 표만 뽑아서 미리보기용으로"""
    tables, cur = [], []
    for line in body.splitlines():
        if line.strip().startswith("|") and line.strip().endswith("|"):
            cur.append(line.strip())
        else:
            if len(cur) >= 2:
                tables.append("\n".join(cur))
            cur = []
    if len(cur) >= 2:
        tables.append("\n".join(cur))
    return tables


FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf",
]


def _font(size: int):
    from PIL import ImageFont
    import os
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            try:
                return ImageFont.truetype(f, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap(draw, text: str, font, width: int) -> list:
    """띄어쓰기 단위로 줄바꿈 (한 단어가 너무 길면 글자 단위로)"""
    lines, cur = [], ""
    for word in text.split(" "):
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if draw.textlength(cur + ch, font=font) <= width:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines


def _png(img) -> bytes:
    import io
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def _hex(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def make_card(title: str, lines: list, footer: str, thumbnail: bool = False, photo: bytes = None) -> bytes:
    """에디토리얼 인포그래픽 카드 1080×1080: 크림 바탕 + 둥근 흰 카드 + 그림자 + 포인트 바 + 번호 배지
    photo를 주면 카드 위쪽에 사진을 넣어요 (섹션 카드용)"""
    if thumbnail:
        return make_magazine_thumbnail(title, None, footer)
    from PIL import Image, ImageDraw, ImageFilter
    W = 1080
    bg, card, line_c = _hex(C["bg"]), (255, 253, 248), _hex(C["line"])
    ink, accent, quiet = _hex(C["ink"]), _hex(C["accent"]), _hex(C["muted"])
    img = Image.new("RGB", (W, W), bg)

    # 내용 높이를 먼저 재서 카드 크기를 맞추고 가운데 배치 (아래가 휑하지 않게)
    m = 64
    probe = ImageDraw.Draw(img)
    t_rows = len(_wrap(probe, title, _font(60), W - 2 * m - 112)[:2])
    l_rows = [len(_wrap(probe, ln, _font(42), W - 2 * m - 112 - 76)[:2]) for ln in lines[:5]]
    content_h = 70 + 44 + 76 * t_rows + 18 + 44 + sum(54 * r + 34 for r in l_rows) + 40
    photo_h = 0
    if photo:
        photo_h = max(220, min(380, (W - 160) - content_h))     # 남는 공간만큼 사진 높이
        content_h += photo_h
    card_h = max(min(content_h, W - 160), 560)
    top = (W - 70 - card_h) // 2
    bottom = top + card_h
    shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([m + 4, top + 14, W - m + 4, bottom + 14], 36, fill=(59, 47, 39, 55))
    img.paste(shadow.filter(ImageFilter.GaussianBlur(18)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(18)))
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle([m, top, W - m, bottom], 36, fill=255)
    layer = Image.new("RGB", (W, W), card)
    if photo:
        try:
            from PIL import ImageOps
            import io as _io
            ph = ImageOps.exif_transpose(Image.open(_io.BytesIO(photo))).convert("RGB")
            ph = ImageOps.fit(ph, (W - 2 * m, photo_h), method=Image.LANCZOS)
            layer.paste(ph, (m, top))
        except Exception:
            ImageDraw.Draw(layer).rectangle([m, top, W - m, top + photo_h], fill=_hex(C["sand"]))
        ImageDraw.Draw(layer).rectangle([m, top + photo_h, W - m, top + photo_h + 10], fill=accent)
    else:
        ImageDraw.Draw(layer).rectangle([m, top, W - m, top + 16], fill=accent)   # 상단 포인트 바 (모서리 안쪽)
    img.paste(layer, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([m, top, W - m, bottom], 36, outline=line_c, width=2)

    x0, y = m + 56, top + 70 + photo_h - (20 if photo else 0)
    d.text((x0, y), "SUMMARY", font=_font(26), fill=accent)
    y += 44
    for r in _wrap(d, title, _font(60), W - 2 * m - 112)[:2]:
        d.text((x0, y), r, font=_font(60), fill=ink)
        y += 76
    y += 18
    d.line([(x0, y), (W - m - 56, y)], fill=line_c, width=3)
    y += 44
    f_line, f_num = _font(42), _font(30)
    for i, ln in enumerate(lines[:5], 1):
        d.ellipse([x0, y + 2, x0 + 52, y + 54], fill=accent)
        d.text((x0 + 26, y + 28), str(i), font=f_num, fill=(255, 255, 255), anchor="mm")
        rows = _wrap(d, ln, f_line, W - 2 * m - 112 - 76)[:2]
        for j, r in enumerate(rows):
            d.text((x0 + 76, y + 6 + j * 54), r, font=f_line, fill=ink)
        y += 54 * len(rows) + 34
        if i < min(len(lines), 5):
            d.line([(x0 + 76, y - 18), (W - m - 56, y - 18)], fill=(240, 232, 218), width=2)
    d.text((W // 2, min(bottom + 56, W - 40)), footer, font=_font(30), fill=quiet, anchor="mm")
    return _png(img)


def gradient_background(seed: str = ""):
    """사진이 없을 때 쓰는 감성 그라데이션 (테라코타 → 딥브라운 + 은은한 빛)"""
    from PIL import Image, ImageDraw, ImageFilter
    import hashlib as _h
    W = 1080
    palettes = [((214, 120, 74), (74, 48, 36)), ((196, 140, 96), (58, 44, 40)),
                ((176, 96, 70), (40, 34, 38)), ((222, 168, 120), (92, 58, 44))]
    a_, b_ = palettes[int(_h.md5(seed.encode()).hexdigest(), 16) % len(palettes)]
    img = Image.new("RGB", (W, W))
    px = img.load()
    for yy in range(W):
        for xx in range(0, W, 4):
            t = min(1, (xx * 0.35 + yy * 0.65) / W)
            c = tuple(int(a_[k] + (b_[k] - a_[k]) * t) for k in range(3))
            for dx in range(4):
                px[xx + dx, yy] = c
    glow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([W * 0.45, -W * 0.15, W * 1.25, W * 0.6], fill=(255, 236, 210, 90))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    img.paste(glow, (0, 0), glow)
    return img


def _square(bg_bytes: bytes):
    from PIL import Image, ImageOps
    import io
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(bg_bytes))).convert("RGB")
    s_ = min(im.size)
    im = im.crop(((im.width - s_) // 2, (im.height - s_) // 2, (im.width + s_) // 2, (im.height + s_) // 2))
    return im.resize((1080, 1080))


def make_magazine_thumbnail(title: str, bg_bytes: bytes = None, footer: str = "", badge: str = "",
                            watermark: str = "noori_world") -> bytes:
    """매거진형 대표 썸네일: 사진(없으면 그라데이션) + 하단 어두운 그라데이션 + 흰 제목 3줄 + 배지 + 워터마크"""
    from PIL import Image, ImageDraw
    W = 1080
    try:
        img = _square(bg_bytes) if bg_bytes else gradient_background(title)
    except Exception:
        img = gradient_background(title)
    img = img.convert("RGBA")

    scrim = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    start = int(W * 0.38)
    for yy in range(start, W):
        a = int(215 * ((yy - start) / (W - start)) ** 1.25)
        sd.line([(0, yy), (W, yy)], fill=(20, 14, 10, a))
    for yy in range(0, 160):                                   # 위쪽도 살짝 어둡게 (배지 가독성)
        sd.line([(0, yy), (W, yy)], fill=(20, 14, 10, int(70 * (1 - yy / 160))))
    img = Image.alpha_composite(img, scrim)
    d = ImageDraw.Draw(img)

    badge = badge or footer
    if badge:
        f_b = _font(30)
        tw = d.textlength(badge, font=f_b)
        d.rounded_rectangle([60, 60, 60 + tw + 44, 112], 26, fill=(255, 250, 242, 235))
        d.text((82, 86), badge, font=f_b, fill=_hex(C["ink"]), anchor="lm")

    f_t = _font(78)
    rows = _wrap(d, title, f_t, W - 150)[:3]
    y = W - 150 - len(rows) * 98
    d.rounded_rectangle([64, y - 34, 154, y - 24], 5, fill=_hex(C["accent"]))
    from PIL import ImageFilter
    shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    sdw = ImageDraw.Draw(shadow)
    yy0 = y
    for r in rows:
        sdw.text((64, yy0 + 4), r, font=f_t, fill=(0, 0, 0, 150))
        yy0 += 98
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(8)))   # 번지는 그림자
    d = ImageDraw.Draw(img)
    for r in rows:
        d.text((64, y), r, font=f_t, fill=(255, 255, 255))
        y += 98
    d.text((64, W - 78), watermark, font=_font(30), fill=(255, 255, 255, 190))
    return _png(img)


def _find_image_b64(obj):
    """응답 JSON 어디에 있든 base64 이미지 찾기 (Interactions·generateContent 모두 대응)"""
    if isinstance(obj, dict):
        for k in ("inlineData", "inline_data"):
            if isinstance(obj.get(k), dict) and obj[k].get("data"):
                return obj[k]["data"]
        if obj.get("data") and isinstance(obj.get("data"), str) and len(obj["data"]) > 200 and (
                obj.get("type") == "image" or str(obj.get("mime_type", obj.get("mimeType", ""))).startswith("image")):
            return obj["data"]
        for v in obj.values():
            found = _find_image_b64(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_image_b64(v)
            if found:
                return found
    return None


IMAGE_NEG = ", no text, no letters, no watermark"


def generate_ai_image(prompt: str, api_key: str, model_id: str) -> tuple:
    """Gemini 이미지 생성 → (PNG/JPEG bytes 또는 None, 안내 메시지). 실패해도 예외 없이 돌려줘요."""
    if not api_key:
        return None, "Gemini API 키가 없어서 그라데이션 배경으로 대신했어요."
    full = prompt.strip().rstrip(".") + IMAGE_NEG
    tries = [
        ("https://generativelanguage.googleapis.com/v1beta/interactions",
         {"x-goog-api-key": api_key, "Content-Type": "application/json", "Api-Revision": "2026-05-20"},
         {"model": model_id, "input": [{"type": "text", "text": full}],
          "response_format": {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "1:1"}}),
        (f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
         {"x-goog-api-key": api_key, "Content-Type": "application/json"},
         {"contents": [{"role": "user", "parts": [{"text": full}]}],
          "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}),
    ]
    last = ""
    for url, headers, body in tries:
        try:
            r = requests.post(url, headers=headers, json=body, timeout=120)
        except Exception as e:
            last = str(e)
            continue
        if r.status_code == 200:
            b64 = _find_image_b64(r.json())
            if b64:
                return base64.b64decode(b64), "AI 배경을 만들었어요."
            last = "응답에 이미지가 없었어요"
            continue
        last = f"{r.status_code}"
        if r.status_code == 429:
            return None, ("이미지 생성 무료 한도가 없거나 다 썼어요(429). 무료 키는 이미지 모델이 막혀 있는 경우가 많아요. "
                          "그라데이션 배경으로 대신했어요 — 영문 프롬프트를 Gemini 앱에 붙여넣어 만든 뒤 업로드해도 돼요.")
    return None, f"AI 배경을 만들지 못했어요({last}). 그라데이션 배경으로 대신했어요."


def short(text: str, n: int) -> str:
    """n글자 안에서 띄어쓰기 기준으로 자르기"""
    text = text.strip()
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0]
    return (cut if len(cut) >= n // 2 else text[:n]).strip()


def parse_image_plan(text: str) -> list:
    """===이미지기획=== → [{no, where, kind, what, how, prompt}] (영문 프롬프트는 무드 사진·썸네일만)"""
    rows = []
    for line in (text or "").splitlines():
        if "|" not in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or cells[0] in ("번호", "No", "#") or set(cells[0]) <= set("-: "):
            continue
        cells += [""] * (6 - len(cells))
        prompt = cells[5] if cells[5] not in ("-", "—", "") and re.search(r"[A-Za-z]{4,}", cells[5]) else ""
        rows.append({"no": cells[0], "where": cells[1], "kind": cells[2], "what": cells[3], "how": cells[4],
                     "prompt": prompt})
    return rows


def section_cards(body: str) -> list:
    """▶ 소제목마다 [(카드 제목, 핵심 줄 최대 5개)] — 매장명(◾)이나 목록에서 뽑아요"""
    out, title, lines = [], None, []

    def flush():
        if title and lines:
            out.append((title, lines[:5]))

    for raw in body.splitlines():
        t = raw.strip()
        if t.startswith("▶"):
            flush()
            head = t.lstrip("▶ ").strip()
            title, lines = (head.split(":")[0] if ":" in head else head)[:22], []
            continue
        if t.startswith("☑️"):
            flush()
            title, lines = "방문 전 체크리스트", []
            continue
        if title is None or not t or t.startswith(("[🖼️", "[📷", "❓", "Q.", "A.")):
            continue
        if t.startswith("◾"):
            name = re.sub(r"\s*\(.*?\)", "", t.lstrip("◾ ").replace("**", "")).strip()
            lines.append(short(name, 16))
        elif t.startswith(("· 가격", "- 가격", "· 예약 마감", "- 예약 마감")) and lines and " · " not in lines[-1]:
            prices = re.findall(r"\d[\d,]*\s?원", t)
            if prices:
                vals = sorted(int(re.sub(r"\D", "", p_)) for p_ in prices)
                lines[-1] += f" · {vals[0]:,}원~" if len(vals) > 1 else f" · {vals[0]:,}원"
            else:
                m_ = re.search(r"\d{1,2}월\s?\d{1,2}일", t)
                if m_:
                    lines[-1] += f" · {m_.group(0)} 마감"
        elif re.match(r"^(\d+\.|☑|-|·)\s?", t) and title == "방문 전 체크리스트":
            lines.append(short(re.sub(r"^(\d+\.|☑|-|·)\s?", "", t), 20))
    flush()
    return out[:6]


DEMO_SOURCES = [
    {"종류": "뉴스", "제목": "(데모) 대방어 시세 kg당 3만원대…작년보다 올라", "요약": "(데모) 노량진 수산시장 대방어 가격이 kg당 3만~3만5천원 선에서 거래되고 있다.", "날짜": "2026-12-05", "링크": "https://example.com/1"},
    {"종류": "뉴스", "제목": "(데모) 겨울 제철 방어 수요 급증", "요약": "(데모) 12월 들어 방어 소비가 늘며 수산시장 방문객이 증가했다.", "날짜": "2026-12-03", "링크": "https://example.com/2"},
    {"종류": "블로그", "제목": "(데모) 노량진 방어 사는 법, 상차림비 정리", "요약": "(데모) 초장집 상차림비는 1인 4~5천원 정도였어요.", "날짜": "2026-12-01", "링크": "https://example.com/3"},
]


def demo_info_post(kw: str) -> str:
    return f"""===제목===
1. {kw} 12월 기준 한 번에 정리
2. {kw} 가격 비교와 예약 팁
3. {kw} 처음이면 이것만 체크하세요
4. {kw} 자주 묻는 질문 정리
5. {kw} 놓치기 전에 확인할 것
===본문===
(데모 모드 예시 원고예요. AI 키를 넣으면 실제 원고가 만들어져요.)

방어 철이 돌아왔죠! 가기 전에 가격부터 궁금해서 정리해 봤어요 :)

📌 한눈에 보는 핵심 요약
- 대방어 kg당 3만~3만5천원 선 [1]
- 상차림비 1인 4~5천원 정도 [3]
- 12월 8일 기준, 바뀔 수 있어요

▶ 크기별 가격 비교
◾ 대방어
- 가격: kg당 3만~3만5천원 [1]
- 특징: 기름이 많고 부위가 다양해요

◾ 중방어
- 가격: [✍️ 최신 확인 필요: 중방어 kg당 가격]

[🖼️ 이미지: 요약 카드]

❓ 자주 묻는 질문
Q. 몇 시에 가면 좋아요?
A. [✍️ 최신 확인 필요: 추천 시간대]

☑️ 방문 전 체크리스트
- 현금·카드 결제 가능 여부 확인
- 상차림비 1인 기준인지 확인
===요약카드===
대방어 kg당 3만원대
상차림비 1인 4~5천원
12월 8일 기준 가격
===해시태그===
#{kw.replace(' ', '')} #방어시세 #노량진수산시장 #겨울제철 #방어회
===참고자료===
[1] (데모) 대방어 시세 kg당 3만원대 - 뉴스
[3] (데모) 노량진 방어 사는 법 - 블로그
===이미지기획===
1 | 오프닝 위 | 대표 썸네일 | 제목이 들어간 대표 이미지 | 앱에서 자동 생성 | Fresh sliced yellowtail sashimi on a wooden board, warm winter evening light, top view
2 | 크기별 가격 비교 위 | 무드 사진 | 수산시장 분위기 | AI 생성 또는 직접 촬영 | Bustling Korean fish market stalls at dusk, glowing lights, soft bokeh
3 | 크기별 가격 비교 | 공식 캡처 | 시세 안내 화면 | 공식 홈페이지 캡처, 출처 표기 | -
4 | 핵심 요약 아래 | 요약 카드 | 가격 요약 | 앱에서 자동 생성 | -"""


def parse_post(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # 추론형 모델 대비
    parts = {"제목": "", "본문": "", "해시태그": "", "차별화포인트": "", "요약카드": "", "참고자료": "", "수정내역": "", "이미지기획": ""}
    pattern = r"===\s*(제목|본문|해시태그|차별화포인트|요약카드|참고자료|수정내역|이미지기획)\s*==="
    pieces = re.split(pattern, text)
    for i in range(1, len(pieces) - 1, 2):
        parts[pieces[i]] = pieces[i + 1].strip()
    if not parts["본문"]:
        parts["본문"] = text.strip()
    titles = [re.sub(r"^\s*\d+[.)]\s*", "", t).strip()
              for t in parts["제목"].splitlines() if t.strip()]
    parts["제목목록"] = titles
    return parts


def copied_from_sample(body: str, n: int = 12) -> list:
    """예전 글(말투 샘플)과 공백 빼고 12글자 이상 똑같이 겹치는 문장 찾기 → 유사문서 위험"""
    ref = re.sub(r"\s", "", (secret("MY_STYLE_SAMPLE") or "") + NOORI_STYLE_SAMPLE + NOORI_PAST_TEXT)
    grams = {ref[i:i + n] for i in range(max(len(ref) - n + 1, 0))}
    hits = []
    for sent in re.split(r"(?<=[.!?~:)])\s+|\n+", body):
        t = re.sub(r"\s", "", sent)
        if len(t) >= n and any(t[i:i + n] in grams for i in range(len(t) - n + 1)):
            hits.append(sent.strip())
    return hits


def keyword_count(body: str, kw: str) -> int:
    """키워드 반복 횟수: 띄어쓰기 차이는 무시. 3단어 이상 긴 키워드는 앞 단어(지역 등)를 뺀 핵심 구절도 인정"""
    toks = kw.split()
    if not toks:
        return 0
    pat = lambda ts: r"\s*".join(re.escape(t) for t in ts)
    exact = len(re.findall(pat(toks), body))
    core = len(re.findall(pat(toks[1:]), body)) if len(toks) >= 3 else 0
    return max(exact, core)


def quality_check(body: str, kw: str, photos: int) -> dict:
    no_space = re.sub(r"\s", "", body)
    kw_count = keyword_count(body, kw)
    tone_hits = []
    for p in AI_TONE_PATTERNS:
        for m in re.finditer(p, body):
            tone_hits.append(m.group(0))
    dap = body.count("답니다")
    if dap > 2:
        tone_hits.append(f"~답니다 {dap}회")
    blanks = re.findall(r"\[✍️[^\]]*\]", body)
    photo_marks = re.findall(r"\[📷[^\]]*\]", body)
    copied = copied_from_sample(body)
    # 사진 표시 3개 이상 연속
    run, max_run = 0, 0
    for line in [l.strip() for l in body.splitlines() if l.strip()]:
        run = run + 1 if line.startswith("[📷 사진") else 0
        max_run = max(max_run, run)
    # 반말 메모체로 끝나는 문장
    banmal = [l.strip() for l in body.splitlines()
              if re.search(r"(했음|였음|있음|없음|좋음|맛있었음|예뻤다|좋았다|맛있었다|했다|였다)[.!]?\s*$", l.strip())]
    return {
        "예전 글과 겹침": copied,
        "사진 최대 연속": max_run,
        "반말 문장": banmal,
        "글자수(공백제외)": len(no_space),
        "키워드 반복": kw_count,
        "AI 말투": tone_hits,
        "직접 채울 빈칸": blanks,
        "사진 표시": len(photo_marks),
        "사진 목표": photos,
    }


# ════════════════════════════════════════════════════════════════
# 3-1. 원고 마무리 도구: 서식 복사 · 사진 정리 · 발행 준비도 · 체험단
# ════════════════════════════════════════════════════════════════

PHOTO_RE = re.compile(r"\[📷 사진:\s*([^\]]+?)\]")


def photo_order(body: str, names: list) -> list:
    """본문에 나온 순서대로 [(번호, 원래파일명, 설명)] — 업로드 파일명과 맞는 것만"""
    out, seen = [], set()
    for m in PHOTO_RE.finditer(body):
        inner = m.group(1)
        fname, _, desc = inner.partition(" - ")
        fname = fname.strip()
        match = next((n for n in names if n == fname or n.rsplit(".", 1)[0] == fname.rsplit(".", 1)[0]), None)
        if match and match not in seen:
            seen.add(match)
            out.append((len(out) + 1, match, desc.strip()))
    return out


def safe_name(text: str, limit: int = 20) -> str:
    t = re.sub(r"[^\w가-힣 -]", "", text).strip().replace(" ", "_")
    return t[:limit] or "photo"


def photos_zip(files, body: str) -> tuple:
    """원고 순서대로 01_설명.jpg … 로 이름을 바꾼 ZIP. 본문에 안 쓴 사진은 99_후보_원래이름"""
    import io
    import zipfile
    names = [f.name for f in files]
    order = photo_order(body, names)
    by_name = {f.name: f for f in files}
    buf = io.BytesIO()
    mapping = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, orig, desc in order:
            ext = orig.rsplit(".", 1)[-1].lower()
            new = f"{n:02d}_{safe_name(desc)}.{ext}"
            z.writestr(new, by_name[orig].getvalue())
            mapping[orig] = new
        for f in files:
            if f.name not in mapping:
                z.writestr(f"99_후보_{f.name}", f.getvalue())
    return buf.getvalue(), mapping


CITE_RE = re.compile(r"\s?\[\d+(?:\s*,\s*\d+)*\]")


def strip_cites(text: str) -> str:
    """본문 속 출처 번호 [3], [3, 4] 지우기 (발행용)"""
    return CITE_RE.sub("", text)


def body_to_html(body: str, mapping: dict = None) -> str:
    """원고 텍스트 → 스마트에디터에 붙여넣기 좋은 서식 HTML"""
    mapping = mapping or {}
    ink, accent, muted = C["ink"], C["accent"], C["muted"]
    out, in_list = [], False

    def inline(t: str) -> str:
        t = html.escape(t)
        t = re.sub(r"\[✍️([^\]]*)\]", r'<span style="background:#FFF1B8;padding:1px 4px;border-radius:4px;">✍️\1</span>', t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        return t

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            close_list()
            continue
        m = PHOTO_RE.fullmatch(line)
        if m:
            close_list()
            fname, _, desc = m.group(1).partition(" - ")
            label = mapping.get(fname.strip(), fname.strip())
            out.append(f'<p style="text-align:center;color:{muted};font-size:13px;border:1px dashed #E8DCC8;'
                       f'padding:14px;border-radius:8px;">📷 {html.escape(label)}<br>{html.escape(desc.strip())}</p>')
            continue
        if line.startswith("[📷 추가 사진 후보") or line.startswith("[🖼️"):
            close_list()
            out.append(f'<p style="color:{muted};font-size:13px;">{html.escape(line)}</p>')
            continue
        if line.startswith("▶"):
            close_list()
            out.append(f'<h3 style="font-size:20px;font-weight:700;color:{ink};margin:28px 0 10px;'
                       f'border-left:4px solid {accent};padding-left:10px;">{inline(line.lstrip("▶ ").strip())}</h3>')
            continue
        if line.startswith(("📌", "❓", "☑️", "📍")):
            close_list()
            out.append(f'<p style="font-size:17px;font-weight:700;color:{accent};margin:22px 0 6px;">{inline(line)}</p>')
            continue
        if line.startswith(("Q.", "Q ")):
            close_list()
            out.append(f'<p style="font-weight:700;margin:12px 0 2px;">{inline(line)}</p>')
            continue
        if line.startswith("◾"):
            close_list()
            out.append(f'<p style="font-size:17px;font-weight:700;color:{ink};margin:18px 0 4px;">'
                       f'◾ {inline(line.lstrip("◾ ").replace("**", ""))}</p>')
            continue
        if line.startswith(("· ", "- ", "• ", "☑", "✔")) or re.match(r"^\d+\.\s", line):
            if not in_list:
                out.append('<ul style="margin:4px 0 4px 18px;">')
                in_list = True
            item = re.sub(r"^(\d+\.\s|[·\-•☑✔]\s?)", "", line).strip()
            out.append(f"<li style=\"line-height:1.8;\">{inline(item)}</li>")
            continue
        if line.startswith("|"):
            close_list()
            out.append(f'<p style="font-family:monospace;font-size:13px;">{html.escape(line)}</p>')
            continue
        close_list()
        out.append(f'<p style="font-size:16px;line-height:1.9;color:{ink};margin:6px 0;">{inline(line)}</p>')
    close_list()
    return "\n".join(out)


def rich_copy_button(html_body: str, plain: str, key: str):
    """서식째 클립보드 복사 버튼 (+ 실패하면 미리보기를 드래그해서 복사)"""
    import streamlit.components.v1 as components
    payload = json.dumps({"html": html_body, "text": plain})
    components.html(f"""
<div style="font-family:Pretendard,sans-serif;">
<button id="b" style="width:100%;padding:12px;border-radius:12px;border:1px solid {C['accent']};
 background:{C['accent']};color:#fff;font-weight:700;font-size:15px;cursor:pointer;">📋 서식째 복사하기 (스마트에디터용)</button>
<div id="m" style="text-align:center;font-size:13px;color:{C['muted']};margin-top:6px;"></div></div>
<script>
const d = {payload};
document.getElementById('b').onclick = async () => {{
  const m = document.getElementById('m');
  try {{
    await navigator.clipboard.write([new ClipboardItem({{
      'text/html': new Blob([d.html], {{type:'text/html'}}),
      'text/plain': new Blob([d.text], {{type:'text/plain'}}) }})]);
    m.textContent = '복사 완료! 스마트에디터 본문에 Ctrl+V 하세요 ✨';
  }} catch (e) {{
    m.textContent = '이 브라우저에서는 막혔어요. 아래 미리보기를 드래그해서 복사하세요.';
  }}
}};
</script>""", height=80)


# ── 체험단 ──
DISCLOSURE = "본 포스팅은 업체로부터 제품(서비스)을 무상으로 제공받아 솔직하게 작성했습니다."

SPONSOR_PROMPT = """너는 체험단 가이드 분석가야. [가이드]에서 원고가 반드시 지켜야 할 조건만 뽑아 JSON으로 출력한다.
{"필수키워드": ["..."], "필수링크": ["..."], "필수문구": ["..."], "금지표현": ["..."], "최소사진": 숫자 또는 null, "최소글자": 숫자 또는 null, "기타": ["..."]}
가이드에 없는 항목은 빈 배열이나 null. JSON만 출력."""


def extract_sponsor_rules(guide: str) -> dict:
    raw = call_llm(provider, model, ai_key, SPONSOR_PROMPT, f"[가이드]\n{guide}", temperature=0.1,
                   max_tokens=2000, fallback=gemini_fallback)
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    m = re.search(r"\{.*\}", raw, flags=re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


def sponsor_checks(body: str, titles: list, rules: dict, photos: int) -> list:
    """[(통과여부, 항목)]"""
    text = body + "\n" + "\n".join(titles or [])
    checks = []
    for k in rules.get("필수키워드", []) or []:
        checks.append((k.replace(" ", "") in text.replace(" ", ""), f"필수 키워드 '{k}'"))
    for l in rules.get("필수링크", []) or []:
        checks.append((l in text, f"필수 링크 {l[:40]}"))
    for ph in rules.get("필수문구", []) or []:
        checks.append((ph.replace(" ", "") in text.replace(" ", ""), f"필수 문구 '{ph[:30]}'"))
    for b in rules.get("금지표현", []) or []:
        checks.append((b not in text, f"금지 표현 '{b}' 없음"))
    if rules.get("최소사진"):
        checks.append((photos >= int(rules["최소사진"]), f"사진 {rules['최소사진']}장 이상 (지금 {photos}장)"))
    if rules.get("최소글자"):
        checks.append((body_len(body) >= int(rules["최소글자"]), f"{rules['최소글자']}자 이상 (지금 {body_len(body):,}자)"))
    first = "\n".join(body.strip().splitlines()[:6])
    checks.append((any(w in first for w in ("제공받", "지원받", "협찬", "원고료")), "대가 표시 문구가 글 첫 부분에 있음"))
    return checks


# ── 발행 준비도 ──
def unverified_number_lines(body: str) -> list:
    """가격·날짜 숫자가 있는데 출처 번호가 없는 줄 (정보성 글 사실 확인용)"""
    out = []
    for line in body.splitlines():
        t = line.strip()
        if t.startswith(("▶", "#")):
            continue
        if re.search(r"\d[\d,]*\s?(원|만\s?원)|\d{1,2}월\s?\d{1,2}일", t) and not CITE_RE.search(t) \
                and "확인 필요" not in t and "기준" not in t:
            out.append(t)
    return out


def readiness(post: dict, kw: str, q: dict, photos_target: int, target_lo: int = 0,
              recent: list = None, sponsor: list = None, extra: list = None) -> tuple:
    """100점 만점 점수 + [(통과, 항목, 배점)]"""
    body, titles = post.get("본문", ""), post.get("제목목록", [])
    n_chars, n_photo = q["글자수(공백제외)"], q["사진 표시"] + body.count("[🖼️")
    need_photo = photos_target if (photos_target and photos_target < 8) else max(8, min(photos_target or 8, 15))
    items = [
        (n_chars >= (target_lo or 1200), f"분량 {n_chars:,}자" + (f" (목표 {target_lo:,}자↑)" if target_lo else ""), 15),
        (3 <= q["키워드 반복"] <= 7, f"키워드 반복 {q['키워드 반복']}회 (3~7회)", 10),
        (bool(titles) and kw.replace(" ", "") in titles[0].replace(" ", "")[:20], "제목 앞쪽에 메인 키워드", 10),
        (n_photo >= need_photo, f"사진·이미지 {n_photo}장 (권장 {need_photo}장↑)", 10),
        (q["사진 최대 연속"] <= 2, "사진 2장 이하로 나눠 배치", 10),
        (not q["직접 채울 빈칸"], f"확인 필요 빈칸 {len(q['직접 채울 빈칸'])}곳", 15),
        (not q["AI 말투"], f"AI 말투 {len(q['AI 말투'])}건", 10),
        (not q["예전 글과 겹침"], f"예전 글과 겹치는 문장 {len(q['예전 글과 겹침'])}개", 15),
        (not q["반말 문장"], f"반말 메모체 {len(q['반말 문장'])}줄", 5),
    ]
    dup = ""
    for r in recent or []:
        if kw and kw.replace(" ", "") in r["title"].replace(" ", ""):
            dup = f"{r['title']} ({r['date']})"
            break
    items.append((not dup, "같은 키워드로 쓴 최근 글 없음" + (f" — 겹침: {dup}" if dup else ""), 0))
    for ok, label in sponsor or []:
        items.append((ok, "[체험단] " + label, 0))
    for ok, label in extra or []:
        items.append((ok, label, 10))
    if extra:   # 정보성 글: 배점을 100점 기준으로 다시 맞춤
        total_w = sum(w for _, _, w in items) or 100
        score_raw = sum(w for ok, _, w in items if ok)
        score = round(score_raw * 100 / total_w)
        if sponsor and not all(ok for ok, _ in sponsor):
            score = min(score, 79)
        return score, items
    score = sum(w for ok, _, w in items if ok)
    if sponsor and not all(ok for ok, _ in sponsor):
        score = min(score, 79)   # 체험단 조건을 못 지키면 발행 불가 수준으로
    return score, items


def show_readiness(score: int, items: list):
    color = C["olive"] if score >= 85 else (C["accent"] if score >= 65 else "#B4442F")
    verdict = "바로 발행해도 좋아요" if score >= 85 else ("조금만 다듬으면 돼요" if score >= 65 else "아직 손볼 곳이 많아요")
    rows = "".join(
        f'<div style="display:flex;gap:8px;padding:3px 0;font-size:.88rem;">'
        f'<span style="color:{C["olive"] if ok else "#B4442F"};font-weight:700;">{"✔" if ok else "✕"}</span>'
        f'<span style="color:{C["ink"] if ok else "#8A3B2A"};">{html.escape(lbl)}</span></div>'
        for ok, lbl, *_ in items)
    st.markdown(
        f'<div class="np-card" style="display:flex;gap:22px;align-items:flex-start;">'
        f'<div style="min-width:120px;text-align:center;"><div class="l">발행 준비도</div>'
        f'<div style="font-size:2.6rem;font-weight:800;color:{color};line-height:1.1;">{score}</div>'
        f'<div class="d">{verdict}</div></div><div style="flex:1;display:grid;grid-template-columns:1fr 1fr;column-gap:20px;">{rows}</div></div>',
        unsafe_allow_html=True)


# ════════════════════════════════════════════════════════════════
# 4-1. 비밀번호 잠금 (Secrets에 APP_PASSWORD가 있을 때만)
#      공개 앱은 주소를 아는 누구나 열 수 있어서, 내 API 사용량을 남이 쓰지 못하게 막아요.
# ════════════════════════════════════════════════════════════════

_pw = secret("APP_PASSWORD")
if _pw and not st.session_state.get("unlocked"):
    st.title("🔒 블로그 오토파일럿")
    typed = st.text_input("비밀번호를 입력하세요", type="password")
    if typed:
        if hmac.compare_digest(typed, _pw):
            st.session_state["unlocked"] = True
            st.rerun()
        else:
            st.error("비밀번호가 달라요.")
    st.stop()


# ════════════════════════════════════════════════════════════════
# 5. 사이드바 — 키 설정
# ════════════════════════════════════════════════════════════════

with st.sidebar:
    st.header("⚙️ 설정")
    with st.expander("🔑 네이버 검색광고 API (검색량)", expanded=False):
        sa_cid = st.text_input("CUSTOMER_ID", secret("SEARCHAD_CUSTOMER_ID"))
        sa_acc = st.text_input("액세스라이선스", secret("SEARCHAD_ACCESS_LICENSE"), type="password")
        sa_sec = st.text_input("비밀키", secret("SEARCHAD_SECRET_KEY"), type="password")
    with st.expander("🔑 네이버 검색·데이터랩 (문서수·트렌드)", expanded=False):
        kind_label = st.radio(
            "키를 어디서 받았나요?", ["NAVER API HUB (네이버 클라우드)", "네이버 개발자센터 (예전 키)"],
            index=0 if secret("NAVER_API_TYPE", "hub") == "hub" else 1,
            help="2026년 7월 말 이후 새로 받은 키는 NAVER API HUB예요.")
        nv_kind = "hub" if kind_label.startswith("NAVER API HUB") else "legacy"
        nv_id = st.text_input("Client ID", secret("NAVER_CLIENT_ID"))
        nv_sec = st.text_input("Client Secret", secret("NAVER_CLIENT_SECRET"), type="password")
    with st.expander("🤖 AI 글쓰기 (무료)", expanded=False):
        provider = st.radio("AI 서비스", ["Gemini", "Groq", "Claude"], horizontal=True,
                            help="Gemini·Groq는 무료 한도 안에서 무료예요. Claude는 유료예요.")
        gemini_fallback = False
        if provider == "Gemini":
            ai_key = st.text_input("Gemini API Key", secret("GEMINI_API_KEY"), type="password")
            model = st.selectbox("모델", GEMINI_MODELS + ["직접 입력"])
            gemini_fallback = st.checkbox(f"한도 초과·서버 붐빔 시 {GEMINI_FALLBACK}로 자동 전환", value=True)
        elif provider == "Groq":
            ai_key = st.text_input("Groq API Key", secret("GROQ_API_KEY"), type="password")
            model = st.selectbox("모델", GROQ_MODELS + ["직접 입력"])
        else:
            ai_key = st.text_input("Anthropic API Key (유료)", secret("ANTHROPIC_API_KEY"), type="password")
            model = st.selectbox("모델", CLAUDE_MODELS + ["직접 입력"])
        if model == "직접 입력":
            model = st.text_input("모델 ID")
        st.caption("무료 한도·서버 붐빔이면 잠깐 쉬고 최대 2번 자동으로 다시 시도해요.")

    with st.expander("🎨 이미지 생성 (썸네일·무드 사진)", expanded=False):
        img_key = st.text_input("Gemini API Key (이미지용)", secret("GEMINI_API_KEY"), type="password",
                                key="img_key", help="AI 글쓰기와 같은 키를 써요. 비워두면 그라데이션 배경으로 만들어요.")
        img_model = st.selectbox("이미지 모델", IMAGE_MODELS + ["직접 입력"], key="img_model_sel")
        if img_model == "직접 입력":
            img_model = st.text_input("이미지 모델 ID", key="img_model_custom")
        st.caption("무료 키는 이미지 모델이 막혀 있는 경우가 많아요. 실패하면 자동으로 그라데이션 배경을 써요.")

    has_searchad = all([sa_cid, sa_acc, sa_sec])
    has_naver = all([nv_id, nv_sec])
    has_ai = bool(ai_key)

    st.divider()
    st.caption("연결 상태")
    _dot = lambda ok: f'<span class="np-dot" style="background:{C["olive"] if ok else C["line"]}"></span>'
    st.markdown(
        '<div class="np-status">'
        f'<div>{_dot(has_searchad)}검색량 (검색광고)</div>'
        f'<div>{_dot(has_naver)}문서수·트렌드 (네이버 검색)</div>'
        f'<div>{_dot(has_ai)}AI 원고 ({provider})</div></div>', unsafe_allow_html=True)
    demo = st.toggle("데모 모드 (가짜 데이터)", value=not (has_searchad or has_ai))
    if demo:
        st.info("데모 모드: 화면 흐름만 확인용이에요. 숫자는 실제 값이 아닙니다.")


# ════════════════════════════════════════════════════════════════
# 6. 메인 화면
# ════════════════════════════════════════════════════════════════

st.markdown(
    '<div class="np-hero"><div><h1>📝 블로그 오토파일럿</h1>'
    '<p>검색은 많고 경쟁은 적은 키워드를 찾고, 내 경험과 사진으로 네이버용 원고까지</p></div>'
    '<span class="np-chip">noori_world</span></div>', unsafe_allow_html=True)

if st.session_state.get("_pending_kw"):          # 캘린더에서 고른 키워드를 입력칸에 반영
    _pk = st.session_state.pop("_pending_kw")
    st.session_state["main_kw"] = _pk
    st.session_state["info_kw"] = _pk
if st.session_state.get("_store_error"):
    st.warning("🗂 " + st.session_state["_store_error"])

tab1, tab2, tab_info, tab_box, tab_cal, tab3 = st.tabs(
    ["🔥 1. 주제 발굴", "✍️ 2. 방문 후기", "📚 3. 정보성 글", "🗂 보관함", "📅 시즌 캘린더", "📌 운영 가이드"])

# ─────────────────────────── TAB 1 ───────────────────────────
with tab1:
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
                txt = call_llm(
                    provider, model, ai_key,
                    "너는 네이버 키워드 분석가야. 쉼표로 구분된 키워드만 출력해.",
                    f"{month}월에 네이버에서 검색이 늘어나는 '{category}' 블로그 주제 키워드 12개를 "
                    f"골라줘.{' 지역은 ' + region + ' 기준으로 조합해줘.' if region else ''} "
                    "2~3어절 이내의 실제 사람들이 검색할 법한 표현으로, 쉼표로만 구분해서.",
                    temperature=0.6, max_tokens=1500,
                )
                txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S)
                new = [s.strip(" .#\n") for s in re.split(r"[,\n]", txt) if s.strip(" .#\n")]
                st.session_state["seed_override"] = new[:15]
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
            docs, growth = [], {}
            if demo:
                docs = df.get("_docs", pd.Series([None] * len(df))).tolist()
                growth = dict(zip(df["키워드"], df.get("_growth", [None] * len(df))))
            elif has_naver:
                doc_err = None
                for i, kw in enumerate(df["키워드"]):
                    try:
                        docs.append(blog_search(kw, nv_id, nv_sec, 1, nv_kind)["total"])
                    except Exception as e:
                        docs.append(None)
                        doc_err = doc_err or e
                    prog.progress(35 + int(40 * (i + 1) / len(df)), f"문서수 확인 중... {kw}")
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
        st.subheader("🏆 오늘의 추천 TOP 5")
        cols = st.columns(5)
        for i, (col, (_, r)) in enumerate(zip(cols, df.head(5).iterrows())):
            with col:
                trend = f" · 상승 {r['상승률']}배" if pd.notna(r["상승률"]) else ""
                kpi_card(f"{r['등급']}등급 · {r['점수']}점", r["키워드"],
                         f"월 검색 {r['월간검색량']:,}{trend}", key=f"top5_{i}")
        s_n = int((df["등급"] == "S").sum())
        blue = int((pd.to_numeric(df["경쟁비율"], errors="coerce") < 1).sum())
        rising = int((pd.to_numeric(df["상승률"], errors="coerce") >= 1.2).sum())
        badge_row([(f"S등급 {s_n}개", "default"), (f"블루오션 {blue}개", "secondary"),
                   (f"뜨는 중 {rising}개", "outline")], key="kw_badges")

        st.subheader("📊 전체 키워드")
        st.caption("경쟁비율 = 블로그 문서수 ÷ 월간 검색량 (1 미만이면 검색 대비 글이 부족한 '블루오션') · "
                   "상승률 = 최근 7일 ÷ 이전 4주 검색 추이 (1.2 이상이면 뜨는 중)")
        used = used_keywords()
        df = df.copy()
        df["이미 씀"] = df["키워드"].apply(lambda k: ("✔ " + already_written(k, used)[:24]) if already_written(k, used) else "")
        show = ["등급", "점수", "키워드", "이미 씀", "월간검색량", "모바일", "블로그문서수", "경쟁비율", "상승률", "광고경쟁도"]
        if (df["이미 씀"] != "").any():
            st.caption("✔ 이미 씀 = 보관함이나 내 블로그 최근 글에 같은 키워드가 있어요. 같은 키워드로 또 쓰면 내 글끼리 순위를 나눠 가져요.")
        st.dataframe(
            df[show], width="stretch", hide_index=True,
            column_config={
                "점수": st.column_config.ProgressColumn("점수", min_value=0, max_value=100, format="%d"),
                "월간검색량": st.column_config.NumberColumn(format="%d"),
                "모바일": st.column_config.NumberColumn(format="%d"),
                "블로그문서수": st.column_config.NumberColumn(format="%d"),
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

# ─────────────────────────── TAB 2 ───────────────────────────
def write_post(user_prompt: str, system: str, kw: str, temperature: float = 0.5,
               images=None, search: bool = False) -> dict:
    """원고 1회 생성 (무료 한도 절약: 자동 재호출 없음, 제목이 모자랄 때만 보충)"""
    raw = call_llm(provider, model, ai_key, system, user_prompt, temperature=temperature,
                   max_tokens=8000, images=images, search=search, fallback=gemini_fallback)
    post = parse_post(raw)
    post["_meta"] = dict(LLM_META)
    return ensure_titles(post, kw)


def show_meta(post: dict):
    meta = post.get("_meta") or {}
    if not meta:
        return
    notes = []
    if meta.get("model") and meta.get("model") != model:
        notes.append(f"한도 때문에 **{meta['model']}** 모델로 썼어요.")
    if meta.get("search_requested") and not meta.get("search_used"):
        notes.append("Google 검색이 무료 한도에서 막혀서 **검색 없이** 썼어요. 숫자는 꼭 직접 확인하세요.")
    if notes:
        st.warning(" ".join(notes))


def show_polish_button(state_key: str, evidence: str, kw: str, images=None):
    post = st.session_state.get(state_key)
    if not post:
        return
    if post.get("수정내역"):
        with st.expander("✨ 검수에서 고친 내용", expanded=True):
            st.markdown(post["수정내역"])
    if st.button("✨ AI 티·지어낸 내용 자동 검수 및 다듬기", key=f"polish_{state_key}", width="stretch",
                 help="메모·사진·자료와 원고를 대조해 지어낸 내용과 모순을 지우고 말투를 다듬어요. AI를 한 번 더 호출해요."):
        if demo or not has_ai:
            st.warning("AI 키를 넣으면 쓸 수 있어요.")
            return
        with st.spinner("원고를 검수하고 다듬는 중..."):
            try:
                st.session_state[state_key] = polish_post(post, evidence, kw, images)
                st.rerun()
            except Exception as e:
                st.error(f"검수 실패: {e}")


SECTION_IMG_PROMPT = """You write short English photo prompts for blog section cards.
For each Korean section (title + items), describe ONE realistic, appetizing editorial photo that fits the section's mood.
Rules: photo description only; no text, no letters, no logos, no brand names, no recognizable faces; 15-30 words each.
Output JSON only: {"<section title exactly as given>": "<prompt>", ...}"""


def section_image_prompts(sections: list, kw: str) -> dict:
    """섹션 카드마다 어울리는 영문 사진 프롬프트 (AI 1회 호출). 실패하면 기본 문장"""
    base = (f"Warm editorial lifestyle photo for a Korean blog post about {kw}, soft natural light, "
            "shallow depth of field, cozy seasonal mood")
    if demo or not has_ai or not sections:
        return {t: base for t, _ in sections}
    listing = "\n".join(f"- {t}: {', '.join(l[:5])}" for t, l in sections)
    try:
        raw = call_llm(provider, model, ai_key, SECTION_IMG_PROMPT, f"Blog keyword: {kw}\nSections:\n{listing}",
                       temperature=0.6, max_tokens=2000, fallback=gemini_fallback)
        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
        m_ = re.search(r"\{.*\}", raw, flags=re.S)
        got = json.loads(m_.group(0)) if m_ else {}
    except Exception:
        got = {}
    return {t: (got.get(t) or base) for t, _ in sections}


def group_fact_blocks(body: str, unv: list) -> list:
    """확인할 줄을 매장(◾)·섹션 단위로 묶기 → [{name, lines}]"""
    want = set(unv)
    blocks, name, section = [], "", "도입·요약"
    for raw in body.splitlines():
        t = raw.strip()
        if t.startswith("▶"):
            section, name = t.lstrip("▶ ").split(":")[0].strip(), ""
            continue
        if t.startswith("◾"):
            name = re.sub(r"\s*\(.*?\)", "", t.lstrip("◾ ").replace("**", "")).strip()
            continue
        if t.startswith(("❓", "☑️")):
            section, name = ("자주 묻는 질문" if t.startswith("❓") else "체크리스트"), ""
            continue
        if t in want:
            label = name or section
            if not blocks or blocks[-1]["name"] != label:
                blocks.append({"name": label, "lines": []})
            blocks[-1]["lines"].append(t)
    return blocks


VERIFY_PROMPT = """너는 꼼꼼한 팩트체커야. [블록]마다 원고 줄들이 [근거 자료](네이버 뉴스·블로그 요약)로 뒷받침되는지 판단한다.
- 판정: "확인"(근거 자료에 같은 숫자·날짜가 있음, 60만원=600,000원처럼 표기만 다른 것도 확인), "다름"(근거 자료에 다른 숫자·날짜가 있음), "못찾음"(관련 정보 없음).
- 근거는 자료 번호로. "다름"이면 자료에 적힌 값을 note에 적는다.
- 일반적인 조언(혼잡하니 일찍 가세요 등)은 "확인"이 아니라 "일반"으로 판정한다.
JSON 배열만 출력: [{"line": "원고 줄 그대로", "status": "확인|다름|못찾음|일반", "source": 번호 또는 null, "note": "짧게"}]"""


@st.cache_data(ttl=3600, show_spinner=False)
def _verify_snippets(query: str, cid: str, csec: str, kind: str) -> list:
    clean = lambda x: html.unescape(re.sub(r"<[^>]+>", "", x or "")).strip()
    out = []
    for src, sort, n in (("news", "sim", 6), ("blog", "sim", 4)):
        try:
            r = requests.get(NAVER_ENDPOINTS[kind][src], params={"query": query, "display": n, "sort": sort},
                             headers=naver_headers(kind, cid, csec), timeout=10)
            r.raise_for_status()
            for it in r.json().get("items", []):
                out.append({"title": clean(it.get("title")), "desc": clean(it.get("description")),
                            "link": it.get("originallink") or it.get("link", "")})
        except Exception:
            continue
    return out


def _num_tokens(text: str) -> set:
    """60만원·600,000원·12월 20일 → 비교용 숫자 표기 모음"""
    toks = set()
    for m_ in re.finditer(r"(\d[\d,]*)\s?(만)?\s?원", text):
        v = int(m_.group(1).replace(",", "")) * (10000 if m_.group(2) else 1)
        toks.add(f"{v}원")
    for m_ in re.finditer(r"(\d{1,2})월\s?(\d{1,2})일", text):
        toks.add(f"{int(m_.group(1))}/{int(m_.group(2))}")
    for m_ in re.finditer(r"\b(\d{1,2})/(\d{1,2})\b", text):
        toks.add(f"{int(m_.group(1))}/{int(m_.group(2))}")
    return toks


def auto_verify(blocks: list, kw: str) -> dict:
    """매장별로 네이버 뉴스·블로그를 찾아 원고 숫자와 대조 → {줄: {status, link, note}}"""
    core = " ".join(kw.split()[1:]) if len(kw.split()) >= 3 else kw
    results, bundle, refs = {}, [], []
    for b_ in blocks:
        snips = _verify_snippets(f"{b_['name']} {core}".strip(), nv_id, nv_sec, nv_kind) if has_naver else []
        start = len(refs) + 1
        refs.extend(snips)
        idx_text = "\n".join(f"[{start + i}] {sn['title']} — {sn['desc']}" for i, sn in enumerate(snips)) or "(없음)"
        bundle.append(f"[블록] {b_['name']}\n원고 줄:\n" + "\n".join(f"- {l}" for l in b_["lines"]) +
                      f"\n근거 자료:\n{idx_text}")
        # 1차: 숫자 표기 직접 대조 (AI 없이도 동작)
        snip_toks = set().union(*[_num_tokens(sn["title"] + " " + sn["desc"]) for sn in snips]) if snips else set()
        for l in b_["lines"]:
            lt = _num_tokens(l)
            if lt and lt <= snip_toks:
                src = next((i for i, sn in enumerate(snips) if lt & _num_tokens(sn["title"] + " " + sn["desc"])), 0)
                results[l] = {"status": "확인", "link": snips[src]["link"], "note": "숫자 일치"}
    # 2차: AI 대조 (표기가 다르거나 일부만 맞는 줄)
    rest = [l for b_ in blocks for l in b_["lines"] if l not in results]
    if rest and has_ai and not demo:
        try:
            raw = call_llm(provider, model, ai_key, VERIFY_PROMPT, "\n\n".join(bundle), temperature=0.1,
                           max_tokens=6000, fallback=gemini_fallback)
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
            m_ = re.search(r"\[.*\]", raw, flags=re.S)
            for it in (json.loads(m_.group(0)) if m_ else []):
                line = it.get("line", "").strip()
                match = next((l for l in rest if l == line or l[:30] == line[:30]), None)
                if not match:
                    continue
                src = it.get("source")
                link = refs[src - 1]["link"] if isinstance(src, int) and 0 < src <= len(refs) else ""
                results[match] = {"status": it.get("status", "못찾음"), "link": link, "note": it.get("note", "")}
        except Exception:
            pass
    for l in rest:
        results.setdefault(l, {"status": "못찾음", "link": "", "note": ""})
    return results


def show_post(post: dict, kw: str, key: str, photos_target: int = 0, target_lo: int = 0, sponsor: list = None,
              info_mode: bool = False):
    q = quality_check(post["본문"], kw, photos_target)
    extra, unv, ukeys, checked = [], [], [], 0
    if info_mode:
        unv = unverified_number_lines(post["본문"])
        ukeys = [f"unv_{key}_{hashlib.md5(l.encode()).hexdigest()[:8]}" for l in unv]
        checked = sum(1 for k in ukeys if st.session_state.get(k))
        extra.append((checked == len(unv), f"출처 없는 가격·날짜 확인 {checked}/{len(unv)}줄"
                      + (" — 아래 목록에서 확인한 줄을 체크하세요" if checked < len(unv) else "")))
    score, items = readiness(post, kw, q, photos_target, target_lo, my_recent_posts(), sponsor, extra)
    show_readiness(score, items)
    if info_mode and unv:
        vres = st.session_state.get(f"verify_{key}", {})
        left_n = len(unv) - checked
        with st.expander(f"🔎 발행 전에 확인할 숫자 {len(unv)}줄 (남은 {left_n}줄)", expanded=bool(vres)):
            v1, v2 = st.columns([1.3, 2])
            with v1:
                if st.button("🤖 자동으로 확인하기", type="primary", width="stretch", key=f"verify_btn_{key}",
                             disabled=not (has_naver or demo),
                             help="매장별로 네이버 뉴스·블로그를 찾아 원고 숫자와 대조해요. 확인된 줄은 자동으로 체크돼요."):
                    with st.spinner("매장별로 기사·블로그를 찾아 대조하는 중... (30초~1분)"):
                        blocks = group_fact_blocks(post["본문"], unv)
                        vres = auto_verify(blocks, kw) if not demo else {
                            l: {"status": ["확인", "못찾음", "다름"][i % 3], "link": "https://example.com", "note": "데모"}
                            for i, l in enumerate(unv)}
                    st.session_state[f"verify_{key}"] = vres
                    for line, k in zip(unv, ukeys):
                        if vres.get(line, {}).get("status") in ("확인", "일반"):
                            st.session_state[k] = True
                    st.rerun()
            with v2:
                if vres:
                    cnt = {s_: sum(1 for v in vres.values() if v["status"] == s_) for s_ in ("확인", "일반", "다름", "못찾음")}
                    st.caption(f"✅ 확인 {cnt['확인']} · 💬 일반 조언 {cnt['일반']} · ⚠️ 출처와 다름 {cnt['다름']} · "
                               f"❓ 못 찾음 {cnt['못찾음']} — ⚠️·❓ 줄만 공식 채널에서 직접 확인하면 돼요.")
                else:
                    st.caption("버튼을 누르면 출처에서 확인된 줄은 자동 체크되고, 출처와 다르거나 못 찾은 줄만 남아요.")
            icon = {"확인": "✅", "일반": "💬", "다름": "⚠️", "못찾음": "❓"}
            blocks = group_fact_blocks(post["본문"], unv)
            kmap = dict(zip(unv, ukeys))
            order = {"다름": 0, "못찾음": 1, "": 2, "일반": 3, "확인": 4}
            for b_ in sorted(blocks, key=lambda b: min(order.get(vres.get(l, {}).get("status", ""), 2) for l in b["lines"])):
                st.markdown(f"**{b_['name']}**")
                for line in b_["lines"]:
                    v = vres.get(line, {})
                    tag = icon.get(v.get("status", ""), "")
                    note = f" — {v['note']}" if v.get("note") and v.get("status") in ("다름",) else ""
                    lc1, lc2 = st.columns([6, 1])
                    with lc1:
                        st.checkbox(f"{tag} {line[:110]}{note}", key=kmap[line])
                    with lc2:
                        if v.get("link"):
                            st.link_button("출처", v["link"], width="stretch")
    if q["예전 글과 겹침"]:
        st.error(f"⚠️ 예전 블로그 글과 똑같은 문장 {len(q['예전 글과 겹침'])}개 — 그대로 올리면 네이버가 유사 문서로 볼 수 있어요. "
                 "'검수 및 다듬기'를 누르거나 직접 바꿔주세요:\n\n" + "\n".join(f"- {h}" for h in q["예전 글과 겹침"][:8]))
    if q["사진 최대 연속"] >= 3:
        st.warning(f"📷 사진이 {q['사진 최대 연속']}장 연달아 붙어 있어요. '검수 및 다듬기'를 누르면 1~2장씩 나누고 설명을 붙여요.")
    if q["반말 문장"]:
        st.warning("반말 메모체가 남아 있어요: " + " / ".join(q["반말 문장"][:4]))
    if q["AI 말투"]:
        st.warning("AI 말투 발견: " + ", ".join(sorted(set(q["AI 말투"]))) + " → '검수 및 다듬기'를 누르거나 직접 고쳐주세요.")
    return q


def finishing_tools(post: dict, kw: str, key: str, kind: str, files=None, extra: dict = None):
    """발행 도구: 서식째 복사 · 사진 순서 ZIP · 보관함 저장"""
    st.markdown("#### 🧰 발행 도구")
    mapping, zip_bytes = {}, None
    if files:
        zip_bytes, mapping = photos_zip(files, post["본문"])
    pub_body = strip_cites(post["본문"])          # 발행용: 출처 번호 제거
    html_body = body_to_html(pub_body, mapping)
    rich_copy_button(html_body, pub_body, key=f"copy_{key}")
    if pub_body != post["본문"]:
        st.caption("복사할 때 본문의 출처 번호([3] 같은 것)는 자동으로 빠져요. 출처 목록은 위 '참고한 자료'에 있어요.")
    t2, t3 = st.columns(2) if files else (None, st.container())
    if files:
        with t2:
            st.download_button("🗂 사진 순서대로 ZIP 받기", zip_bytes, f"{safe_name(kw)}_사진.zip", "application/zip",
                               width="stretch", key=f"zip_{key}",
                               help="원고에 나오는 순서대로 01_, 02_… 이름을 붙였어요. 에디터에 한꺼번에 끌어 넣으면 순서대로 들어가요.")
    with t3:
        if st.button("💾 보관함에 저장", width="stretch", key=f"save_{key}"):
            data = load_data()
            data["posts"].insert(0, new_post_record(post, kw, kind, extra))
            ok = save_data(data)
            st.toast("보관함에 저장했어요 🗂" if ok else "저장에 실패했어요. 위쪽 안내를 확인하세요.")
    with st.expander("👀 서식 미리보기 (복사 버튼이 안 되면 여기를 드래그해서 복사)"):
        st.markdown(f'<div style="background:#fff;border-radius:12px;padding:18px 22px;">{html_body}</div>',
                    unsafe_allow_html=True)


def fix_instructions(post: dict, kw: str, q: dict, need_images: int, info_mode: bool) -> list:
    """발행 준비도에서 AI가 고칠 수 있는 항목만 수정 지시문으로"""
    body = post["본문"]
    out = []
    if q["키워드 반복"] < 3:
        out.append(f"메인 키워드 '{kw}'가 {q['키워드 반복']}번뿐이야. 소제목 1곳, 자주 묻는 질문이나 본문 1곳, 마무리 1곳에 "
                   "자연스럽게 넣어 총 4~5번이 되게 해. 억지 반복은 금지.")
    if info_mode:
        n_img = body.count("[🖼️")
        if n_img < need_images:
            out.append(f"[🖼️ 이미지: 종류 - 내용] 자리가 {n_img}개뿐이야. 6~7개로 늘려. 대표 썸네일 1, 무드 사진 2, "
                       "공식 캡처 2, 요약 카드 1~2 비율로, 소제목마다 최소 1개. ===이미지기획===도 같은 개수로 다시 써.")
    elif q["사진 표시"] < need_images:
        out.append(f"[📷 사진] 자리가 {q['사진 표시']}개뿐이야. 내용 흐름에 맞게 {need_images}개 이상으로 늘려.")
    if q["사진 최대 연속"] >= 3:
        out.append("사진 표시가 3개 이상 연달아 있는 곳을 1~2장씩 나누고, 각 사진 아래에 그 사진 설명 문단을 붙여.")
    if q["AI 말투"]:
        out.append("이 표현들을 담백한 해요체로 바꿔: " + ", ".join(sorted(set(q["AI 말투"]))))
    if q["반말 문장"]:
        out.append("반말 메모체 문장을 해요체로 바꿔: " + " / ".join(q["반말 문장"][:5]))
    if q["예전 글과 겹침"]:
        out.append("예전 글과 똑같은 문장을 새 표현으로 바꿔: " + " / ".join(q["예전 글과 겹침"][:5]))
    return out


def score_up_tools(state_key: str, prompt_key: str, system_key: str, kw: str, q: dict, need_images: int,
                   info_mode: bool, search_key: str = None, images=None):
    """🔧 점수 올리기 자동 수정 + ✏️ 직접 고치기"""
    post = st.session_state.get(state_key)
    if not post:
        return
    todo = fix_instructions(post, kw, q, need_images, info_mode)
    blanks = q["직접 채울 빈칸"]
    c1, c2 = st.columns([1.2, 1])
    with c1:
        label = f"🔧 점수 올리기 자동 수정 ({len(todo)}가지)" if todo else "🔧 AI가 고칠 항목 없음"
        if st.button(label, type="primary", width="stretch", disabled=not todo, key=f"fix_{state_key}",
                     help="키워드 반복·이미지 수·AI 말투·반말·사진 연속 배치를 한 번에 고쳐요. 새 사실은 추가하지 않아요."):
            if demo or not has_ai or not st.session_state.get(prompt_key):
                st.warning("AI 키를 넣고 원고를 한 번 만든 뒤에 쓸 수 있어요.")
            else:
                with st.spinner("점수 깎인 부분을 고치는 중..."):
                    try:
                        up = (st.session_state[prompt_key] + f"\n\n[이전 원고]\n{post['본문']}\n\n[수정 요청 — 아래만 고치고 "
                              "나머지 내용·사실·출처 번호·빈칸은 그대로 둬. 같은 출력 형식으로 전체를 다시 써]\n- " + "\n- ".join(todo))
                        new = write_post(up, st.session_state[system_key], kw, temperature=0.4, images=images,
                                         search=st.session_state.get(search_key, False) if search_key else False)
                        for k_ in ("이미지기획", "요약카드", "참고자료", "차별화포인트"):
                            new[k_] = new.get(k_) or post.get(k_, "")
                        st.session_state[state_key] = new
                        st.rerun()
                    except Exception as e:
                        st.error(f"자동 수정 실패: {e}")
    with c2:
        if blanks:
            st.caption(f"✍️ 빈칸 {len(blanks)}곳은 AI가 채울 수 없어요(지어내면 안 되니까요). "
                       "아래 '본문 직접 고치기'에서 확인한 정보로 채우면 점수가 올라가요.")
    with st.expander("✏️ 본문 직접 고치기 (고치고 '적용'을 누르면 점수가 바로 다시 계산돼요)"):
        edited = st.text_area("본문", post["본문"], height=360, key=f"edit_{state_key}_{hash(post['본문']) % 10**8}",
                              label_visibility="collapsed")
        if st.button("적용", key=f"apply_{state_key}"):
            post["본문"] = edited
            st.session_state[state_key] = post
            st.rerun()


# ─────────────────────────── TAB 2 ───────────────────────────
with tab2:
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

        # ── 사진 ──
        files = st.file_uploader("📷 이번에 찍은 사진 (여러 장, 메뉴판 사진도 좋아요)",
                                 type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True)
        photo_names = [f.name for f in files] if files else []
        if files:
            st.caption(f"{len(files)}장 · " + ("Gemini·Claude는 사진을 직접 보고 써요 (메뉴판 가격도 읽어요)."
                                              if provider != "Groq" else
                                              "Groq는 사진을 볼 수 없어서 파일명 순서대로 자리만 잡아요. 사진을 읽게 하려면 Gemini를 고르세요."))
            photos = len(files)
        else:
            photos = st.slider("사진 없이 쓸 때: 올릴 사진 장수", 5, 30, 12)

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

        competitors = []
        if kw and has_naver and not demo:
            try:
                competitors = blog_search(kw, nv_id, nv_sec, 10, nv_kind)["items"]
            except Exception:
                competitors = []

        # ── 인터뷰 ──
        st.markdown("**🙋 AI 인터뷰** — 한두 단어씩만 답해도 재료가 풍부해져요.")
        if st.button("질문 받기", disabled=not kw):
            try:
                if demo or not has_ai:
                    qs = DEMO_QUESTIONS
                else:
                    comp_titles = "\n".join(f"- {c['title']} — {c.get('desc', '')[:80]}" for c in competitors[:10]) or "- (없음)"
                    txt = call_llm(provider, model, ai_key, QUESTION_PROMPT,
                                   f"키워드: {kw}\n글 유형: {post_type}\n현재 메모: {memo or '(없음)'}\n"
                                   f"상위 노출 글:\n{comp_titles}", temperature=0.5, max_tokens=2000,
                                   fallback=gemini_fallback)
                    txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S)
                    qs = [re.sub(r"^[\s\-\d.)•*]+", "", l).strip() for l in txt.splitlines()]
                    qs = [q for q in qs if len(q) > 3][:8]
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

        use_my_style = st.toggle("✍️ 누리 블로그 말투로 쓰기", value=True)
        style, guide = "", ""
        if use_my_style:
            guide = NOORI_STYLE_GUIDE
            with st.expander("말투 규칙 보기 / 고치기"):
                guide = st.text_area("말투 규칙 (추상적인 톤 규칙만 · 예시 문장은 넣지 마세요)", NOORI_STYLE_GUIDE, height=200)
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
                    st.session_state["sponsor_rules"] = {"필수키워드": [kw] if kw else [], "최소사진": 15}
                else:
                    with st.spinner("가이드를 읽는 중..."):
                        try:
                            st.session_state["sponsor_rules"] = extract_sponsor_rules(sguide)
                        except Exception as e:
                            st.error(f"조건 뽑기 실패: {e}")
            r0 = st.session_state.get("sponsor_rules", {})
            c1, c2 = st.columns(2)
            with c1:
                sk = st.text_input("필수 키워드 (쉼표)", ", ".join(r0.get("필수키워드") or []), key="sp_kw")
                sl = st.text_input("필수 링크 (쉼표)", ", ".join(r0.get("필수링크") or []), key="sp_link")
                sph = st.text_input("필수 문구 (쉼표)", ", ".join(r0.get("필수문구") or []), key="sp_phrase")
            with c2:
                sb = st.text_input("금지 표현 (쉼표)", ", ".join(r0.get("금지표현") or []), key="sp_ban")
                smp = st.number_input("최소 사진 수", 0, 50, int(r0.get("최소사진") or 0), key="sp_photo")
                smc = st.number_input("최소 글자수", 0, 5000, int(r0.get("최소글자") or 0), step=100, key="sp_chars")
            disclosure = st.text_input("대가 표시 문구 (글 첫 부분에 넣어요)", DISCLOSURE, key="sp_disc")
            split = lambda t: [x.strip() for x in t.split(",") if x.strip()]
            sponsor_rules = {"필수키워드": split(sk), "필수링크": split(sl), "필수문구": split(sph),
                             "금지표현": split(sb), "최소사진": smp or None, "최소글자": smc or None,
                             "기타": r0.get("기타") or [], "대가표시": disclosure}
            st.caption("공정위 추천·보증 심사지침에 따라 대가를 받은 글은 그 사실을 눈에 잘 띄게 밝혀야 해요.")
        st.session_state["_sponsor_active"] = sponsor_rules if sponsor_on else None

        gen = st.button("🪄 원고 만들기", type="primary", width="stretch", disabled=not kw)

    with right:
        full_memo = memo.strip() + ("\n\n" + "\n".join(answers) if answers else "")
        info = {"가게 이름": shop, "주소/가는 법": addr, "카테고리": cat, "전화번호": tel,
                "영업시간": hours, "메뉴/가격": menu, "주차/웨이팅": park, "동행/목적": who}
        evidence = ("[가게 정보]\n" + "\n".join(f"{k}: {v}" for k, v in info.items() if v.strip()) +
                    f"\n\n[메모와 인터뷰]\n{full_memo or '(없음)'}" +
                    (f"\n\n[사진 파일명]\n{', '.join(photo_names)}" if photo_names else ""))
        images = prepare_images(files) if (files and provider != "Groq") else None
        if gen:
            if body_len(full_memo) < 60 and not files and not demo:
                st.info("재료가 적어서 글이 짧게 나올 수 있어요. 인터뷰에 답하거나 사진을 올리면 좋아져요.")
            with st.spinner("원고 쓰는 중..."):
                try:
                    if demo or not has_ai:
                        if not demo:
                            st.warning("AI 키가 없어서 예시 원고를 보여드려요.")
                        st.session_state["post"] = parse_post(demo_post(kw))
                    else:
                        up = build_user_prompt(kw, sub_kws, post_type, info, full_memo, photos, competitors,
                                               style, guide, photo_names, can_see_photos=bool(images))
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
                        st.session_state["post"] = write_post(up, system, kw, temperature=0.5, images=images)
                    st.session_state["post_kw"] = kw
                    st.session_state["post_photos"] = photos
                except Exception as e:
                    st.error(f"원고 생성 실패: {e}")

        post = st.session_state.get("post")
        if post:
            pkw = st.session_state.get("post_kw", kw)
            show_meta(post)
            sp = st.session_state.get("_sponsor_active")
            sp_checks = sponsor_checks(post["본문"], post["제목목록"], sp, len(photo_names) or
                                       quality_check(post["본문"], pkw, 0)["사진 표시"]) if sp else None
            q = show_post(post, pkw, "review", st.session_state.get("post_photos", photos), lo, sp_checks)
            score_up_tools("post", "last_prompt", "last_system", pkw, q,
                           max(8, min(st.session_state.get("post_photos", photos) or 8, 15)), False, images=images)
            show_polish_button("post", evidence + st.session_state.get("review_evidence_sp", ""), pkw, images)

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
                                st.session_state["post"] = write_post(up, st.session_state["last_system"], pkw,
                                                                      temperature=0.5, images=images)
                                st.rerun()
                            except Exception as e:
                                st.error(f"다시 쓰기 실패: {e}")

            st.markdown("#### 제목 후보")
            for t in post["제목목록"][:5]:
                st.code(t, language=None)
            st.markdown("#### 본문")
            st.caption("복사 → 스마트에디터에 붙여넣기 → [📷 사진: 파일명] 자리에 그 사진 넣기 → [✍️] 빈칸 채우기")
            st.code(post["본문"], language=None, wrap_lines=True)
            st.markdown("#### 해시태그")
            st.code(post["해시태그"], language=None, wrap_lines=True)
            if post.get("차별화포인트"):
                with st.expander("💡 상위 글과 다른 점"):
                    st.markdown(post["차별화포인트"])
            finishing_tools(post, pkw, "review", "방문 후기", files,
                            {"sponsor": bool(st.session_state.get("_sponsor_active"))})
            if q["직접 채울 빈칸"]:
                with st.expander(f"✍️ 발행 전 채울 빈칸 {len(q['직접 채울 빈칸'])}곳"):
                    for i, b in enumerate(q["직접 채울 빈칸"]):
                        st.checkbox(b, key=f"blank_{i}")
            full = (f"[제목 후보]\n" + "\n".join(post["제목목록"]) +
                    f"\n\n[본문]\n{post['본문']}\n\n[해시태그]\n{post['해시태그']}\n")
            st.download_button("⬇️ 원고 .txt 저장", full.encode("utf-8"),
                               f"{pkw.replace(' ', '_')}_{datetime.now():%m%d_%H%M}.txt")
        else:
            st.info("왼쪽에 키워드·사진·메모를 넣고 '원고 만들기'를 눌러주세요.")

# ─────────────────────────── TAB 정보성 글 ───────────────────────────
with tab_info:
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
        iuse_style = st.toggle("✍️ 누리 블로그 말투로 쓰기", value=True, key="info_style")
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
                        st.session_state["info_post"] = parse_post(demo_info_post(ikw))
                    else:
                        guide_block = f"\n[말투 가이드]\n{NOORI_STYLE_GUIDE}\n" if iuse_style else ""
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
                        st.session_state["info_post"] = write_post(up, isystem, ikw, temperature=0.4, search=use_search)
                    st.session_state["info_post_kw"] = ikw
                except Exception as e:
                    st.error(f"원고 생성 실패: {e}")

        ipost = st.session_state.get("info_post")
        if ipost:
            pkw = st.session_state.get("info_post_kw", ikw)
            show_meta(ipost)
            iq = show_post(ipost, pkw, "info", 6, ilo, info_mode=True)
            score_up_tools("info_post", "info_prompt", "info_system", pkw, iq, 6, True, search_key="info_search")
            grounding = (ipost.get("_meta") or {}).get("sources") or []
            show_polish_button("info_post", evidence_all + (
                "\n\n[Google 검색 출처]\n" + "\n".join(f"- {g['title']} {g['uri']}" for g in grounding)
                if grounding else ""), pkw)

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
                                st.session_state["info_post"] = write_post(
                                    up, st.session_state["info_system"], pkw, temperature=0.4,
                                    search=st.session_state.get("info_search", False))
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
            plan_rows = parse_image_plan(ipost.get("이미지기획", ""))
            mood_prompts = [r["prompt"] for r in plan_rows if r["prompt"]]
            footer = f"noori_world · {date.today():%Y.%m.%d} 기준"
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
                thumb_png = make_magazine_thumbnail(thumb_title, bg_bytes, badge=thumb_badge, watermark=BLOG_ID or "noori_world")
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
                        sp_all = section_image_prompts([x for x in sec if x[0] in picked_sec], pkw)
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
            import io as _io
            import zipfile as _zf
            zb = _io.BytesIO()
            with _zf.ZipFile(zb, "w") as z_:
                for i_, (label_, png_) in enumerate(cards, 1):
                    z_.writestr(f"{i_:02d}_{safe_name(label_)}.png", png_)
            st.download_button(f"🗂 이미지 {len(cards)}장 전부 ZIP으로 받기", zb.getvalue(), f"{safe_name(pkw)}_이미지.zip",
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
            full = (f"[제목 후보]\n" + "\n".join(ipost["제목목록"]) + f"\n\n[본문]\n{ipost['본문']}\n\n"
                    f"[해시태그]\n{ipost['해시태그']}\n")
            st.download_button("⬇️ 원고 .txt 저장", full.encode("utf-8"),
                               f"{pkw.replace(' ', '_')}_info_{datetime.now():%m%d_%H%M}.txt", key="info_dl")
        else:
            st.info("① 키워드 → ② (Gemini면) Google 검색 켜기 / 네이버 자료 모으기 → ③ 내가 확인한 정보 → ④ '정보성 원고 만들기'")

# ─────────────────────────── TAB 보관함 ───────────────────────────
STATUSES = ["초안", "사진 넣는 중", "발행 완료", "수정 필요"]


def rank_label(ranks: list) -> tuple:
    """(최근 순위 텍스트, 변화 텍스트, 조언)"""
    vals = [r.get("rank") for r in ranks]
    if not vals:
        return "확인 전", "", ""
    cur = vals[-1]
    cur_t = f"{cur}위" if cur else "100위 밖"
    change = ""
    if len(vals) >= 2:
        prev = vals[-2]
        a, b_ = (prev or 101), (cur or 101)
        change = "→ 그대로" if a == b_ else (f"▲ {a - b_}계단" if b_ < a else f"▼ {b_ - a}계단")
    tip = ""
    if len(vals) >= 2 and all((v or 101) > 30 for v in vals[-2:]):
        tip = "2번 연속 30위 밖이에요. 제목 앞쪽에 키워드를 다시 넣고, 첫 문단에 핵심 정보(가격·위치)를 올려보세요."
    elif cur and cur <= 10:
        tip = "상위 10위 안이에요 👍 이 글은 그대로 두고, 같은 지역 다른 키워드로 글을 늘려보세요."
    return cur_t, change, tip


with tab_box:
    data = load_data()
    posts = data["posts"]
    mode = store_mode()
    top = st.columns([3, 1.2])
    with top[0]:
        if mode == "github":
            st.success(f"🔒 비공개 저장소 `{DATA_REPO}`에 자동 저장 중이에요. 새로고침해도 남아 있어요.")
        else:
            st.warning("지금은 임시 보관 상태라 새로고침하면 사라져요. 운영 가이드 탭의 '보관함 영구 저장 설정'을 따라 하면 "
                       "GitHub 비공개 저장소에 자동 저장돼요. 그 전에는 아래 백업 파일로 보관하세요.")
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
                    rk = check_rank(p_["keyword"], BLOG_ID, p_.get("url", ""), nv_id, nv_sec, nv_kind)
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
                    found = next((r for r in my_recent_posts()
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

# ─────────────────────────── TAB 시즌 캘린더 ───────────────────────────
SEASON_EVENTS = [  # (월, 일, 이름, 키워드) — 날짜가 매년 같은 날만
    (1, 1, "신정·새해", ["신년 모임 장소", "새해 브런치"]),
    (2, 14, "발렌타인데이", ["발렌타인 디저트", "데이트 맛집"]),
    (3, 14, "화이트데이", ["화이트데이 디저트", "데이트 코스"]),
    (4, 5, "벚꽃 시즌", ["벚꽃 카페", "피크닉 도시락"]),
    (5, 5, "어린이날", ["아이랑 가기 좋은 맛집", "키즈 카페"]),
    (5, 8, "어버이날", ["어버이날 외식", "부모님 모시고 가기 좋은 식당"]),
    (6, 15, "빙수·여름 시작", ["빙수 맛집", "냉면 맛집"]),
    (7, 15, "복날 시즌 (매년 날짜 확인)", ["삼계탕 맛집", "보양식"]),
    (8, 1, "여름 휴가철", ["휴가 맛집", "물회 맛집"]),
    (9, 10, "가을 제철", ["전어", "대하구이"]),
    (10, 31, "할로윈", ["할로윈 디저트", "할로윈 카페"]),
    (11, 11, "빼빼로데이", ["빼빼로데이 선물", "디저트 카페"]),
    (11, 20, "방어·굴 시즌", ["방어회", "굴보쌈"]),
    (12, 25, "크리스마스", ["크리스마스 케이크 예약", "크리스마스 데이트 맛집"]),
    (12, 31, "연말·송년회", ["송년회 장소", "연말 모임 맛집"]),
]


def upcoming_events(today: date, weeks: int = 10) -> list:
    out = []
    for y in (today.year, today.year + 1):
        for m, d, name, kws in SEASON_EVENTS:
            ev = date(y, m, d)
            start, end = ev - timedelta(days=21), ev - timedelta(days=7)
            if today - timedelta(days=7) <= ev <= today + timedelta(weeks=weeks):
                out.append({"date": ev, "start": start, "end": end, "name": name, "kws": kws})
    return sorted(out, key=lambda e: e["date"])


with tab_cal:
    today = date.today()
    cal_region = st.text_input("내 주력 지역 (선택 · 키워드 앞에 붙여요)", key="cal_region", placeholder="예: 공릉역")
    used = used_keywords()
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
                             help=("이미 쓴 글: " + done) if done else "누르면 이 키워드가 글쓰기 탭에 들어가요"):
                    st.session_state["_pending_kw"] = full_kw
                    st.rerun()

    st.subheader("🗓 앞으로 10주 일정")
    plans = [p_ for p_ in load_data()["posts"] if p_.get("planned")]
    week0 = today - timedelta(days=today.weekday())
    rows = []
    for w in range(10):
        ws, we = week0 + timedelta(weeks=w), week0 + timedelta(weeks=w, days=6)
        write = [e["name"] for e in evs if e["start"] <= we and e["end"] >= ws]
        happen = [f"{e['name']} {e['date']:%m/%d}" for e in evs if ws <= e["date"] <= we]
        mine = [p_["title"][:20] for p_ in plans if ws.isoformat() <= p_["planned"] <= we.isoformat()]
        rows.append({"주": f"{ws:%m/%d} ~ {we:%m/%d}" + (" (이번 주)" if w == 0 else ""),
                     "✏️ 써두면 좋은 글": ", ".join(write), "🎉 시즌 당일": ", ".join(happen),
                     "📌 내 발행 예정": ", ".join(mine)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("시즌 글은 당일 2~3주 전에 올려야 검색이 몰릴 때 자리를 잡아요. "
               "'📌 내 발행 예정'은 보관함에서 원고마다 발행 예정일을 정하면 나타나요. 키워드 버튼을 누른 뒤 "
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

# ─────────────────────────── TAB 3 ───────────────────────────
with tab3:
    st.markdown("""
### 이 프로그램을 쓰는 순서
1. **주제 발굴** 탭에서 지역·시즌 넣고 → S·A등급 키워드 고르기 (다녀온 곳은 2번 탭, 가격·예약·모음 정리는 3번 탭)
2. 실제로 그 가게에 가서 사진 찍고, 폰 메모장에 느낀 점 막 적기
3. **방문 후기** 탭에 사진·메모를 넣고 초안 받기 → **✨ 검수 및 다듬기**로 지어낸 내용 정리
4. 스마트에디터에 붙여넣고 **빈칸 채우기 + 내 말투로 30% 이상 고치기** + 직접 찍은 사진 넣기
5. 발행

### 보관함 영구 저장 설정 (한 번만)
보관함은 GitHub **비공개** 저장소에 저장돼요. 코드가 있는 공개 저장소와는 따로 만들어요.
1. GitHub → **New repository** → 이름 `blog-data` → **Private** 선택 → **Add a README file** 체크 → Create
2. 오른쪽 위 프로필 사진 → **Settings** → 맨 아래 **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**
3. Repository access: **Only select repositories** → `blog-data` 선택
4. Permissions → Repository permissions → **Contents: Read and write** → Generate token → `github_pat_…` 복사
5. Streamlit Secrets에 추가:
```
BLOG_ID = "noori_world"
DATA_REPO = "내GitHub아이디/blog-data"
GITHUB_TOKEN = "github_pat_..."
```

### 왜 '완전 자동 발행'이 아닌가요?
네이버는 AI로 대량 생산된 글, 실제 경험이 없는 글을 걸러내는 쪽으로 검색 로직을 계속 강화하고 있어요.
자동 생성 → 자동 발행을 반복하면 블로그 전체가 검색에서 밀리는 이른바 '저품질'에 걸릴 위험이 커지고,
그러면 애드포스트 수익도 같이 0에 가까워져요. 그래서 이 프로그램은 **조사·구성·초안까지 자동**, **경험과 사진은 직접**으로 나눴어요.

### 발행 전 체크리스트
- [ ] 직접 찍은 사진 10장 이상 (다른 블로그·AI 이미지 X)
- [ ] [✍️] 빈칸 전부 채웠는지
- [ ] AI 말투 경고 0건
- [ ] 제목 앞쪽에 메인 키워드
- [ ] 지도(장소) 첨부
- [ ] 하루 1~2개까지만 발행 (한 번에 몰아서 X)

### 애드포스트 수익을 올리는 쪽으로 쓰려면
- 애드포스트 수익은 **조회수 × 체류시간**의 영향을 받아요. 사진 사이사이 짧은 문단 + 정보 요약 블록이 체류시간에 유리해요.
- 같은 지역 키워드를 꾸준히 쌓으면(예: 성수 맛집 시리즈) 그 지역 검색에서 블로그 신뢰도가 올라가요.
- 시즌 키워드는 **2~3주 먼저** 쓰는 게 좋아요. 12월 초에 '크리스마스 케이크', 11월 중순에 '방어'처럼요.
""")
