"""
domain/analyzer.py — 점수·검사 로직 (AI 호출 없음)
- 키워드 점수화(score_row), 이미 쓴 키워드 확인
- 원고 품질검사, 예전 글 유사 문장 검사, 체험단 조건 검사, 발행 준비도
- 팩트체크 보조(출처 없는 숫자 줄 찾기, 매장별 묶기, 숫자 표기 정규화)
- 보관함 순위 라벨, 시즌 캘린더 일정
"""
import functools
import math
import re
from datetime import date, datetime, timedelta

from config import AI_TONE_PATTERNS, LUNAR_SEASON_EVENTS, LUNAR_YEARS, SEASON_EVENTS, get_cfg, secret
from domain.parser import CITE_RE
from domain.prompts import NOORI_PAST_TEXT, NOORI_SAMPLE_OWNER, NOORI_STYLE_SAMPLE
from services.naver_api import my_recent_posts
from services.storage import load_data


def used_keywords(blog_id: str) -> dict:
    """이미 쓴 키워드 → 글 제목 (보관함 + 내 블로그 최근 글 제목)"""
    used = {}
    for p in load_data()["posts"]:
        if p.get("keyword"):
            used[p["keyword"].replace(" ", "")] = p.get("title", "")
    for r in my_recent_posts(blog_id):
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


def body_len(text: str) -> int:
    return len(re.sub(r"\s", "", text))


def reference_docs(blog_id: str = None) -> tuple:
    """유사 문장 검사용 '내 예전 글' 모음 → ((제목, 본문), …)
    보관함의 발행 완료 글 전체 + 내 블로그 RSS 최근 글(제목·요약) + Secrets의 MY_STYLE_SAMPLE"""
    blog_id = get_cfg().blog_id if blog_id is None else blog_id
    docs = []
    if secret("MY_STYLE_SAMPLE"):
        docs.append(("내 말투 샘플", secret("MY_STYLE_SAMPLE")))
    if blog_id == NOORI_SAMPLE_OWNER:                   # 이 블로그의 예전 글 원문 (AI에게는 보내지 않음)
        docs += [("예전 글 · 유키가츠&텐동", NOORI_STYLE_SAMPLE), ("예전 글 · 가정식", NOORI_PAST_TEXT)]
    try:
        for p in load_data().get("posts", []):
            if p.get("status") == "발행 완료" and p.get("body"):
                docs.append((f"보관함 · {p.get('title', '')[:30]}", p["body"]))
    except Exception:
        pass
    for r in my_recent_posts(blog_id):
        docs.append((f"내 블로그 · {r['title'][:30]}", f"{r['title']} {r.get('desc', '')}"))
    return tuple(docs)


@functools.lru_cache(maxsize=8)
def _ngram_index(docs: tuple, n: int) -> dict:
    """12글자 조각 → 처음 나온 글 제목 (같은 글 모음이면 다시 만들지 않아요)"""
    idx = {}
    for title, text in docs:
        ref = re.sub(r"\s", "", text or "")
        for i in range(max(len(ref) - n + 1, 0)):
            idx.setdefault(ref[i:i + n], title)
    return idx


def copy_matches(body: str, docs: tuple = None, n: int = 12) -> list:
    """예전 글과 공백 빼고 12글자 이상 똑같이 겹치는 문장 → [(문장, 겹친 글 제목)]"""
    docs = reference_docs() if docs is None else docs
    idx = _ngram_index(docs, n)
    if not idx:
        return []
    hits = []
    for sent in re.split(r"(?<=[.!?~:)])\s+|\n+", body):
        t = re.sub(r"\s", "", sent)
        if len(t) < n:
            continue
        src = next((idx[t[i:i + n]] for i in range(len(t) - n + 1) if t[i:i + n] in idx), None)
        if src:
            hits.append((sent.strip(), src))
    return hits


def copied_from_sample(body: str, docs: tuple = None, n: int = 12) -> list:
    """겹치는 문장만 (예전 함수 이름 그대로 유지)"""
    return [s_ for s_, _ in copy_matches(body, docs, n)]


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
    matches = copy_matches(body)
    copied = [s_ for s_, _ in matches]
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
        "겹친 글": sorted({src for _, src in matches}),
        "사진 최대 연속": max_run,
        "반말 문장": banmal,
        "글자수(공백제외)": len(no_space),
        "키워드 반복": kw_count,
        "AI 말투": tone_hits,
        "직접 채울 빈칸": blanks,
        "사진 표시": len(photo_marks),
        "사진 목표": photos,
    }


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


