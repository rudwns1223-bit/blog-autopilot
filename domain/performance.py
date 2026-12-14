"""
domain/performance.py — 글별 성과 분석 (v3.0)
조회수·7일/30일 성과·애드포스트 수익은 사용자가 직접 넣거나 CSV로 올린 값만 써요 (임의로 만들지 않아요).
제목 유형·콘텐츠 유형·본문 길이·사진 수·순위 흐름은 보관함 원고에서 계산해요.
분석은 '함께 나타나는 경향'일 뿐 원인이 아니에요. 묶음마다 글 수를 같이 보여주고, 3편 미만이면 비교하지 않아요.
"""
import csv
import io
import re
import statistics
from datetime import date

METRICS = [("views", "누적 조회수"), ("views_7", "7일 조회수"), ("views_30", "30일 조회수"), ("revenue", "애드포스트 수익(원)")]
MIN_GROUP = 3
CAUSATION_NOTE = ("함께 나타나는 경향일 뿐 원인이 아니에요. 계절·키워드 경쟁·발행 시간 같은 다른 요인이 더 클 수 있어요. "
                  "글 수가 적은 묶음은 비교하지 않았어요.")
CSV_ALIASES = {
    "url": ["url", "주소", "링크", "글주소", "link"],
    "title": ["title", "제목", "글제목"],
    "views": ["views", "조회수", "누적조회수", "조회"],
    "views_7": ["views_7", "7일", "7일조회수", "일주일조회수"],
    "views_30": ["views_30", "30일", "30일조회수", "한달조회수"],
    "revenue": ["revenue", "수익", "애드포스트", "애드포스트수익", "수익(원)"],
}


def title_type(title: str) -> str:
    t = title or ""
    if re.search(r"[?？]|어디|뭐|할까|일까|인가요", t):
        return "질문형"
    if re.search(r"(TOP|BEST|베스트)\s?\d|\d+\s?(곳|선|가지)", t, re.I):
        return "리스트형"
    if re.search(r"(총정리|정리|가격표|가격 비교|예약 방법|방법|꿀팁|가이드)", t):
        return "정보정리형"
    if re.search(r"\d", t):
        return "숫자 포함 후기형"
    return "일반 후기형"


def length_bucket(n: int) -> str:
    return "1,500자 미만" if n < 1500 else "1,500~2,500자" if n < 2500 else "2,500자 이상"


def photo_bucket(n: int) -> str:
    return "사진 0~7장" if n < 8 else "사진 8~15장" if n <= 15 else "사진 16장+"


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", "").replace("원", "").strip())
    except ValueError:
        return None


def features(p: dict) -> dict:
    body = p.get("body", "")
    n_chars = len(re.sub(r"\s", "", body))
    n_photo = body.count("[📷")
    ranks = [r.get("rank") for r in p.get("ranks", []) if r.get("rank")]
    trend = ""
    if len(ranks) >= 2:
        trend = "상승" if ranks[-1] < ranks[0] - 2 else "하락" if ranks[-1] > ranks[0] + 2 else "유지"
    perf = p.get("perf") or {}
    return {"id": p.get("id"), "제목": p.get("title", ""), "키워드": p.get("keyword", ""), "발행일": p.get("published") or p.get("created", ""),
            "콘텐츠 유형": p.get("kind", ""), "제목 유형": title_type(p.get("title", "")), "본문 길이": n_chars,
            "길이 구간": length_bucket(n_chars), "사진 수": n_photo, "사진 구간": photo_bucket(n_photo),
            "최근 순위": ranks[-1] if ranks else None, "순위 흐름": trend,
            **{label: _num(perf.get(k)) for k, label in METRICS}}


def table(posts: list) -> list:
    return [features(p) for p in posts if p.get("status") == "발행 완료"]


def compare(rows: list, metric_label: str, by: str) -> list:
    """by 묶음별 중앙값 (글 수 포함). 값이 있는 글만, MIN_GROUP 미만 묶음은 '비교 안 함'"""
    groups = {}
    for r in rows:
        v = r.get(metric_label)
        if v is not None:
            groups.setdefault(r.get(by) or "-", []).append(v)
    out = []
    for g, vals in groups.items():
        out.append({"묶음": g, "글 수": len(vals), "중앙값": statistics.median(vals) if len(vals) >= MIN_GROUP else None})
    return sorted(out, key=lambda x: (x["중앙값"] is None, -(x["중앙값"] or 0)))


