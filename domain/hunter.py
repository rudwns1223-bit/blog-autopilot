"""
domain/hunter.py — 🏚 빈집 키워드 자동 탐색
주제 하나(예: '공릉 맛집')만 넣으면
  1) 검색광고 API로 실제 검색되는 연관 키워드를 모으고 (2단계 확장)
  2) 지금 상위 글 제목에서 자주 나오는 메뉴·상황 단어로 롱테일 조합을 더한 뒤
  3) 후보마다 블로그 상위 10개 글(작성일·제목)과 문서수를 동시에 조사해
  4) '빈집 기회 점수' = 빈집(제목 불일치·오래됨) 55% + 경쟁 낮음 25% + 검색량 20% 로 순위를 매겨요.
API 호출: 검색광고 최대 3번 + 블로그 검색 (후보 수 + 1)번
"""
import math
import re
from collections import Counter

from config import Settings
from domain.prompts import RELEVANCE_PROMPT
from domain.analyzer import (GENERIC_TOKENS, already_written, split_region, used_keywords, vacancy_label,
                             vacancy_stats)
from services.naver_api import blog_stats_parallel, blog_stats_raw, searchad_related

# 상위 글 제목에서 롱테일 재료로 쓰지 않을 말
TITLE_STOP = GENERIC_TOKENS | {"솔직", "후기", "방문", "다녀왔어요", "내돈내산", "리뷰", "정리", "총정리", "위치", "영업시간",
                               "메뉴판", "가격", "주차", "웨이팅", "다녀온", "먹어본", "진짜", "완전", "그리고", "에서", "까지",
                               "있는", "좋은", "맛있는", "추천해요", "추천합니다", "체험단", "협찬", "제공", "광고"}
# 검색광고 키가 없을 때 쓰는 기본 의도 단어
# 지명이 다른 뜻으로 읽히는 키워드(하계=여름, 방학 등) — AI 검수가 없을 때도 빼요
OFF_TOPIC = ("휴가", "방학", "올림픽", "캠프", "학기", "인턴", "세미나", "유니버시아드", "보양식", "패션", "코디", "원피스",
             "수영복", "스포츠", "아파트", "부동산", "매매", "전세", "월세", "학원", "병원", "치과", "채용", "알바", "날씨",
             "버스", "지하철", "시간표", "축제일정")
INTENTS = ["추천", "가성비", "혼밥", "데이트", "점심", "저녁", "회식", "주차", "웨이팅", "포장", "배달", "신상", "분위기",
           "술집", "카페", "디저트", "브런치", "모임", "아이랑", "늦게까지"]


def pretty_kw(kw: str, place: str, core: str) -> str:
    """검색광고 키워드는 띄어쓰기가 없어요 → '공릉역돈까스' → '공릉역 돈까스'"""
    k = kw.replace(" ", "")
    for p in sorted({place.replace(" ", ""), core + "역", core + "동", core}, key=len, reverse=True):
        if p and k.startswith(p) and len(k) > len(p):
            return f"{p} {k[len(p):]}"
    return kw


def title_words(titles: list, place: str, core: str, top: int = 8) -> list:
    """상위 글 제목에 자주 나오는 메뉴·상황 단어 (지명·흔한 말 제외)"""
    cnt = Counter()
    for t in titles:
        seen = set()
        for w in re.split(r"[\s,·|/()\[\]!?.~#:'\"<>]+", t or ""):
            w = re.sub(r"(은|는|이|가|을|를|에|의|도|와|과|로|으로)$", "", w.strip())
            if len(w) < 2 or w in TITLE_STOP or core in w or w.isdigit() or w in seen:
                continue
            seen.add(w)
            cnt[w] += 1
    return [w for w, c in cnt.most_common(top * 2) if c >= 2][:top]


def ai_relevance(cfg: Settings, topic: str, keywords: list) -> tuple:
    """AI로 주제와 맞는 키워드만 남기기 → (남길 키워드 set, 지역 해석 한 줄). 실패하면 (빈 set, '')"""
    from domain.writer import ask
    from services.llm import extract_json
    try:
        raw, _ = ask(cfg, RELEVANCE_PROMPT, f"[주제] {topic}\n[키워드]\n" + "\n".join(keywords[:80]),
                     temperature=0.1, max_tokens=3000)
        got = extract_json(raw, "object") or {}
        norm = {k.replace(" ", ""): k for k in keywords}
        keep = {norm[x.replace(" ", "")] for x in got.get("남길것", []) if isinstance(x, str) and x.replace(" ", "") in norm}
        return keep, str(got.get("지역해석") or "")
    except Exception:
        return set(), ""


