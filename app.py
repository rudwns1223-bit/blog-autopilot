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
# 0. 설정값 · 시즌 시드
# ════════════════════════════════════════════════════════════════

GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "llama-3.3-70b-versatile",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
]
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
            "trend": "https://naverapihub.apigw.ntruss.com/search-trend/v1/search",
            "id": "X-NCP-APIGW-API-KEY-ID", "secret": "X-NCP-APIGW-API-KEY"},
    "legacy": {"blog": "https://openapi.naver.com/v1/search/blog.json",
               "news": "https://openapi.naver.com/v1/search/news.json",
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
        "items": [{"title": clean(it.get("title")), "link": it.get("link"),
                   "date": it.get("postdate", "")} for it in j.get("items", [])],
    }


@st.cache_data(ttl=1800, show_spinner=False)
def naver_sources(query: str, cid: str, csec: str, kind: str = "hub") -> list:
    """정보성 글 재료: 최신 뉴스 10개 + 블로그 10개 (제목·요약·날짜·링크)"""
    clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()
    out = []
    for src, sort in (("news", "date"), ("blog", "sim")):
        r = requests.get(NAVER_ENDPOINTS[kind][src],
                         params={"query": query, "display": 10, "sort": sort},
                         headers=naver_headers(kind, cid, csec), timeout=10)
        r.raise_for_status()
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
    return out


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


def call_llm(provider: str, model: str, api_key: str, system: str, user: str,
             temperature: float = 0.8, max_tokens: int = 6000) -> str:
    if provider == "Groq":
        body = {
            "model": model, "temperature": temperature, "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        if model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "medium"
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=body, timeout=120,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Groq 오류 {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"] or ""
    # Claude
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": max_tokens, "temperature": temperature,
              "system": system, "messages": [{"role": "user", "content": user}]},
        timeout=120,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"Claude 오류 {r.status_code}: {r.text[:300]}")
    return "".join(b.get("text", "") for b in r.json().get("content", []))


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
    "맛집 방문 후기": "직접 방문한 식당 후기. 위치→분위기→메뉴·가격→맛 평가→팁→방문정보 요약 흐름.",
    "수산시장·시장 방문 후기": ("수산시장·전통시장 후기. 시장 입구·분위기 → 가게 고르고 흥정한 과정 → kg당 시세와 실제 낸 금액 → "
                          "회 뜨는 비용 → 초장집 이동·상차림비(1인 기준) → 맛 묘사 → 시장 이용 팁(시간대·주차·결제) → 방문 정보. "
                          "'가게 외관/내부' 대신 '시장 입구', '고르기·흥정', '초장집 상차림' 같은 소제목."),
    "카페 방문 후기": "직접 방문한 카페 후기. 분위기·좌석·콘센트·디저트·음료·사진 스팟 중심.",
    "지역 맛집 모음(리스트형)": "한 지역의 여러 가게를 3~5곳 소개하는 리스트형. 가게마다 한 줄 요약+추천 메뉴+가격대.",
    "시즌 정보 정리형": "제철 음식·시즌 이벤트 정보 정리(예: 크리스마스 케이크 예약 정리). 표처럼 정리된 정보 + 내 의견.",
}

SYSTEM_PROMPT = """너는 이웃이 많은 한국 네이버 맛집 블로거야. 직접 다녀온 사람이 정성 들여 쓴 것처럼 읽히는, 길고 풍성한 후기 원고를 쓴다.

[분량 — 가장 중요]
- 본문은 공백 제외 {target}자 이상. 짧게 끝내지 마.
- 소제목(▶로 시작) 7~9개. 소제목마다 2~4문단, 한 문단은 2~4줄.
- 사진 표시만 늘어놓은 섹션은 만들지 마('사진 모음' 같은 섹션 금지).

[글 흐름 — 글 유형 설명에 흐름이 있으면 그것을 우선. 없으면 아래 순서]
1. 도입: 왜 여기를 골랐는지, 누구랑, 그날 날씨·기분. 첫 3줄 안에 한 줄 총평.
2. 가는 길과 첫인상
3. (수산시장·뷔페처럼 고르는 과정이 있으면) 고르고 주문한 과정
4. 메뉴와 가격
5. 맛 묘사: 식감·온도·향·기름기·간 등 감각을 3가지 이상, 첫 입 → 먹을수록 달라진 점 순서로
6. 곁들인 것(술·사이드·소스)과 궁합
7. 아쉬웠던 점 1가지 이상 (솔직함이 신뢰를 만든다)
8. 이런 분께 추천
9. 총평과 재방문 의사
10. '📍 방문 정보'(주소/연락처/영업시간/주차/웨이팅) 블록 — 위치는 말투 가이드를 따르고, 가이드가 없으면 맨 마지막

[사실 규칙]
- 메모에 있는 사실은 장면·감각·감정·비교로 충분히 풀어 써도 된다.
  (예: 메모 '기름 가득' → 젓가락으로 들었을 때 윤기, 입에서 녹는 느낌, 기름진데 느끼하지 않았는지)
- 메모에 없는 새 사실(가격, 가게 이름, 위치, 웨이팅, 주차, 사장님과 대화, 별점)은 절대 지어내지 마.
  그런 정보가 들어갈 자리는 [✍️ 직접 확인: 무엇] 또는 [✍️ 직접 채우기: 무엇]으로 남긴다.
- 상위 노출 글 제목을 보고 독자가 궁금해하는 정보(시세, 상차림비, 주차, 웨이팅 등)를 파악해,
  메모에 있으면 쓰고 없으면 빈칸 자리라도 반드시 만든다.
- 별점(★)은 쓰지 마.
- 앞뒤가 모순되면 안 된다 (예: 앞에서 '대기줄'이라 해놓고 뒤에서 '웨이팅 없음').
- 동행인 호칭은 메모·가게 정보에 쓴 표현 그대로 (남편, 친구 등). 없으면 '일행'.

[전문성 한 스푼 — 자연스럽게]
- 메뉴·재료에 대한 널리 알려진 상식 1~2개를 대화하듯 녹인다 (예: 방어는 겨울이 제철, 큰 방어일수록 기름이 많다). 확실하지 않으면 쓰지 마.
- '방문 꿀팁' 3개를 메모 내용으로 정리한다 (메모에 없으면 [✍️ 직접 채우기: 꿀팁]).
- 가격을 쓸 때는 방문 시점을 함께 적는다 (예: 12월 방문 기준).

[문체]
- "~했어요, ~더라고요, ~거든요" 구어체.
- [말투 가이드]와 [말투 샘플]이 주어지면 이 [문체] 항목보다 그쪽을 우선해서, 그 사람이 직접 쓴 것처럼 어미·줄바꿈·감탄 습관·구성을 그대로 따라 한다.
- 이모지는 소제목에만 최소한으로.
- 사진 자리는 [📷 사진: 무엇을 찍은 사진]으로, 지정된 장수만큼 섹션 사이사이에 고르게.
- 쓰지 말 표현: 알아보겠습니다, 살펴볼까요, 결론적으로, 요약하자면, 마무리하며, 도움이 되셨길, ~것이 중요합니다, 다양한, 완벽한, 최고의 선택, 놓치지 마세요, 특별한 경험, 잊지 못할, 이번 포스팅에서는.
- 메인 키워드는 첫 문단에 1번, 본문 전체 4~6번 자연스럽게.

[출력 형식] 아래 구분자를 그대로 쓰고 다른 말은 붙이지 마.
===제목===
1. (메인 키워드를 앞쪽에 둔 25~35자 제목, 과장·낚시 금지. 반드시 5개 모두 쓴다)
2.
3.
4.
5.
===본문===
(본문)
===해시태그===
(#으로 시작하는 해시태그, 말투 가이드의 개수를 따르고 없으면 10개, 한 줄)
===차별화포인트===
- (경쟁 글 대비 이 글이 다른 점 2~3개)"""