def upcoming_events(today: date, weeks: int = 10) -> list:
    """앞으로 n주 안의 시즌 행사 — 매년 같은 날(SEASON_EVENTS) + 음력·절기(LUNAR_SEASON_EVENTS: 설날·추석·삼복)
    권장 작성 시기 = 행사 3주 전 ~ 1주 전"""
    raw = []
    for y in (today.year, today.year + 1):
        for m, d, name, kws in SEASON_EVENTS:
            if name.startswith("복날") and y in LUNAR_YEARS:      # 실제 복날 날짜가 표에 있으면 대략 날짜는 빼요
                continue
            raw.append((date(y, m, d), name, kws))
    raw += [(d, name, kws) for d, name, kws in LUNAR_SEASON_EVENTS]
    out = []
    for ev, name, kws in raw:
        if today - timedelta(days=7) <= ev <= today + timedelta(weeks=weeks):
            out.append({"date": ev, "start": ev - timedelta(days=21), "end": ev - timedelta(days=7),
                        "name": name, "kws": kws})
    return sorted(out, key=lambda e: e["date"])


# ════════════════════════════════════════════════════════════════
# Phase 2 — 빈집 분석 · 내부 링크 · 체험단 CRM
# ════════════════════════════════════════════════════════════════
def _title_match(title: str, kw: str) -> float:
    """제목이 키워드를 그대로 담으면 1, 단어만 다 들어 있으면 0.5, 아니면 0"""
    t = (title or "").replace(" ", "")
    k = (kw or "").replace(" ", "")
    if k and k in t:
        return 1.0
    toks = [x for x in (kw or "").split() if len(x) >= 2]
    return 0.5 if toks and all(x in t for x in toks) else 0.0


def vacancy_stats(dates: list, titles: list = None, kw: str = "", today: date = None) -> dict:
    """상위 10개 글 → 평균 경과일 / 6개월 넘은 글 비율 / 제목 일치 / 빈집 점수(0~100)
    네이버 블로그 검색은 최신 글을 많이 올려 줘서 '오래된 글'만으로는 거의 다 꽉 참으로 나와요.
    그래서 '상위 글이 이 키워드를 제목에 정확히 노리고 썼는지'를 가장 크게 봐요.
      빈집 점수 = 제목에 키워드가 없는 비율(40) + 평균 경과일(120일 = 35) + 3개월 넘은 글 비율(25)
    제목 정보가 없으면(예전 결과) 날짜만으로: 평균 경과일(50) + 3개월(30) + 6개월(20)"""
    today = today or date.today()
    ages, matches = [], []
    for i, d in enumerate(dates or []):
        try:
            ages.append(max((today - datetime.strptime(str(d)[:8], "%Y%m%d").date()).days, 0))
        except ValueError:
            pass
        if titles and i < len(titles):
            matches.append(_title_match(titles[i], kw))
    if not ages and not matches:
        return {"평균경과일": None, "노후비율": None, "제목일치": None, "빈집점수": None}
    avg = sum(ages) / len(ages) if ages else 0
    old90 = sum(1 for a in ages if a >= 90) / len(ages) if ages else 0
    old180 = sum(1 for a in ages if a >= 180) / len(ages) if ages else 0
    if matches:
        match = sum(matches) / len(matches)
        score = round(40 * (1 - match) + 35 * min(avg / 120, 1) + 25 * old90)
        exact = f"{sum(1 for m in matches if m == 1)}/{len(matches)}"
    else:
        score = round(50 * min(avg / 120, 1) + 30 * old90 + 20 * old180)
        exact = None
    return {"평균경과일": round(avg) if ages else None, "노후비율": round(old180 * 100) if ages else None,
            "제목일치": exact, "빈집점수": score}


VACANCY_EMPTY, VACANCY_MID = 50, 25


def vacancy_label(score) -> str:
    if score is None:
        return "-"
    return "🏚 빈집" if score >= VACANCY_EMPTY else ("보통" if score >= VACANCY_MID else "꽉 참")