def opportunity(vac: int, vol, docs) -> int:
    """빈집 기회 점수 (0~100)"""
    vac = vac or 0
    if vol and docs is not None:
        ratio = max(docs / max(vol, 1), 0.05)
        comp = max(0, min(100, 90 - 35 * math.log10(ratio)))      # 1배 90 · 3배 73 · 10배 55 · 30배 38
    else:
        comp = 50
    v = max(0, min(100, 25 * math.log10(vol))) if vol else 50      # 100회 50 · 1,000회 75 · 1만 회 100
    return round(0.55 * vac + 0.25 * comp + 0.20 * v)


def _reason(r: dict) -> str:
    bits = []
    if r.get("제목일치"):
        n = int(str(r["제목일치"]).split("/")[0])
        bits.append("상위 10개 중 이 키워드를 제목에 그대로 쓴 글 " + (f"{n}개뿐" if n <= 3 else f"{n}개"))
    if r.get("평균경과일") is not None:
        bits.append(f"상위 글 평균 {r['평균경과일']}일 전")
    if r.get("월간검색량"):
        bits.append(f"월 {r['월간검색량']:,}회 검색")
    if r.get("블로그문서수") is not None and r.get("월간검색량"):
        bits.append(f"문서 {r['블로그문서수']:,}개 (검색의 {r['블로그문서수'] / max(r['월간검색량'], 1):.1f}배)")
    return " · ".join(bits)


def _demo_rows(topic: str, place: str, core: str) -> list:
    import random
    from datetime import date, timedelta
    rnd = random.Random(topic)
    tails = ["돈까스", "혼밥", "데이트", "가성비 맛집", "회식", "파스타", "국밥", "주차 되는 맛집", "브런치", "이자카야",
             "늦게까지 하는 곳", "아이랑 갈만한 곳", "카레", "포장 맛집", "점심 특선", "분위기 좋은 술집", "초밥", "쌀국수"]
    rows = []
    for t in tails:
        kw = f"{place} {t}"
        vol = int(rnd.lognormvariate(6.3, 1.0)) + 30
        ages = [int(rnd.expovariate(1 / rnd.choice([30, 80, 200]))) for _ in range(10)]
        hit = rnd.choice([0.1, 0.3, 0.6, 0.9])
        dates = [(date.today() - timedelta(days=a)).strftime("%Y%m%d") for a in ages]
        titles = [(kw if rnd.random() < hit else f"{place} 맛집 모음") + f" 후기 {i}" for i in range(10)]
        rows.append({"키워드": kw, "월간검색량": vol, "블로그문서수": int(vol * rnd.uniform(0.5, 25)),
                     "_dates": dates, "_titles": titles})
    return rows