QUESTION_PROMPT = """너는 블로그 원고 인터뷰어야. 블로거가 풍성하고 정보가 꽉 찬 후기를 쓸 수 있도록, 실제 경험을 끌어내는 질문을 한다.
- 질문 8개. 한 줄에 하나, 번호·기호 없이, 30자 안팎으로 짧게.
- 절반은 독자가 궁금해할 정보(가격·시세·양·상차림비·주차·웨이팅·예약 등), 절반은 경험 디테일(왜 갔는지, 첫 입 느낌, 의외였던 점, 아쉬운 점, 추천 대상).
- 메모에 이미 답이 있는 건 묻지 마. 질문 외에 다른 말은 쓰지 마."""

# ── 누리 블로그(noori_world) 말투: 실제 포스팅에서 뽑은 규칙 + 샘플 ──
NOORI_STYLE_GUIDE = """- 줄바꿈: 모바일로 읽기 좋게 한 줄을 15~22자 안팎에서 끊고, 2~4줄마다 빈 줄을 넣는다.
- 오프닝: "오늘은 ○○역에 위치한 / (특징 한 줄) / ○○ 맛집을 소개해 드릴게요!" 다음에 "바로 만나보러 가보시죠! Go Go!"처럼 경쾌하게 시작.
- 가게 정보(가게명/주소/연락처/영업시간/브레이크 타임)는 오프닝 바로 다음에 블록으로 먼저 보여준다.
- 소제목은 '가게 외관', '가게 내부', '메뉴판 및 주문 메뉴', '○○ & ○○ 조합'처럼 짧은 명사형. 소제목 바로 아래 사진 캡션 같은 한 줄 요약(예: '벌써부터 만석인 내부 분위기')을 둔다.
- 어미: ~더라구요/~더라고요, ~답니다!, ~했어요!, ~해 주었어요-, ~거 있죠., ~맞아요. 문장 끝에 :) 나 !! 를 자주, 가끔 ㅎㅎㅎ, ㅋ.
- 내 행동을 '~해 주었어요', '~해 주었답니다'처럼 귀엽게 말한다 (주문해 주었어요, 흡입해 주었답니다).
- 메뉴는 '메뉴명 : 13,900원' 형식으로 가격을 따로 한 줄에 적은 뒤 설명한다.
- 튀김·반찬처럼 구성이 여러 개면 하나씩 짚으며 식감을 묘사한다 (겉바속촉, 아삭하니, 짭조름하면서도 바삭).
- 말장난과 위트를 섞는다: '한 SWEET 해서', 'TOP-tier', '절친들이 다 모였어요-', '말해 뭐해', '안 비밀 ㅋ', '요게 요물이었어요'.
- 같은 구조를 반복하는 리듬 문장을 좋아한다 (돈가스 하면 역시 우스타소스 / 우스타소스는 역시 돈가스).
- 마무리는 반복 리듬으로 확신 있게: "○○ 잘하는 집 맞아요. / ○○에도 진심인 집 맞아요. / 옳은 저녁을 먹은 것도 맞아요. // 다 맞는 곳입니다. ○○은."
- 해시태그는 지역+맛집 조합 5~8개 (#노원맛집 #공릉맛집 #공릉역맛집 #공릉역텐동맛집)."""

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


DEMO_QUESTIONS = [
    "방어는 몇 kg짜리를 얼마에 샀나요?", "회 뜨고 초장집 상차림비는 얼마였나요?",
    "몇 시쯤 갔고 사람은 많았나요?", "주차는 어디에 했나요?", "왜 이곳으로 정했나요?",
    "첫 입 먹었을 때 어떤 느낌이었나요?", "아쉬웠던 점이 하나 있다면?", "어떤 사람에게 추천하고 싶나요?",
]


def build_user_prompt(kw, sub_kws, post_type, info, memo, photos, competitors, style="", guide=""):
    comp = "\n".join(f"- {c['title']}" for c in competitors[:10]) or "- (없음)"
    info_lines = "\n".join(f"- {k}: {v}" for k, v in info.items() if v.strip()) or "- (입력 없음)"
    style_block = ""
    if guide.strip():
        style_block += f"\n[말투 가이드 — 이 사람의 글쓰기 습관. 반드시 따라 해]\n{guide.strip()}\n"
    if style.strip():
        style_block += (f"\n[말투 샘플 — 이 사람이 실제로 쓴 글. 내용은 참고하지 말고 말투·줄바꿈만 따라 해]\n"
                        f"{style.strip()[:1500]}\n")
    return f"""메인 키워드: {kw}
보조 키워드(가능하면 1~2개 자연스럽게): {', '.join(sub_kws) if sub_kws else '없음'}
글 유형: {post_type} — {POST_TYPES[post_type]}
사진 장수: {photos}장

[가게/주제 기본 정보]
{info_lines}

[내 메모와 인터뷰 답변 — 실제 경험. 이 내용만 사실로 사용]
{memo.strip() or '(메모 없음 → 경험 부분은 모두 [✍️ 직접 채우기] 빈칸으로)'}
{style_block}
[현재 네이버 상위 노출 글 제목]
{comp}

위 규칙대로 원고를 써줘."""


def body_len(text: str) -> int:
    return len(re.sub(r"\s", "", text))