REGION_MODIFIERS = ("배달", "포장", "맛집", "카페", "술집", "데이트", "브런치", "회식", "모임", "혼밥", "디저트", "가볼만한곳")


def split_region(region: str) -> tuple:
    """'공릉배달' → ('공릉', '배달', '공릉') · '공릉역' → ('공릉역', '', '공릉') · '성수 브런치' → ('성수', '브런치', '성수')
    (장소, 메뉴·상황 단어, 키워드 거르기용 핵심 지명)"""
    r = (region or "").strip()
    if not r:
        return "", "", ""
    parts = r.split()
    place, modifier = parts[0], " ".join(parts[1:])
    if not modifier:
        for m in REGION_MODIFIERS:
            if place.endswith(m) and len(place) > len(m) + 1:
                place, modifier = place[: -len(m)], m
                break
    core = re.sub(r"(역|동|구|시)$", "", place) if len(place) > 2 else place
    return place, modifier, core


def season_words(month: int) -> list:
    from config import FOOD_SEASON_SEEDS
    return FOOD_SEASON_SEEDS.get(month, [])


def build_seeds(category: str, month: int, region: str) -> list:
    """시드 키워드 기본값. 시드는 '출발점'일 뿐이고, 검색광고 API가 시드마다 실제로 검색되는 연관 키워드를
    수십~수백 개씩 찾아와요. 그래서 '지역+시즌 음식'처럼 아무도 안 치는 조합보다
    실제로 많이 치는 짧은 조합 몇 개 + 이번 달 시즌 메뉴 몇 개가 더 많이·정확하게 찾아요."""
    from config import CATEGORY_SEEDS
    if category != "맛집·카페":
        return list(CATEGORY_SEEDS[category])
    season = season_words(month)
    place, modifier, _ = split_region(region)
    if not place:
        return list(season)
    seeds = []
    if modifier:
        seeds += [f"{place} {modifier}", f"{place} {modifier} 추천"]
    seeds += [f"{place} 맛집", f"{place} 카페", f"{place} 술집", f"{place} 데이트"]
    # 시즌 메뉴는 '음식 이름'만 지역과 붙여요 (크리스마스 케이크·연말 모임 같은 행사는 지역 없이도 넣어요)
    events = ("크리스마스", "연말", "송년", "신년", "설날", "추석", "발렌타인", "어버이날", "가정의달", "졸업", "입학",
              "할로윈", "빼빼로", "수능", "복날", "휴가", "피크닉", "벚꽃", "단풍")
    foods = [s for s in season if not any(e in s for e in events)]
    seeds += [f"{place} {s}" for s in foods[:4]]
    return list(dict.fromkeys(seeds))[:15]


GENERIC_TOKENS = {"맛집", "카페", "추천", "후기", "가격", "메뉴", "예약", "주차", "웨이팅", "포장", "배달", "근처", "주변",
                  "데이트", "모임", "디저트", "브런치", "정리", "총정리", "방문", "솔직", "내돈내산", "리뷰"}


def _tokens(text: str) -> set:
    out = set()
    for t in re.split(r"[\s,·|/()\[\]!?.~#]+", text or ""):
        t = t.strip()
        if len(t) < 2 or t in GENERIC_TOKENS:
            continue
        out.add(t)
        core = re.sub(r"(역|동|구|시|점)$", "", t)       # 공릉역 → 공릉, 성수동 → 성수
        if len(core) >= 2:
            out.add(core)
    return out


def related_posts(kw: str, body: str = "", blog_id: str = None, limit: int = 3) -> list:
    """내 블로그 RSS + 보관함 발행 글 중 지역·메뉴가 겹치는 과거 글 → [{title, link, why, score}]"""
    blog_id = get_cfg().blog_id if blog_id is None else blog_id
    want = _tokens(kw)
    if not want:
        return []
    cands = {}
    for r in my_recent_posts(blog_id):
        cands[r["link"]] = {"title": r["title"], "link": r["link"], "text": f"{r['title']} {r.get('tags', '')}"}
    try:
        for p in load_data().get("posts", []):
            if p.get("status") == "발행 완료" and p.get("url"):
                cands.setdefault(p["url"], {"title": p.get("title", ""), "link": p["url"],
                                            "text": f"{p.get('title', '')} {p.get('keyword', '')} {p.get('tags', '')}"})
    except Exception:
        pass
    kw_ns = kw.replace(" ", "")
    out = []
    for c in cands.values():
        if c["link"] and c["link"] in (body or ""):
            continue                                         # 이미 본문에 넣은 글
        if kw_ns and kw_ns in c["title"].replace(" ", ""):
            continue                                         # 같은 키워드 글은 경쟁 글이라 빼요
        hit = want & _tokens(c["text"])
        if not hit:
            continue
        out.append({"title": c["title"], "link": c["link"], "why": ", ".join(sorted(hit)[:3]), "score": len(hit)})
    return sorted(out, key=lambda x: -x["score"])[:limit]


