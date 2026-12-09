"""
domain/analyzer.py — 점수·검사 로직 (AI 호출 없음)
- 키워드 점수화(score_row), 이미 쓴 키워드 확인
- 원고 품질검사, 예전 글 유사 문장 검사, 체험단 조건 검사, 발행 준비도
- 팩트체크 보조(출처 없는 숫자 줄 찾기, 매장별 묶기, 숫자 표기 정규화)
- 보관함 순위 라벨, 시즌 캘린더 일정
"""
import math
import re
from datetime import date, timedelta

from config import AI_TONE_PATTERNS, SEASON_EVENTS, secret
from domain.parser import CITE_RE
from domain.prompts import NOORI_PAST_TEXT, NOORI_STYLE_SAMPLE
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
    out = []
    for y in (today.year, today.year + 1):
        for m, d, name, kws in SEASON_EVENTS:
            ev = date(y, m, d)
            start, end = ev - timedelta(days=21), ev - timedelta(days=7)
            if today - timedelta(days=7) <= ev <= today + timedelta(weeks=weeks):
                out.append({"date": ev, "start": start, "end": end, "name": name, "kws": kws})
    return sorted(out, key=lambda e: e["date"])