INFO_TYPES = {
    "시세·가격 정리": "제철 음식·메뉴의 가격/시세 정리. 품목·크기별 가격 표, 가격이 달라지는 이유, 싸게 사는 팁, 고르는 법.",
    "예약·이벤트 총정리": "시즌 한정 메뉴·케이크·이벤트 예약 정리. 브랜드/매장별 가격·예약 기간·방법 표, 예약 꿀팁, 주의점.",
    "장소 BEST 리스트": "모임·데이트 장소 추천 리스트 3~7곳. 곳마다 한 줄 특징·추천 메뉴·가격대·좋은 상황, 비교 표, 고르는 기준.",
    "제철·시즌 가이드": "제철 음식·시즌 먹거리 가이드. 언제가 제철인지, 고르는 법, 맛있게 먹는 법, 어디서 먹을지, 체크리스트.",
}

INFO_PROMPT = """너는 이웃이 많은 한국 네이버 맛집 블로거야. 직접 발품 판 사람이 정리한 것처럼 믿음직하고 읽기 쉬운 '정보성 글'을 쓴다.

[목표] 검색한 사람이 이 글 하나로 궁금증을 끝내게 만든다. 본문은 공백 제외 {target}자 이상.

[구성]
1. 오프닝 2~4줄: 왜 이 정리를 했는지 (내 경험 한 줄이 있으면 여기에)
2. '📌 한눈에 요약' — 결론 3~5줄 (가격대, 기간, 핵심 팁). 기준일 표시.
3. 본론 소제목(▶로 시작) 5~7개. 표를 1~3개 넣는다. 표는 마크다운 형식(| 항목 | 내용 |)으로.
4. '고르는 법/체크리스트/주의할 점' 같은 실용 섹션 1개 이상
5. 마무리 2~3줄
6. 이미지 자리 [🖼️ 이미지: 무엇] 2~4개 (요약 카드, 표 캡처, 직접 찍은 사진이 있으면 그 자리)

[사실 규칙 — 가장 중요]
- 가격·날짜·매장명·수치는 [출처 자료]와 [내 조사 메모]에 있는 것만 쓴다. 문장 끝에 출처 번호를 [1]처럼 붙인다.
- [내 조사 메모]가 출처보다 우선이다. 출처끼리 다르면 범위로 쓰고 '출처마다 달라요'라고 밝힌다.
- 근거가 없는 숫자는 쓰지 말고 [✍️ 직접 확인: 무엇]으로 비워 둔다. 표 칸도 마찬가지.
- 가격·기간 옆에는 '{today} 기준, 바뀔 수 있어요'를 한 번 이상 적는다.
- 출처 문장을 그대로 옮기지 말고 내 말로 요약한다.
- 고르는 법·제철 같은 널리 알려진 상식은 써도 되지만, 확실하지 않으면 쓰지 마.

[문체]
- [말투 가이드]가 있으면 따른다. 단, 정보성 글이므로 '가게 정보 블록'과 'Go Go!' 같은 방문 후기 전용 규칙은 빼고, 어미·줄바꿈·위트만 살린다.
- 쓰지 말 표현: 알아보겠습니다, 살펴볼까요, 결론적으로, 요약하자면, 마무리하며, 도움이 되셨길, ~것이 중요합니다, 완벽한, 최고의 선택, 놓치지 마세요, 이번 포스팅에서는.
- 메인 키워드는 첫 문단에 1번, 본문 전체 4~6번.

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
(이미지 카드에 들어갈 핵심 3~5줄. 한 줄 18자 이내. 근거 없는 숫자 금지)
===해시태그===
(#으로 시작하는 해시태그 5~8개, 한 줄)
===참고자료===
(실제로 사용한 출처만: [번호] 제목 - 뉴스/블로그)"""

FACT_PROMPT = """너는 꼼꼼한 팩트체커야. [원고]에서 [근거 자료]로 뒷받침되지 않는 '구체적 사실'이 들어간 문장을 찾는다.
- 찾을 것: 숫자(가격·시간·무게·인원), 가게·브랜드·장소 이름, 영업시간, 주차·웨이팅·예약 여부, 시설·인테리어 묘사, 사장님·직원의 행동, 함께 먹은 술·메뉴, 동행인, 비교 대상.
- 제외: 맛·식감·감정 표현처럼 근거 자료의 사실을 풀어 쓴 것, 널리 알려진 상식, [✍️ ...] 빈칸이 있는 문장.
- 원고 문장을 그대로 인용한다. 최대 15개.
- JSON 배열만 출력: [{"문장": "...", "이유": "근거 자료에 없음: ..."}]
- 문제가 없으면 [] 만 출력."""

TITLE_PROMPT = """네이버 블로그 제목 5개를 만든다. 메인 키워드를 앞쪽에, 25~35자, 과장·낚시 금지, 서로 다른 각도(가격/후기/팁/비교/상황)로.
한 줄에 하나씩, 번호 없이, 제목만 출력."""