RELATED_HEAD = "▶ 함께 보면 좋은 글"


def insert_related_block(body: str, picks: list) -> str:
    """본문 맨 아래 '함께 보면 좋은 글' 블록 넣기 (이미 있으면 바꿔 끼워요)"""
    block = RELATED_HEAD + "\n" + "\n".join(f"- {p['title']} : {p['link']}" for p in picks)
    if RELATED_HEAD in body:
        head, _, rest = body.partition(RELATED_HEAD)
        tail_lines = rest.split("\n")[1:]
        keep = [l for l in tail_lines if not l.startswith("- ")]
        # 블록 다음에 다른 내용이 있으면 그대로 이어 붙여요
        after = "\n".join(keep).strip()
        return head.rstrip() + "\n\n" + block + ("\n\n" + after if after else "")
    return body.rstrip() + "\n\n" + block


def _to_date(v):
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def sponsor_deadlines(posts: list, today: date = None, days: int = 7) -> list:
    """체험단 글 중 방문 기한·포스팅 마감이 7일 안이거나 지난 것 → [{post, what, due, dday}] (급한 순)"""
    today = today or date.today()
    out = []
    for p in posts:
        if not p.get("sponsor") or p.get("status") == "발행 완료":
            continue
        for field, what in (("visit_due", "방문"), ("post_due", "포스팅")):
            if field == "visit_due" and p.get("status") not in ("방문 예정",):
                continue                                     # 이미 다녀왔으면 방문 기한은 지나도 괜찮아요
            d = _to_date(p.get(field))
            if d and (d - today).days <= days:
                out.append({"post": p, "what": what, "due": d, "dday": (d - today).days})
    return sorted(out, key=lambda x: x["dday"])


def sponsor_value_by_month(posts: list) -> dict:
    """체험단 제공 가치(원)를 월별로 합산 → {"2026-12": 150000, …} (방문 기한 → 작성일 순으로 기준 날짜)"""
    out = {}
    for p in posts:
        if not p.get("sponsor"):
            continue
        try:
            v = int(p.get("benefit_value") or 0)
        except (TypeError, ValueError):
            v = 0
        if not v:
            continue
        d = _to_date(p.get("visit_due")) or _to_date(p.get("created")) or date.today()
        key = f"{d:%Y-%m}"
        out[key] = out.get(key, 0) + v
    return dict(sorted(out.items()))


# ════════════════════════════════════════════════════════════════
# Phase 3 — 제목 CTR 진단 · 모바일 가독성
# ════════════════════════════════════════════════════════════════
MOBILE_TITLE_CUT = 24              # 네이버 모바일 검색 결과에서 제목이 보통 잘리는 글자 수 (공백 포함)
AD_WORDS = ["최고", "최저가", "100%", "무료", "공짜", "대박", "역대급", "완벽", "1위", "강추", "무조건", "충격", "레전드",
            "필수템", "꼭 보세요", "클릭", "파격", "특가", "할인코드", "광고", "협찬 아님", "!!", "??", "ㅋㅋ"]


def title_ctr(title: str, kw: str) -> dict:
    """모바일 컷라인 · 키워드 앞배치 · 숫자 · 광고성 금칙어 → 점수(100)와 배지 재료"""
    t = (title or "").strip()
    n = len(t)
    t_ns, kw_ns = t.replace(" ", ""), (kw or "").replace(" ", "")
    pos = t_ns.find(kw_ns) if kw_ns else -1
    front = 0 <= pos <= 6                                 # 앞 6글자 안에서 시작
    in_cut = pos >= 0 and len(t[:MOBILE_TITLE_CUT].replace(" ", "")) >= pos + len(kw_ns)
    has_num = bool(re.search(r"\d", t))
    ads = [w for w in AD_WORDS if w in t]
    len_ok = 15 <= n <= MOBILE_TITLE_CUT + 6
    score = 30 * front + 20 * in_cut + 20 * has_num + 20 * (not ads) + 10 * len_ok
    return {"title": t, "len": n, "cut": n > MOBILE_TITLE_CUT, "front": front, "in_cut": in_cut, "kw_found": pos >= 0,
            "num": has_num, "ads": ads, "len_ok": len_ok, "score": score}