def top_traits(rows: list, metric_label: str) -> list:
    """성과 상위 글들의 공통점 (상위 1/3 vs 나머지, 각 3편 이상일 때만)"""
    have = [r for r in rows if r.get(metric_label) is not None]
    if len(have) < 6:
        return []
    have.sort(key=lambda r: -r[metric_label])
    k = max(len(have) // 3, 3)
    top, rest = have[:k], have[k:]
    notes = []
    for col in ("제목 유형", "콘텐츠 유형", "길이 구간", "사진 구간"):
        cnt = {}
        for r in top:
            cnt[r[col]] = cnt.get(r[col], 0) + 1
        val, n = max(cnt.items(), key=lambda x: x[1])
        share_top = n / len(top)
        share_rest = sum(1 for r in rest if r[col] == val) / max(len(rest), 1)
        if share_top >= 0.6 and share_top - share_rest >= 0.25:
            notes.append(f"{metric_label} 상위 {len(top)}편 중 {n}편이 '{val}' (나머지 글은 {round(share_rest * 100)}%)")
    return notes


def renewal_candidates(posts: list, today: date = None) -> list:
    """업데이트·리뉴얼할 만한 글 — 이유와 함께"""
    today = today or date.today()
    out = []
    for p in posts:
        if p.get("status") != "발행 완료":
            continue
        f = features(p)
        try:
            age = (today - date.fromisoformat(str(f["발행일"])[:10])).days
        except ValueError:
            age = 0
        reasons = []
        ranks = [r.get("rank") or 101 for r in p.get("ranks", [])]
        if len(ranks) >= 2 and min(ranks) <= 20 and ranks[-1] - min(ranks) >= 5:
            reasons.append(f"순위가 {min(ranks)}위 → {ranks[-1] if ranks[-1] <= 100 else '100위 밖'}로 내려갔어요")
        if p.get("kind") == "정보성 글" and age >= 150 and re.search(r"\d[\d,]*\s?(만\s?)?원|\d{1,2}월", p.get("body", "")):
            reasons.append(f"발행 {age}일 지난 정보성 글이라 가격·날짜가 바뀌었을 수 있어요")
        v7, v30 = f["7일 조회수"], f["30일 조회수"]
        if v7 and v30 and v30 < v7 * 1.3 and age >= 30:
            reasons.append("첫 주 이후 조회가 거의 늘지 않았어요 — 제목·도입을 검색 의도에 맞게 손볼 후보")
        if reasons:
            out.append({"id": p.get("id"), "제목": f["제목"], "키워드": f["키워드"], "이유": " · ".join(reasons)})
    return out


def parse_csv(raw: bytes) -> list:
    """조회수 CSV → [{url, title, views, views_7, views_30, revenue}] (열 이름은 한글·영문 모두)"""
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    norm = lambda s: re.sub(r"[\s_]", "", (s or "").lower())
    colmap = {}
    for col in reader.fieldnames or []:
        for key, names in CSV_ALIASES.items():
            if norm(col) in {norm(n) for n in names}:
                colmap[col] = key
    rows = []
    for r in reader:
        row = {colmap[c]: (v or "").strip() for c, v in r.items() if c in colmap}
        if row.get("url") or row.get("title"):
            rows.append(row)
    return rows


def apply_csv(posts: list, rows: list) -> tuple:
    """CSV 줄을 보관함 글에 붙이기 (주소 → 제목 순으로 맞춤) → (붙인 수, 못 찾은 줄)"""
    tail = lambda u: (re.search(r"(\d{6,})", u or "") or [None, (u or "").rstrip("/")])[1]
    matched, missing = 0, []
    for r in rows:
        target = None
        if r.get("url"):
            target = next((p for p in posts if p.get("url") and tail(p["url"]) == tail(r["url"])), None)
        if target is None and r.get("title"):
            t = r["title"].replace(" ", "")
            target = next((p for p in posts if p.get("title", "").replace(" ", "")[:15] == t[:15]), None)
        if target is None:
            missing.append(r.get("title") or r.get("url"))
            continue
        perf = dict(target.get("perf") or {})
        for k, _ in METRICS:
            if r.get(k) not in (None, "") and _num(r[k]) is not None:
                perf[k] = _num(r[k])
        perf["updated"] = date.today().isoformat()
        target["perf"] = perf
        matched += 1
    return matched, missing