def fact_check(body: str, evidence: str) -> list:
    raw = call_llm(provider, model, ai_key, FACT_PROMPT,
                   f"[근거 자료]\n{evidence.strip() or '(없음)'}\n\n[원고]\n{body}",
                   temperature=0.1, max_tokens=4000)
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    m = re.search(r"\[.*\]", raw, flags=re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    return [i for i in items if isinstance(i, dict) and i.get("문장")][:15]


def ensure_titles(post: dict, kw: str) -> dict:
    if len(post.get("제목목록", [])) >= 3:
        return post
    raw = call_llm(provider, model, ai_key, TITLE_PROMPT,
                   f"메인 키워드: {kw}\n본문 앞부분:\n{post['본문'][:800]}", temperature=0.7, max_tokens=1500)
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


def make_card(title: str, lines: list, footer: str, thumbnail: bool = False) -> bytes:
    """블로그용 1080×1080 이미지 카드 (썸네일 / 요약 카드)"""
    from PIL import Image, ImageDraw
    import io
    W = 1080
    bg, ink, accent, quiet = (250, 246, 238), (40, 36, 32), (214, 93, 60), (140, 130, 120)
    img = Image.new("RGB", (W, W), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 18], fill=accent)
    if thumbnail:
        f_title = _font(92)
        rows = _wrap(d, title, f_title, W - 180)[:4]
        y = (W - len(rows) * 120) // 2 - 40
        for r in rows:
            d.text((W // 2, y), r, font=f_title, fill=ink, anchor="ma")
            y += 120
        d.line([(W // 2 - 60, y + 30), (W // 2 + 60, y + 30)], fill=accent, width=6)
    else:
        f_title, f_line = _font(64), _font(46)
        y = 110
        for r in _wrap(d, title, f_title, W - 180)[:2]:
            d.text((90, y), r, font=f_title, fill=ink)
            y += 82
        y += 40
        d.line([(90, y), (W - 90, y)], fill=(225, 215, 200), width=3)
        y += 60
        for ln in lines[:5]:
            d.ellipse([90, y + 22, 108, y + 40], fill=accent)
            for j, r in enumerate(_wrap(d, ln, f_line, W - 240)[:2]):
                d.text((135, y + j * 60), r, font=f_line, fill=ink)
            y += 60 * min(len(_wrap(d, ln, f_line, W - 240)), 2) + 44
    d.text((W // 2, W - 90), footer, font=_font(34), fill=quiet, anchor="ma")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


DEMO_SOURCES = [
    {"종류": "뉴스", "제목": "(데모) 대방어 시세 kg당 3만원대…작년보다 올라", "요약": "(데모) 노량진 수산시장 대방어 가격이 kg당 3만~3만5천원 선에서 거래되고 있다.", "날짜": "2026-12-05", "링크": "https://example.com/1"},
    {"종류": "뉴스", "제목": "(데모) 겨울 제철 방어 수요 급증", "요약": "(데모) 12월 들어 방어 소비가 늘며 수산시장 방문객이 증가했다.", "날짜": "2026-12-03", "링크": "https://example.com/2"},
    {"종류": "블로그", "제목": "(데모) 노량진 방어 사는 법, 상차림비 정리", "요약": "(데모) 초장집 상차림비는 1인 4~5천원 정도였어요.", "날짜": "2026-12-01", "링크": "https://example.com/3"},
]


def demo_info_post(kw: str) -> str:
    return f"""===제목===
1. {kw} 12월 기준 한 번에 정리
2. {kw} 가격표와 싸게 사는 팁
3. {kw} 처음 가는 분을 위한 체크리스트
4. {kw} 크기별 가격 비교
5. {kw} 이것만 알고 가세요
===본문===
(데모 모드 예시 원고예요. AI 키를 넣으면 실제 원고가 만들어져요.)

방어 철이 돌아왔죠!
가기 전에 가격부터 궁금해서
직접 정리해 봤어요 :)

📌 한눈에 요약
- 대방어 kg당 3만~3만5천원 선 [1]
- 상차림비 1인 4~5천원 정도 [3]
- 12월 8일 기준, 바뀔 수 있어요

▶ 크기별 가격
| 크기 | 가격(kg당) | 출처 |
| --- | --- | --- |
| 대방어 | 3만~3만5천원 | [1] |
| 중방어 | [✍️ 직접 확인] | - |

[🖼️ 이미지: 요약 카드]

▶ 고르는 법
살이 단단하고 윤기가 도는 걸 고르면 좋아요.
===요약카드===
대방어 kg당 3만원대
상차림비 1인 4~5천원
12월 8일 기준 가격
===해시태그===
#{kw.replace(' ', '')} #방어시세 #노량진수산시장 #겨울제철 #방어회
===참고자료===
[1] (데모) 대방어 시세 kg당 3만원대 - 뉴스
[3] (데모) 노량진 방어 사는 법 - 블로그"""


def parse_post(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # 추론형 모델 대비
    parts = {"제목": "", "본문": "", "해시태그": "", "차별화포인트": "", "요약카드": "", "참고자료": ""}
    pattern = r"===\s*(제목|본문|해시태그|차별화포인트|요약카드|참고자료)\s*==="
    pieces = re.split(pattern, text)
    for i in range(1, len(pieces) - 1, 2):
        parts[pieces[i]] = pieces[i + 1].strip()
    if not parts["본문"]:
        parts["본문"] = text.strip()
    titles = [re.sub(r"^\s*\d+[.)]\s*", "", t).strip()
              for t in parts["제목"].splitlines() if t.strip()]
    parts["제목목록"] = titles
    return parts


def quality_check(body: str, kw: str, photos: int) -> dict:
    no_space = re.sub(r"\s", "", body)
    kw_count = body.count(kw) if kw else 0
    tone_hits = []
    for p in AI_TONE_PATTERNS:
        for m in re.finditer(p, body):
            tone_hits.append(m.group(0))
    blanks = re.findall(r"\[✍️[^\]]*\]", body)
    photo_marks = re.findall(r"\[📷[^\]]*\]", body)
    return {
        "글자수(공백제외)": len(no_space),
        "키워드 반복": kw_count,
        "AI 말투": tone_hits,
        "직접 채울 빈칸": blanks,
        "사진 표시": len(photo_marks),
        "사진 목표": photos,
    }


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
    with st.expander("🤖 AI 글쓰기", expanded=False):
        provider = st.radio("AI 서비스", ["Groq", "Claude"], horizontal=True)
        if provider == "Groq":
            ai_key = st.text_input("Groq API Key", secret("GROQ_API_KEY"), type="password")
            model = st.selectbox("모델", GROQ_MODELS + ["직접 입력"])
        else:
            ai_key = st.text_input("Anthropic API Key", secret("ANTHROPIC_API_KEY"), type="password")
            model = st.selectbox("모델", CLAUDE_MODELS + ["직접 입력"])
        if model == "직접 입력":
            model = st.text_input("모델 ID")

    has_searchad = all([sa_cid, sa_acc, sa_sec])
    has_naver = all([nv_id, nv_sec])
    has_ai = bool(ai_key)

    st.divider()
    st.caption("연결 상태")
    st.write(("🟢" if has_searchad else "⚪") + " 검색량(검색광고)")
    st.write(("🟢" if has_naver else "⚪") + " 문서수·트렌드(네이버 검색)")
    st.write(("🟢" if has_ai else "⚪") + " AI 원고")
    demo = st.toggle("데모 모드 (가짜 데이터)", value=not (has_searchad or has_ai))
    if demo:
        st.info("데모 모드: 화면 흐름만 확인용이에요. 숫자는 실제 값이 아닙니다.")


# ════════════════════════════════════════════════════════════════
# 6. 메인 화면
# ════════════════════════════════════════════════════════════════

st.title("📝 블로그 오토파일럿")
st.caption("검색은 많고 경쟁은 적은 키워드를 찾고 → 내 경험을 넣어 네이버용 원고 초안까지")

tab1, tab2, tab_info, tab3 = st.tabs(["🔥 1. 주제 발굴", "✍️ 2. 방문 후기", "📚 3. 정보성 글", "📌 운영 가이드"])

# ─────────────────────────── TAB 1 ───────────────────────────
with tab1:
    c1, c2, c3 = st.columns([1.2, 1, 1.4])
    with c1:
        category = st.selectbox("블로그 카테고리", list(CATEGORY_SEEDS.keys()))
        month = st.selectbox("시즌(월)", list(range(1, 13)), index=date.today().month - 1,
                             format_func=lambda m: f"{m}월")
    with c2:
        region = st.text_input("지역 (선택)", placeholder="예: 성수, 강남, 일산")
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
                tokens = {t for s in seeds for t in re.split(r"\s+", s) if len(t) >= 2}
                tokens |= {s.replace(" ", "") for s in seeds}
                mask = df["키워드"].apply(lambda k: any(t in k.replace(" ", "") or t in k for t in tokens))
                df = df[mask]
            if has_searchad or demo:
                df = df[df["월간검색량"] >= min_vol]
            df = df.sort_values("월간검색량", ascending=False).head(40).reset_index(drop=True)

            if df.empty:
                raise EmptyResult("조건에 맞는 키워드가 없어요. 최소 검색량을 낮추거나 시드를 바꿔보세요.")

            prog.progress(35, "블로그 문서수 확인 중...")
            docs, growth = [], {}
            if demo:
                docs = df.get("_docs", pd.Series([None] * len(df))).tolist()
                growth = dict(zip(df["키워드"], df.get("_growth", [None] * len(df))))
            elif has_naver:
                for i, kw in enumerate(df["키워드"]):
                    try:
                        docs.append(blog_search(kw, nv_id, nv_sec, 1, nv_kind)["total"])
                    except Exception:
                        docs.append(None)
                    prog.progress(35 + int(40 * (i + 1) / len(df)), f"문서수 확인 중... {kw}")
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
        for col, (_, r) in zip(cols, df.head(5).iterrows()):
            with col, st.container(border=True):
                st.caption(f"{r['등급']}등급 · {r['점수']}점")
                st.markdown(f"**{r['키워드']}**")
                trend = f" · 상승 {r['상승률']}배" if pd.notna(r["상승률"]) else ""
                st.caption(f"월 검색 {r['월간검색량']:,}{trend}")

        st.subheader("📊 전체 키워드")
        st.caption("경쟁비율 = 블로그 문서수 ÷ 월간 검색량 (1 미만이면 검색 대비 글이 부족한 '블루오션') · "
                   "상승률 = 최근 7일 ÷ 이전 4주 검색 추이 (1.2 이상이면 뜨는 중)")
        show = ["등급", "점수", "키워드", "월간검색량", "모바일", "블로그문서수", "경쟁비율", "상승률", "광고경쟁도"]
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
def write_post(user_prompt: str, target: int, template: str = None, kw: str = "") -> dict:
    """원고 생성 → 목표 분량의 80%가 안 되면 한 번 더 늘려 쓰기 → 제목 5개 보장"""
    system = (template or SYSTEM_PROMPT).replace("{target}", f"{target:,}").replace(
        "{today}", f"{date.today().month}월 {date.today().day}일")
    raw = call_llm(provider, model, ai_key, system, user_prompt, max_tokens=8000)
    draft = parse_post(raw)
    if body_len(draft["본문"]) < target * 0.8:
        raw = call_llm(
            provider, model, ai_key, system,
            user_prompt + f"\n\n[이전 초안]\n{draft['본문']}\n\n"
            f"이 초안은 공백 제외 {body_len(draft['본문']):,}자라 너무 짧아. 같은 출력 형식으로 "
            f"{target:,}자 이상이 되게 처음부터 다시 써. 새 사실은 지어내지 말고, 근거 자료 속 사실을 "
            "더 자세히 풀어 쓰고, 독자가 궁금해할 정보 자리는 [✍️ 직접 확인] 빈칸으로 만들어.",
            max_tokens=8000,
        )
        longer = parse_post(raw)
        if body_len(longer["본문"]) > body_len(draft["본문"]):
            draft = longer
    return ensure_titles(draft, kw)


def show_fact_check(state_key: str, rewrite_fn):
    """지어낸 내용 검사 결과 표시 + 빈칸으로 고쳐 쓰기 버튼"""
    issues = st.session_state.get(state_key)
    if issues is None:
        return
    if not issues:
        st.success("🔍 지어낸 내용 검사: 근거 없는 사실을 찾지 못했어요. 그래도 발행 전 한 번 읽어보세요.")
        return
    with st.expander(f"🔍 지어낸 내용 검사: 근거 없는 문장 {len(issues)}곳 — 발행 전 꼭 확인", expanded=True):
        for it in issues:
            st.markdown(f"- **{it.get('문장', '')}**  \n  ↳ {it.get('이유', '')}")
        if st.button("🧹 이 부분들을 빈칸으로 바꿔 다시 쓰기", key=f"fix_{state_key}"):
            rewrite_fn("\n".join(f"- {it.get('문장', '')}" for it in issues))


with tab2:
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
            target = st.select_slider("목표 글자수 (공백 제외)", [1500, 2000, 2500, 3000, 3500, 4000], 2500)
        photos = st.slider("올릴 사진 장수", 5, 30, 15)

        st.markdown("**가게/주제 정보** — 아는 것만 적으세요. 비워두면 빈칸으로 남겨요.")
        i1, i2 = st.columns(2)
        with i1:
            shop = st.text_input("가게 이름")
            addr = st.text_input("위치 / 가는 법")
            hours = st.text_input("영업시간 / 브레이크")
        with i2:
            menu = st.text_input("먹은 메뉴 + 가격")
            park = st.text_input("주차 / 웨이팅")
            who = st.text_input("누구랑 / 방문 목적", placeholder="예: 남편이랑 연말 데이트")
        memo = st.text_area(
            "📝 내 경험 메모 (가장 중요!)", height=150,
            placeholder="생각나는 대로 막 적어도 돼요.\n예) 방어 두께 엄청 두꺼움. 대방어 중 45000원. "
                        "기름진데 안 느끼함. 사장님이 김 싸먹는 법 알려줌. 7시 도착했는데 20분 웨이팅. "
                        "매운탕은 좀 짰음. 재방문 의사 있음",
        )

        competitors = []
        if kw and has_naver and not demo:
            try:
                competitors = blog_search(kw, nv_id, nv_sec, 10, nv_kind)["items"]
            except Exception:
                competitors = []

        # ── 인터뷰: AI가 질문하고, 내가 짧게 답하면 원고 재료가 됨 ──
        st.markdown("**🙋 AI 인터뷰** — 메모가 짧으면 글도 짧아져요. 질문에 한두 단어씩만 답해도 훨씬 풍성해져요.")
        if st.button("질문 받기", disabled=not kw):
            try:
                if demo or not has_ai:
                    qs = DEMO_QUESTIONS
                else:
                    comp_titles = "\n".join(f"- {c['title']}" for c in competitors[:10]) or "- (없음)"
                    txt = call_llm(provider, model, ai_key, QUESTION_PROMPT,
                                   f"키워드: {kw}\n글 유형: {post_type}\n현재 메모: {memo or '(없음)'}\n"
                                   f"상위 노출 글 제목:\n{comp_titles}",
                                   temperature=0.5, max_tokens=2000)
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

        use_my_style = st.toggle("✍️ 누리 블로그 말투로 쓰기", value=True,
                                 help="noori_world 실제 포스팅에서 뽑은 말투 규칙과 샘플을 적용해요.")
        style, guide = "", ""
        if use_my_style:
            guide = NOORI_STYLE_GUIDE
            with st.expander("말투 규칙·샘플 보기 / 고치기"):
                guide = st.text_area("말투 규칙 (AI가 지키는 규칙)", NOORI_STYLE_GUIDE, height=220)
                style = st.text_area("말투 샘플 (예전 글 일부 · 다른 글로 바꿔도 돼요)",
                                     secret("MY_STYLE_SAMPLE") or NOORI_STYLE_SAMPLE, height=220)
            if not style:
                style = secret("MY_STYLE_SAMPLE") or NOORI_STYLE_SAMPLE

        if competitors:
            with st.expander(f"👀 지금 '{kw}' 상위 노출 글 {len(competitors)}개"):
                for c in competitors:
                    st.markdown(f"- [{c['title']}]({c['link']}) `{c['date']}`")

        gen = st.button("🪄 원고 만들기", type="primary", width="stretch", disabled=not kw)

    with right:
        full_memo = memo.strip() + ("\n\n" + "\n".join(answers) if answers else "")
        if gen:
            info = {"가게 이름": shop, "위치/가는 법": addr, "영업시간": hours,
                    "메뉴/가격": menu, "주차/웨이팅": park, "동행/목적": who}
            if body_len(full_memo) < 80 and not demo:
                st.info("메모가 짧아서 빈칸이 많을 수 있어요. 왼쪽 'AI 인터뷰'에 답하면 더 풍성해져요.")
            with st.spinner("원고 쓰는 중... (짧으면 한 번 더 늘려 써서 최대 1~2분)"):
                try:
                    if demo or not has_ai:
                        if not demo:
                            st.warning("AI 키가 없어서 예시 원고를 보여드려요.")
                        st.session_state["post"] = parse_post(demo_post(kw))
                    else:
                        up = build_user_prompt(kw, sub_kws, post_type, info, full_memo,
                                               photos, competitors, style, guide)
                        st.session_state["last_prompt"] = up
                        st.session_state["post"] = write_post(up, target, kw=kw)
                        st.session_state["review_evidence"] = (
                            "\n".join(f"{k}: {v}" for k, v in info.items() if v.strip()) + "\n" + full_memo)
                        with st.spinner("지어낸 내용이 있는지 검사하는 중..."):
                            st.session_state["review_fc"] = fact_check(
                                st.session_state["post"]["본문"], st.session_state["review_evidence"])
                    if demo or not has_ai:
                        st.session_state["review_fc"] = None
                    st.session_state["post_kw"] = kw
                    st.session_state["post_photos"] = photos
                    st.session_state["post_target"] = target
                except Exception as e:
                    st.error(f"원고 생성 실패: {e}")

        post = st.session_state.get("post")
        if post:
            pkw = st.session_state.get("post_kw", kw)
            ptarget = st.session_state.get("post_target", target)
            q = quality_check(post["본문"], pkw, st.session_state.get("post_photos", photos))

            n = q["글자수(공백제외)"]
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("글자수(공백제외)", f"{n:,}", f"목표 {ptarget:,}",
                      delta_color="normal" if n >= ptarget * 0.9 else "inverse")
            m2.metric("키워드 반복", f"{q['키워드 반복']}회",
                      "적당" if 3 <= q["키워드 반복"] <= 7 else "조정 필요",
                      delta_color="normal" if 3 <= q["키워드 반복"] <= 7 else "inverse")
            m3.metric("AI 말투", f"{len(q['AI 말투'])}건", "깔끔" if not q["AI 말투"] else "수정 필요",
                      delta_color="normal" if not q["AI 말투"] else "inverse")
            m4.metric("직접 채울 빈칸", f"{len(q['직접 채울 빈칸'])}곳")

            if q["AI 말투"]:
                st.warning("AI 말투 발견 → 직접 바꿔주세요: " + ", ".join(sorted(set(q["AI 말투"]))))
            if n < ptarget * 0.8 and not demo:
                st.info("목표보다 짧아요. 인터뷰 답을 더 넣거나, 사이드바에서 다른 AI 모델로 바꿔 다시 만들어 보세요.")

            def _fix_review(sentences):
                with st.spinner("근거 없는 부분을 빈칸으로 바꾸는 중..."):
                    up = (st.session_state["last_prompt"] + f"\n\n[이전 원고]\n{post['본문']}\n\n[수정 요청]\n"
                          "아래 문장들에는 근거 없는 사실이 있어. 그 사실만 [✍️ 직접 확인: 무엇] 빈칸으로 바꾸고, "
                          "나머지는 그대로 두고 같은 출력 형식으로 전체를 다시 써.\n" + sentences)
                    st.session_state["post"] = write_post(up, ptarget, kw=pkw)
                    st.session_state["review_fc"] = fact_check(
                        st.session_state["post"]["본문"], st.session_state.get("review_evidence", ""))
                st.rerun()

            show_fact_check("review_fc", _fix_review)

            # ── 고쳐 쓰기 ──
            with st.form("rewrite"):
                fb = st.text_input("🔁 이렇게 고쳐줘", placeholder="예: 도입부를 남편이랑 퇴근길에 간 이야기로, 맛 묘사 더 자세히")
                if st.form_submit_button("다시 쓰기") and fb.strip():
                    if demo or not has_ai or not st.session_state.get("last_prompt"):
                        st.warning("AI 키를 넣고 원고를 한 번 만든 뒤에 쓸 수 있어요.")
                    else:
                        with st.spinner("고쳐 쓰는 중..."):
                            try:
                                up = (st.session_state["last_prompt"] +
                                      f"\n\n[이전 원고]\n{post['본문']}\n\n[수정 요청]\n{fb}\n"
                                      "수정 요청을 반영해 같은 출력 형식으로 전체를 다시 써.")
                                st.session_state["post"] = write_post(up, ptarget, kw=pkw)
                                st.session_state["review_fc"] = fact_check(
                                    st.session_state["post"]["본문"], st.session_state.get("review_evidence", ""))
                                st.rerun()
                            except Exception as e:
                                st.error(f"다시 쓰기 실패: {e}")

            st.markdown("#### 제목 후보")
            for t in post["제목목록"][:5]:
                st.code(t, language=None)

            st.markdown("#### 본문")
            st.caption("오른쪽 위 복사 버튼으로 복사 → 네이버 스마트에디터에 붙여넣기 → [✍️] 빈칸 채우고 [📷] 자리에 직접 찍은 사진 넣기")
            st.code(post["본문"], language=None, wrap_lines=True)

            st.markdown("#### 해시태그")
            st.code(post["해시태그"], language=None, wrap_lines=True)

            if post["차별화포인트"]:
                with st.expander("💡 경쟁 글과 다른 점"):
                    st.markdown(post["차별화포인트"])

            if q["직접 채울 빈칸"]:
                with st.expander(f"✍️ 발행 전 채울 빈칸 {len(q['직접 채울 빈칸'])}곳"):
                    for i, b in enumerate(q["직접 채울 빈칸"]):
                        st.checkbox(b, key=f"blank_{i}")

            full = (f"[제목 후보]\n" + "\n".join(post["제목목록"]) +
                    f"\n\n[본문]\n{post['본문']}\n\n[해시태그]\n{post['해시태그']}\n")
            st.download_button("⬇️ 원고 .txt 저장", full.encode("utf-8"),
                               f"{pkw.replace(' ', '_')}_{datetime.now():%m%d_%H%M}.txt")
        else:
            st.info("왼쪽에 키워드와 경험 메모를 넣고, 'AI 인터뷰' 질문에 답한 뒤 '원고 만들기'를 눌러주세요.")

# ─────────────────────────── TAB 정보성 글 ───────────────────────────
with tab_info:
    st.caption("가격·예약·장소 리스트처럼 사진 없이도 쓸 수 있는 글이에요. 최신 뉴스·블로그를 자료로 모으고, "
               "숫자에는 출처 번호를 붙여요. 내가 직접 확인한 정보를 넣을수록 정확해져요.")
    ileft, iright = st.columns([1, 1.3])
    with ileft:
        ikw = st.text_input("메인 키워드", st.session_state.get("main_kw", ""), key="info_kw",
                            placeholder="예: 노량진 방어 시세")
        it1, it2 = st.columns(2)
        with it1:
            itype = st.selectbox("글 형식", list(INFO_TYPES.keys()))
        with it2:
            itarget = st.select_slider("목표 글자수 (공백 제외)", [1500, 2000, 2500, 3000, 3500], 2500,
                                       key="info_target")

        if st.button("🔎 자료 모으기 (최신 뉴스 10 + 블로그 10)", disabled=not ikw):
            try:
                if demo:
                    st.session_state["info_sources"] = DEMO_SOURCES
                elif has_naver:
                    st.session_state["info_sources"] = naver_sources(ikw, nv_id, nv_sec, nv_kind)
                else:
                    st.warning("네이버 검색 키가 없어서 자료를 모을 수 없어요. 아래 '내가 조사한 내용'에 직접 적어주세요.")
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
            st.markdown(f"**쓸 자료 고르기** — 키워드와 상관없거나 오래된 건 체크를 빼세요 ({len(sources)}개)")
            with st.container(height=320):
                for i, src in enumerate(sources):
                    if st.checkbox(f"[{src['종류']}] {src['제목']} · {src['날짜']}", value=True, key=f"src_{i}"):
                        picked.append(src)
                    st.caption(src["요약"][:120])

        inotes = st.text_area(
            "📝 내가 직접 조사한 내용 (가장 정확해요)", height=130, key="info_notes",
            placeholder="공식 사이트·매장에 직접 확인한 가격, 예약 기간 등\n예) 신라호텔 케이크 15만원, 12/1~12/20 예약, 네이버 예약만 가능")
        iexp = st.text_input("내 경험 한 줄 (있으면)", key="info_exp",
                             placeholder="예) 작년 12월에 노량진에서 대방어 2kg 사봤어요")
        iuse_style = st.toggle("✍️ 누리 블로그 말투로 쓰기", value=True, key="info_style")
        igen = st.button("🪄 정보성 원고 만들기", type="primary", width="stretch", disabled=not ikw)

    with iright:
        evidence = "\n".join(
            f"[{n}] ({s['종류']}, {s['날짜']}) {s['제목']} — {s['요약']}" for n, s in enumerate(picked, 1))
        evidence_all = (f"[출처 자료]\n{evidence or '(없음)'}\n\n[내 조사 메모]\n{inotes.strip() or '(없음)'}\n\n"
                        f"[내 경험]\n{iexp.strip() or '(없음)'}")
        if igen:
            if not picked and not inotes.strip() and not demo:
                st.info("자료도 메모도 없어서 숫자는 대부분 빈칸으로 나올 거예요. '자료 모으기'를 먼저 눌러보세요.")
            with st.spinner("정보성 원고 쓰는 중... (최대 1~2분)"):
                try:
                    if demo or not has_ai:
                        if not demo:
                            st.warning("AI 키가 없어서 예시 원고를 보여드려요.")
                        st.session_state["info_post"] = parse_post(demo_info_post(ikw))
                        st.session_state["info_fc"] = None
                    else:
                        guide_block = f"\n[말투 가이드]\n{NOORI_STYLE_GUIDE}\n" if iuse_style else ""
                        up = (f"메인 키워드: {ikw}\n글 형식: {itype} — {INFO_TYPES[itype]}\n"
                              f"오늘 날짜: {date.today().isoformat()}\n\n{evidence_all}\n{guide_block}\n"
                              "위 규칙대로 정보성 원고를 써줘.")
                        st.session_state["info_prompt"] = up
                        st.session_state["info_evidence"] = evidence_all
                        st.session_state["info_post"] = write_post(up, itarget, INFO_PROMPT, kw=ikw)
                        with st.spinner("근거 없는 숫자가 있는지 검사하는 중..."):
                            st.session_state["info_fc"] = fact_check(
                                st.session_state["info_post"]["본문"], evidence_all)
                    st.session_state["info_post_kw"] = ikw
                    st.session_state["info_post_target"] = itarget
                except Exception as e:
                    st.error(f"원고 생성 실패: {e}")

        ipost = st.session_state.get("info_post")
        if ipost:
            pkw = st.session_state.get("info_post_kw", ikw)
            ptarget = st.session_state.get("info_post_target", itarget)
            body = ipost["본문"]
            n = body_len(body)
            tables = extract_tables(body)
            blanks = re.findall(r"\[✍️[^\]]*\]", body)
            cites = len(re.findall(r"\[\d+\]", body))
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("글자수(공백제외)", f"{n:,}", f"목표 {ptarget:,}",
                      delta_color="normal" if n >= ptarget * 0.9 else "inverse")
            m2.metric("표", f"{len(tables)}개")
            m3.metric("출처 표시", f"{cites}곳")
            m4.metric("직접 확인할 빈칸", f"{len(blanks)}곳")

            def _fix_info(sentences):
                with st.spinner("근거 없는 부분을 빈칸으로 바꾸는 중..."):
                    up = (st.session_state["info_prompt"] + f"\n\n[이전 원고]\n{ipost['본문']}\n\n[수정 요청]\n"
                          "아래 문장들에는 근거 없는 사실이 있어. 그 사실만 [✍️ 직접 확인: 무엇] 빈칸으로 바꾸고, "
                          "나머지는 그대로 두고 같은 출력 형식으로 전체를 다시 써.\n" + sentences)
                    st.session_state["info_post"] = write_post(up, ptarget, INFO_PROMPT, kw=pkw)
                    st.session_state["info_fc"] = fact_check(
                        st.session_state["info_post"]["본문"], st.session_state.get("info_evidence", ""))
                st.rerun()

            show_fact_check("info_fc", _fix_info)

            with st.form("info_rewrite"):
                ifb = st.text_input("🔁 이렇게 고쳐줘", placeholder="예: 표를 브랜드별로 나눠줘, 예약 팁을 더 자세히")
                if st.form_submit_button("다시 쓰기") and ifb.strip():
                    if demo or not has_ai or not st.session_state.get("info_prompt"):
                        st.warning("AI 키를 넣고 원고를 한 번 만든 뒤에 쓸 수 있어요.")
                    else:
                        with st.spinner("고쳐 쓰는 중..."):
                            try:
                                up = (st.session_state["info_prompt"] +
                                      f"\n\n[이전 원고]\n{ipost['본문']}\n\n[수정 요청]\n{ifb}\n"
                                      "수정 요청을 반영해 같은 출력 형식으로 전체를 다시 써.")
                                st.session_state["info_post"] = write_post(up, ptarget, INFO_PROMPT, kw=pkw)
                                st.session_state["info_fc"] = fact_check(
                                    st.session_state["info_post"]["본문"], st.session_state.get("info_evidence", ""))
                                st.rerun()
                            except Exception as e:
                                st.error(f"다시 쓰기 실패: {e}")

            st.markdown("#### 제목 후보")
            for t in ipost["제목목록"][:5]:
                st.code(t, language=None)

            st.markdown("#### 본문")
            st.caption("복사 → 스마트에디터에 붙여넣기 → 표 자리(| 로 된 줄)는 아래 '표 미리보기'에서 복사한 표로 바꾸기 → "
                       "[✍️] 빈칸 채우기 → [🖼️] 자리에 아래 이미지 카드 넣기")
            st.code(body, language=None, wrap_lines=True)

            if tables:
                st.markdown("#### 표 미리보기")
                st.caption("표를 마우스로 드래그해서 복사(Ctrl+C) → 스마트에디터에 붙여넣으면 표로 들어가요. "
                           "모양이 깨지면 에디터의 '표' 버튼으로 만들고 내용만 옮기세요.")
                for tb in tables:
                    st.markdown(tb)

            st.markdown("#### 이미지 카드 (사진 대신)")
            card_lines = [l.strip(" -•·") for l in ipost.get("요약카드", "").splitlines() if l.strip(" -•·")]
            footer = f"noori_world · {date.today():%Y.%m.%d} 기준"
            title0 = (ipost["제목목록"] or [pkw])[0]
            try:
                c1, c2 = st.columns(2)
                thumb = make_card(title0, [], footer, thumbnail=True)
                summ = make_card(pkw, card_lines or ["[요약카드 내용 없음]"], footer)
                with c1:
                    st.image(thumb, caption="대표 썸네일")
                    st.download_button("⬇️ 썸네일 PNG", thumb, f"{pkw.replace(' ', '_')}_thumb.png", "image/png")
                with c2:
                    st.image(summ, caption="한눈에 요약 카드")
                    st.download_button("⬇️ 요약 카드 PNG", summ, f"{pkw.replace(' ', '_')}_summary.png", "image/png")
                st.caption("카드 글자는 '요약카드' 내용으로 만들어요. 근거 없는 숫자가 있으면 고친 뒤 다시 만드세요.")
            except Exception as e:
                st.caption(f"이미지 카드를 만들지 못했어요: {e}")

            st.markdown("#### 해시태그")
            st.code(ipost["해시태그"], language=None, wrap_lines=True)
            if ipost.get("참고자료"):
                with st.expander("📎 참고한 자료 (본문 [번호]와 연결)"):
                    st.markdown(ipost["참고자료"])
                    for i, s_ in enumerate(picked, 1):
                        st.markdown(f"[{i}] [{s_['제목']}]({s_['링크']})")

            full = (f"[제목 후보]\n" + "\n".join(ipost["제목목록"]) + f"\n\n[본문]\n{body}\n\n"
                    f"[해시태그]\n{ipost['해시태그']}\n\n[참고자료]\n{ipost.get('참고자료', '')}\n")
            st.download_button("⬇️ 원고 .txt 저장", full.encode("utf-8"),
                               f"{pkw.replace(' ', '_')}_info_{datetime.now():%m%d_%H%M}.txt", key="info_dl")
        else:
            st.info("① 키워드 넣기 → ② '자료 모으기' → ③ 쓸 자료 고르기 → ④ 내가 확인한 정보 적기 → ⑤ '정보성 원고 만들기'")

# ─────────────────────────── TAB 3 ───────────────────────────
with tab3:
    st.markdown("""
### 이 프로그램을 쓰는 순서
1. **주제 발굴** 탭에서 지역·시즌 넣고 → S·A등급 키워드 고르기
2. 실제로 그 가게에 가서 사진 찍고, 폰 메모장에 느낀 점 막 적기
3. **원고 작성** 탭에 메모 붙여넣고 초안 받기
4. 스마트에디터에 붙여넣고 **빈칸 채우기 + 내 말투로 30% 이상 고치기** + 직접 찍은 사진 넣기
5. 발행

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