MOBILE_CHARS_PER_LINE = 19         # 360px 화면(본문 폭 약 328px, 16px 글자) 한 줄 한글 글자 수
MOBILE_LINES_PER_SCREEN = 17


def mobile_readability(body: str) -> dict:
    """360px 기준 문단 줄 수 · 긴 문단 · 예상 화면 수 · 사진 사이 글 덩어리"""
    paras, cur = [], []
    for line in body.splitlines():
        t = line.strip()
        if not t or t.startswith(("[📷", "[🖼️", "▶", "◾", "📌", "❓", "☑️", "📍")):
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        cur.append(t)
    if cur:
        paras.append(" ".join(cur))
    lines_of = lambda p: max(1, math.ceil(len(p) / MOBILE_CHARS_PER_LINE))
    total_lines = sum(lines_of(p) for p in paras) + body.count("[📷") * 12 + body.count("[🖼️") * 12   # 사진 1장 ≈ 12줄 높이
    long_paras = [p for p in paras if lines_of(p) >= 6]
    return {"문단 수": len(paras), "평균 줄 수": round(sum(lines_of(p) for p in paras) / max(len(paras), 1), 1),
            "긴 문단": long_paras, "예상 화면 수": max(1, math.ceil(total_lines / MOBILE_LINES_PER_SCREEN))}


# ════════════════════════════════════════════════════════════════
# v2.1 — 발행 글 RSS 일괄 매칭
# ════════════════════════════════════════════════════════════════
MATCH_STATUSES = ("초안", "사진 넣는 중")


def _norm_tokens(text: str) -> set:
    return {t for t in re.split(r"[\s,·|/()\[\]!?.~#:'\"<>-]+", (text or "").lower()) if len(t) >= 2}


def match_published(posts: list, rss: list) -> list:
    """'초안·사진 넣는 중'인 보관함 글 ↔ 내 블로그 RSS 최신 글 짝 찾기
    → [{post_id, title, rss_title, link, why}] (글 하나에 RSS 하나, 점수 높은 순으로 겹치지 않게)
    기준: 메인 키워드가 RSS 제목에 그대로 있으면 확실, 아니면 제목 단어가 절반 이상 겹칠 때"""
    linked = {p.get("url") for p in posts if p.get("url")}
    cands = []
    for p in posts:
        if p.get("status") not in MATCH_STATUSES or p.get("url"):
            continue
        kw_ns = (p.get("keyword") or "").replace(" ", "").lower()
        titles = [p.get("title", "")] + list(p.get("titles") or [])
        for r in rss:
            if not r.get("link") or r["link"] in linked:
                continue
            rt = r.get("title", "")
            rt_ns = rt.replace(" ", "").lower()
            best_j = 0.0
            for t in titles:
                a, b = _norm_tokens(t), _norm_tokens(rt)
                if a and b:
                    best_j = max(best_j, len(a & b) / len(a | b))
            if any(t and t.replace(" ", "").lower() == rt_ns for t in titles):
                score, why = 3.0, "제목이 같아요"
            elif kw_ns and kw_ns in rt_ns:
                score, why = 2.0 + best_j, f"키워드 '{p.get('keyword')}'가 제목에 있어요"
            elif best_j >= 0.5:
                score, why = 1.0 + best_j, f"제목 단어가 {round(best_j * 100)}% 겹쳐요"
            else:
                continue
            cands.append((score, p, r, why))
    out, used_p, used_r = [], set(), set()
    for score, p, r, why in sorted(cands, key=lambda x: -x[0]):
        if p["id"] in used_p or r["link"] in used_r:
            continue
        used_p.add(p["id"])
        used_r.add(r["link"])
        out.append({"post_id": p["id"], "title": p.get("title", ""), "rss_title": r.get("title", ""),
                    "link": r["link"], "why": why})
    return out