def hunt(cfg: Settings, topic: str, min_vol: int = 50, max_candidates: int = 40, on_progress=None) -> dict:
    """주제 → 빈집 기회 순위
    반환: {"rows": [...], "evidence": {키워드: [(날짜, 제목)]}, "notes": [안내문], "topic_titles": [...]}"""
    say = on_progress or (lambda pct, msg: None)
    place, modifier, core = split_region(topic)
    if not core:
        return {"rows": [], "evidence": {}, "notes": ["주제를 입력해 주세요."], "topic_titles": [], "interpretation": ""}
    notes = []
    used = used_keywords(cfg.blog_id)
    interpretation = f"'{core}'이 들어간 {modifier or '맛집'}·먹거리 키워드만 찾았어요."

    if cfg.demo:
        say(60, "데모 데이터로 조사하는 중...")
        cands = _demo_rows(topic, place, core)
        stats = {r["키워드"]: {"total": r["블로그문서수"], "dates": r["_dates"], "titles": r["_titles"]} for r in cands}
        vols = {r["키워드"]: r["월간검색량"] for r in cands}
        topic_titles = []
    else:
        # ① 지금 이 주제 상위 글 제목 → 자주 나오는 메뉴·상황 단어
        say(5, "지금 상위 글이 무엇을 다루는지 보는 중...")
        topic_titles = []
        if cfg.has_naver:
            try:
                topic_titles = blog_stats_raw(topic, cfg.nv_id, cfg.nv_sec, cfg.nv_kind).get("titles", [])
            except Exception as e:
                notes.append(f"상위 글 제목을 못 가져왔어요: {e}")
        mined = [f"{place} {w}" for w in title_words(topic_titles, place, core)]

        # ② 검색광고: 주제 → (상위 연관어 + 제목 단어 조합) 2단계 확장
        vols = {}
        if cfg.has_searchad:
            say(15, "실제로 검색되는 연관 키워드를 모으는 중...")
            # 지명 단독('하계')은 다른 뜻(여름)으로 읽혀서 쓰지 않고, 늘 '지명+맛집/카페' 꼴로만 물어봐요
            what = modifier or "맛집"
            hints1 = list(dict.fromkeys([topic, f"{place}{what}", f"{core}역{what}", f"{core}동{what}",
                                         f"{place}맛집"]))[:5]
            try:
                rel = searchad_related(tuple(hints1), cfg.sa_cid, cfg.sa_acc, cfg.sa_sec)
                for r in rel:
                    vols[r["키워드"]] = max(vols.get(r["키워드"], 0), r["월간검색량"])
                on_topic = sorted([k for k in vols if core in k.replace(" ", "") and k.replace(" ", "")
                                   not in {h.replace(" ", "") for h in hints1}], key=lambda k: -vols[k])
                hints2 = list(dict.fromkeys(on_topic[:5] + mined[:5]))[:10]
                say(30, "롱테일 키워드로 한 번 더 넓히는 중...")
                for i in range(0, len(hints2), 5):
                    for r in searchad_related(tuple(hints2[i:i + 5]), cfg.sa_cid, cfg.sa_acc, cfg.sa_sec):
                        vols[r["키워드"]] = max(vols.get(r["키워드"], 0), r["월간검색량"])
            except Exception as e:
                notes.append(f"검색광고 API 확장 실패 ({e}) — 상위 글 제목과 기본 조합으로만 찾았어요.")
        else:
            notes.append("검색광고 API 키가 없어서 검색량 없이 '상위 글 제목 단어 + 자주 쓰는 상황 단어' 조합으로 찾았어요. "
                         "키를 넣으면 실제 검색되는 키워드로 훨씬 정확해져요.")

        # ③ 후보 고르기: 주제 지명이 들어 있고, 검색량이 너무 적지 않은 것
        cand = {}
        for k, v in vols.items():
            if core in k.replace(" ", "") and v >= min_vol:
                cand[pretty_kw(k, place, core)] = v
        if not vols:
            for kw in mined + [f"{place} {w}" for w in INTENTS]:
                cand.setdefault(kw, None)
        cand = {k: v for k, v in cand.items() if not any(w in k for w in OFF_TOPIC)}
        # AI 검수: 지명이 다른 뜻으로 쓰였거나 음식과 상관없는 후보 빼기 (AI 1회)
        if cfg.ai_ready and len(cand) > 3:
            say(33, "주제와 상관없는 키워드를 거르는 중...")
            keep, interp = ai_relevance(cfg, topic, list(cand))
            if keep:
                dropped = [k for k in cand if k not in keep]
                cand = {k: v for k, v in cand.items() if k in keep}
                if dropped:
                    notes.append(f"주제와 상관없어 보여서 뺀 키워드 {len(dropped)}개: {', '.join(dropped[:6])}"
                                 + (" …" if len(dropped) > 6 else ""))
            if interp:
                interpretation = f"'{topic}'을 '{interp}'(으)로 보고 찾았어요."
        head = topic.replace(" ", "")
        ordered = sorted(cand, key=lambda k: -(cand[k] or 0))
        # 검색량 1위 몇 개(대표 키워드)는 늘 꽉 차 있어서, 중간·롱테일 쪽에 자리를 더 줘요
        ordered = [k for k in ordered if k.replace(" ", "") != head]
        picks = ordered[:max_candidates]

        # ④ 후보마다 상위 10개 글 조사 (동시에 5개씩)
        stats = {}
        if cfg.has_naver and picks:
            def _tick(n, total, kw_):
                say(35 + int(55 * n / total), f"상위 글 조사 중... {n}/{total} · {kw_}")
            stats, err = blog_stats_parallel(picks, cfg.nv_id, cfg.nv_sec, cfg.nv_kind, on_progress=_tick)
            if err is not None:
                notes.append(f"일부 키워드는 조사하지 못했어요 ({getattr(getattr(err, 'response', None), 'status_code', err)}).")
        elif not cfg.has_naver:
            notes.append("네이버 검색 키가 없어서 상위 글을 조사할 수 없어요. 사이드바에서 키를 넣어 주세요.")
        vols = cand
        cands = [{"키워드": k} for k in picks]

    # ⑤ 점수
    rows, evidence = [], {}
    for c in cands:
        kw = c["키워드"]
        s = stats.get(kw) or {}
        if not s:
            continue
        v = vacancy_stats(s.get("dates", []), s.get("titles", []), kw)
        vol = vols.get(kw)
        docs = s.get("total")
        row = {"키워드": kw, "기회점수": opportunity(v["빈집점수"], vol, docs), "빈집": vacancy_label(v["빈집점수"]),
               "빈집점수": v["빈집점수"], "제목일치": v["제목일치"], "평균경과일": v["평균경과일"],
               "월간검색량": vol, "블로그문서수": docs, "이미 씀": already_written(kw, used)[:24]}
        row["이유"] = _reason(row)
        rows.append(row)
        evidence[kw] = list(zip(s.get("dates", []), s.get("titles", [])))
    rows.sort(key=lambda r: -r["기회점수"])
    say(100, "완료!")
    return {"rows": rows, "evidence": evidence, "notes": notes, "topic_titles": topic_titles,
            "interpretation": interpretation}
