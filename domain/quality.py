"""
domain/quality.py — 원고 자연스러움·사실 보존·콘텐츠 품질 (v3.0)
- naturalness_report: 'AI가 쓴 티'가 나는 패턴을 문장 단위로 찾아요 (편집 프롬프트와 품질 점수에 같이 써요)
- preservation_check: 편집 전후로 사진 파일명·가격·체험단 필수 조건·출처 번호가 사라졌는지
- recent_openings: 최근 글들의 도입·마무리 (새 글이 비슷하게 시작·끝나지 않게)
- content_quality: 콘텐츠 품질 100점 (규칙 + AI 의미 평가) — Phase 5
※ AI 점수는 추정치예요. 검색 순위·조회수를 보장하지 않아요.
"""
import re
import statistics

from domain.style import ending_of, split_sentences

PHOTO_LINE = re.compile(r"^\[📷[^\]]*\]$")
PHOTO_FILE = re.compile(r"\[📷\s*사진:\s*(.+?)(?:\s+-\s+[^\]]*)?\]")
HEAD_PREFIX = ("▶", "◾", "📌", "❓", "☑️", "📍", "Q.", "A.", "#")

STOCK_GREETING = re.compile(r"^(안녕하세요|여러분|오늘은|이번\s?포스팅|오늘\s?소개|반갑습니다)")
STOCK_CLOSING = re.compile(r"(다음에\s?또|또\s?올게요|재방문\s?의사|도움이\s?되셨|감사합니다|추천드려요|추천합니다|강력\s?추천|"
                           r"이상으로|포스팅을\s?마|마무리하겠|그럼\s?이만)")
EMPTY_INTERJ = re.compile(r"(와~+|우와|헐|대박|정말|진짜|완전|너무너무|넘\s)")
AD_WORDS = re.compile(r"(강추|강력\s?추천|인생\s?(맛집|메뉴)|최고의|완벽한|역대급|미쳤|존맛|극강|환상적|황홀|꼭\s?가보세요|무조건|후회\s?없|"
                      r"놓치지\s?마세요|특별한\s?경험|잊지\s?못할|감동적)")
PRAISE = re.compile(r"(맛있|좋았|훌륭|괜찮았|만족|최고|맛났)")
CONCRETE = re.compile(r"(바삭|촉촉|쫄깃|짭|달[고콤달]|단맛|매[콤운]|두[툼껍]|얇|뜨거|따뜻|차갑|식감|향|간이|간은|간도|양이|양은|\d|원|그램|"
                      r"육즙|담백|느끼|고소|새콤|씹|부드럽|질기|탱글|크리미|기름|소스|국물|불맛|숯|굽|튀김|면발|밥알)")
CONJ_START = re.compile(r"^(그리고|또한|그래서|그런데|하지만|게다가|무엇보다|뿐만 아니라|그러나|따라서)")
PHOTO_RESTATE = re.compile(r"(사진(에서|처럼|을\s?보시면|으로\s?보시|에\s?보이)|보이시나요|보시다시피|보이는\s?것처럼|사진\s?속)")
EXPERIENCE_RISK = {   # 근거 없이 쓰면 안 되는 경험 — 근거 자료에 이 단어가 없으면 경고
    "직원·응대": r"(직원|사장님|사장\s?님|응대|친절|서비스로|불친절)",
    "대기·웨이팅": r"(웨이팅|대기|줄을\s?서|줄이\s?길|기다렸)",
    "동행인 반응": r"(남편|아내|친구|엄마|아빠|아이가|동생|일행|같이\s?간)",
    "냄새·향": r"(냄새|향이|향긋|향기)",
    "붐빔·손님": r"(손님이\s?(많|북적|가득)|북적|한산|자리가\s?(없|꽉))",
}


def text_paragraphs(body: str) -> list:
    """사진 자리·소제목·목록을 뺀 글 문단들"""
    out = []
    for p in re.split(r"\n\s*\n", body or ""):
        lines = [l.strip() for l in p.splitlines() if l.strip()]
        lines = [l for l in lines if not PHOTO_LINE.match(l) and not l.startswith(HEAD_PREFIX) and not l.startswith(("- ", "· "))]
        if lines:
            out.append(" ".join(lines))
    return out


def block_pattern(body: str) -> str:
    """본문 흐름을 P(사진)·T(글)·H(소제목) 글자로 — 사진→설명→사진→설명 같은 기계적 반복 찾기용"""
    seq = []
    for l in (body or "").splitlines():
        t = l.strip()
        if not t:
            continue
        k = "P" if PHOTO_LINE.match(t) else "H" if t.startswith("▶") else "T"
        if not seq or seq[-1] != k or k == "P":
            seq.append(k)
    return "".join(seq)


def _gram_sim(a: str, b: str, n: int = 3) -> float:
    a, b = re.sub(r"\s", "", a or ""), re.sub(r"\s", "", b or "")
    ga = {a[i:i + n] for i in range(max(len(a) - n + 1, 0))}
    gb = {b[i:i + n] for i in range(max(len(b) - n + 1, 0))}
    return len(ga & gb) / len(ga | gb) if ga and gb else 0.0


def opening_of(body: str, n: int = 2) -> str:
    return " ".join(split_sentences(body)[:n])


def closing_of(body: str, n: int = 2) -> str:
    s = [x for x in split_sentences(body) if not x.startswith("#")]
    return " ".join(s[-n:])


def recent_openings(bodies: list, limit: int = 8) -> tuple:
    """최근 글 본문들 → (도입 목록, 마무리 목록)"""
    bodies = [b for b in bodies if b and len(b) > 40][:limit]
    return [opening_of(b) for b in bodies], [closing_of(b) for b in bodies]


def naturalness_report(body: str, kw: str = "", recent_intros: list = None, recent_closings: list = None) -> dict:
    """AI 티 나는 패턴 → {"issues": [{"type", "detail", "sentences"}], "metrics": {...}}"""
    sents = split_sentences(body)
    paras = text_paragraphs(body)
    issues = []

    def add(t, detail, ss=()):
        issues.append({"type": t, "detail": detail, "sentences": list(ss)[:6]})

    plen = [len(p) for p in paras]
    cv = statistics.pstdev(plen) / statistics.mean(plen) if len(plen) >= 2 and statistics.mean(plen) else 1
    if len(plen) >= 6 and cv < 0.3:
        add("문단 길이 일정", f"글 문단 {len(plen)}개가 거의 같은 길이예요(변동 {cv:.2f}). 짧은 문단과 긴 문단을 섞어 주세요.")
    ends = [ending_of(s) for s in sents]
    run, runs = 1, []
    for i in range(1, len(ends)):
        run = run + 1 if ends[i] == ends[i - 1] and ends[i] != "기타" else 1
        if run == 3:
            runs.append(sents[i])
    if runs:
        add("같은 어미 반복", f"같은 어미가 3번 이상 연달아 나온 곳 {len(runs)}군데", runs)
    if len(ends) >= 8:
        top, cnt = max(((e, ends.count(e)) for e in set(ends)), key=lambda x: x[1])
        if cnt / len(ends) > 0.55 and top != "기타":
            add("어미 쏠림", f"문장의 {round(cnt * 100 / len(ends))}%가 '{top}'로 끝나요.")
    pat = block_pattern(body)
    pt = len(re.findall(r"PT", pat))
    n_photo = pat.count("P")
    if n_photo >= 4 and pt / n_photo >= 0.8:
        add("사진마다 설명", f"사진 {n_photo}장 중 {pt}장 바로 뒤에 설명 문단이 붙어 있어요. 사진 묶음·사진 없는 이야기 문단을 섞어 주세요.")
    restate = [s for s in sents if PHOTO_RESTATE.search(s)]
    if restate:
        add("사진 내용 되풀이", "사진에 이미 보이는 걸 다시 설명하는 문장", restate)
    if sents and STOCK_GREETING.search(sents[0]):
        add("뻔한 인사말", "첫 문장이 정형화된 인사로 시작해요.", [sents[0]])
    tail = [s for s in sents if not s.startswith("#")][-3:]
    stock_end = [s for s in tail if STOCK_CLOSING.search(s)]
    if stock_end:
        add("뻔한 마무리", "마무리가 정형화된 인사예요.", stock_end)
    if recent_intros and sents:
        mine = opening_of(body)
        sim = max((_gram_sim(mine, r) for r in recent_intros), default=0)
        if sim >= 0.35:
            add("최근 글과 비슷한 도입", f"최근 글 도입부와 {round(sim * 100)}% 비슷해요.", [mine])
    if recent_closings and sents:
        mine = closing_of(body)
        sim = max((_gram_sim(mine, r) for r in recent_closings), default=0)
        if sim >= 0.35:
            add("최근 글과 비슷한 마무리", f"최근 글 마무리와 {round(sim * 100)}% 비슷해요.", [mine])
    interj = [s for s in sents if EMPTY_INTERJ.search(s)]
    if len(interj) > max(3, len(sents) * 0.15):
        add("의미 없는 감탄·강조", f"'정말·진짜·완전' 같은 강조가 {len(interj)}문장에 있어요.", interj)
    ads = [s for s in sents if AD_WORDS.search(s)]
    if ads:
        add("광고성·과장 표현", "광고처럼 들리는 표현", ads)
    abstract = [s for s in sents if PRAISE.search(s) and not CONCRETE.search(s)]
    if len(abstract) >= 2:
        add("추상적인 칭찬", f"구체적인 감각 없이 '맛있었다·좋았다'로만 끝나는 문장 {len(abstract)}개", abstract)
    conj = [s for s in sents if CONJ_START.search(s)]
    if len(sents) >= 8 and len(conj) / len(sents) > 0.2:
        add("접속사 과다", f"문장의 {round(len(conj) * 100 / len(sents))}%가 '그리고·또한' 같은 접속사로 시작해요.", conj)
    emo = len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]|[ㅋㅎ]{2,}", re.sub(r"\[(📷|🖼️|✍️)[^\]]*\]", "", body or "")))
    n_chars = max(len(re.sub(r"\s", "", body or "")), 1)
    if emo * 1000 / n_chars > 8:
        add("이모티콘 과다", f"이모티콘·ㅋㅎ가 {emo}개예요(1,000자당 {round(emo * 1000 / n_chars, 1)}개). 꼭 필요한 곳만 남겨 주세요.")
    bold = len(re.findall(r"\*\*[^*]+\*\*", body or ""))
    if bold > 6:
        add("강조 과다", f"굵게 강조가 {bold}곳이에요. 핵심 정보 2~4곳만 남기면 눈에 더 잘 들어와요.")
    if kw:
        k = kw.replace(" ", "")
        kw_s = [s for s in sents if k in s.replace(" ", "")]
        if len(kw_s) > 7:
            add("키워드 억지 반복", f"메인 키워드가 {len(kw_s)}문장에 들어 있어요(권장 3~5).", kw_s[5:])
    return {"issues": issues, "metrics": {"sentences": len(sents), "paragraphs": len(paras), "para_cv": round(cv, 2),
                                          "photos": n_photo, "pattern": pat[:60]}}


def experience_risks(body: str, evidence: str) -> list:
    """근거 자료(메모·인터뷰·가게 정보·사진 분석)에 없는 '직원·대기·동행인·냄새·붐빔' 서술 → 발행 전 경고"""
    ev = evidence or ""
    out = []
    for label, pat in EXPERIENCE_RISK.items():
        if re.search(pat, ev):
            continue
        hits = [s for s in split_sentences(body) if re.search(pat, s) and "✍️" not in s]
        if hits:
            out.append({"type": label, "sentences": hits[:4]})
    return out


NUM_UNIT = re.compile(r"\d[\d,.]*\s?(?:만\s?원|천\s?원|원|g|kg|ml|L|cm|분|시간|시|개|명|인분|잔|접시|%|층|대)")


def _norm(s: str) -> str:
    return re.sub(r"[\s,]", "", s)


def preservation_check(before: str, after: str, must: dict = None) -> list:
    """편집 전에 있던 중요한 것이 편집 후 사라졌는지 → ["사진 a.jpg", "가격 12,000원", …]
    must = {"keywords": [...], "phrases": [...], "links": [...]} (체험단 필수 조건)"""
    must = must or {}
    lost = []
    after_n = _norm(after or "")
    for f in dict.fromkeys(PHOTO_FILE.findall(before or "")):
        if f.strip() and f.strip() not in (after or ""):
            lost.append(f"사진 {f.strip()}")
    for v in dict.fromkeys(NUM_UNIT.findall(before or "")):
        if _norm(v) not in after_n:
            lost.append(f"숫자 {v}")
    for c in dict.fromkeys(re.findall(r"\[\d+(?:,\s*\d+)*\]", before or "")):
        if c not in (after or ""):
            lost.append(f"출처 {c}")
    for label, key in (("필수 키워드", "keywords"), ("필수 문구", "phrases"), ("필수 링크", "links")):
        for x in must.get(key) or []:
            if x and _norm(x) in _norm(before or "") and _norm(x) not in after_n:
                lost.append(f"{label} {x}")
    return lost


# ════════════════════════════════════════════════════════════════
# 콘텐츠 품질 점수 (100점) — 발행 준비도와 별개
# ════════════════════════════════════════════════════════════════
QUALITY_WEIGHTS = [("style", "문체 일치", 20), ("experience", "실제 경험·관점", 20), ("natural", "자연스러움", 15),
                   ("photo", "사진-이야기 연결", 15), ("useful", "유용한 정보", 10), ("hook", "도입 흥미", 10),
                   ("no_ad", "광고·과장 적음", 5), ("unique", "차별화", 5)]
QUALITY_DISCLAIMER = ("콘텐츠 품질 점수는 규칙 검사와 AI 평가로 낸 추정치예요. 네이버 검색 순위나 조회수를 보장하지 않고, "
                      "최종 판단은 직접 읽어 보고 해 주세요.")
FIX_HINT = {
    "문단 길이 일정": "한 문장짜리 짧은 문단을 사이사이에 두세요.",
    "같은 어미 반복": "가운데 문장의 어미를 ~더라고요/~거든요/~네요 등으로 바꿔 보세요.",
    "어미 쏠림": "평소 말투 비율에 맞게 어미를 섞어 주세요.",
    "사진마다 설명": "비슷한 사진 2~3장을 묶고 설명은 한 문단으로 합치세요.",
    "사진 내용 되풀이": "사진에 보이는 것 대신 왜 시켰는지·먹어 보니 어땠는지를 쓰세요.",
    "뻔한 인사말": "이번 방문의 계기나 가장 인상적인 한 가지로 바로 시작하세요.",
    "뻔한 마무리": "이번 방문에서 실제로 느낀 한 줄로 끝내세요.",
    "최근 글과 비슷한 도입": "다른 관점(가격·의외의 점·방문 팁)으로 시작해 보세요.",
    "최근 글과 비슷한 마무리": "이번 글만의 한 줄 총평으로 바꿔 보세요.",
    "의미 없는 감탄·강조": "'정말·진짜'를 빼고 구체적인 감각(식감·간·양)으로 바꾸세요.",
    "광고성·과장 표현": "과장어를 빼고 사실(가격·양·맛의 기준)로 바꾸세요.",
    "추상적인 칭찬": "'맛있었어요' 대신 무엇이 어땠는지(바삭함, 간, 온도) 한 가지를 쓰세요.",
    "접속사 과다": "문장 첫 '그리고·또한'을 빼도 뜻이 통하면 빼세요.",
    "키워드 억지 반복": "키워드를 3~5번으로 줄이고 나머지는 대명사·메뉴 이름으로.",
    "이모티콘 과다": "이모티콘은 문단 끝 몇 곳에만.",
    "강조 과다": "가격·핵심 정보만 굵게 남기세요.",
    "근거 없는 경험": "메모·인터뷰에 없는 내용이면 지우거나 직접 확인한 뒤 내 말로 쓰세요.",
}


def _clamp(x):
    return max(0.0, min(1.0, x))


def _style_fit(body: str, profile: dict) -> tuple:
    from domain.style import text_stats
    ps = (profile or {}).get("stats") or {}
    if not ps.get("sentences"):
        return 0.6, "문체 프로필에 실측 숫자가 없어 중립 점수예요 (🧠 내 문체에서 내 글로 학습하면 정확해져요)"
    bs = text_stats([body])
    pe, be = ps.get("endings") or {}, bs.get("endings") or {}
    keys = set(pe) | set(be)
    dist = sum(abs(pe.get(k, 0) - be.get(k, 0)) for k in keys) / 200 if keys else 0.5
    ratio = (bs.get("avg_sentence") or 1) / max(ps.get("avg_sentence") or 1, 1)
    len_pen = min(abs(1 - ratio), 1)
    emo_pen = min(abs((bs.get("emoticon_per_1k") or 0) - (ps.get("emoticon_per_1k") or 0)) / 10, 1)
    score = _clamp(1 - 0.6 * dist - 0.3 * len_pen - 0.1 * emo_pen)
    return score, f"어미 분포 차이 {round(dist * 100)}% · 문장 길이 비율 {ratio:.2f}"


def _memo_coverage(body: str, evidence: str) -> float:
    toks = {w for w in re.findall(r"[가-힣]{2,}", evidence or "") if len(w) >= 2} - {"메모", "인터뷰", "가게", "정보", "없음", "사진"}
    if not toks:
        return 0.3
    b = body or ""
    return len([t for t in toks if t in b]) / len(toks)


def key_info(body: str, info: dict = None) -> dict:
    """모바일 '한눈에 보기' — 가격·영업시간·주차·위치를 본문·가게 정보에서 (없으면 빈칸, 지어내지 않음)"""
    info = info or {}
    lines = [l.strip() for l in (body or "").splitlines() if l.strip() and not PHOTO_LINE.match(l.strip())]
    find = lambda pat: next((l for l in lines if re.search(pat, l)), "")
    return {"가격": info.get("메뉴/가격") or find(r"\d[\d,]*\s?(만\s?)?원"),
            "영업시간": info.get("영업시간") or find(r"(영업|브레이크|라스트\s?오더|\d{1,2}:\d{2}\s?[~-])"),
            "주차": info.get("주차/웨이팅") or find(r"주차"),
            "위치": info.get("주소/가는 법") or find(r"(주소|출구|도보|역\s?\d번)")}


def rule_scores(post: dict, kw: str, ctx: dict) -> dict:
    """규칙으로 잰 0~1 점수와 근거 → {key: (score, note)}"""
    body = post.get("본문", "")
    nat = naturalness_report(body, kw, ctx.get("recent_intros"), ctx.get("recent_closings"))
    types = {i["type"] for i in nat["issues"]}
    risks = experience_risks(body, ctx.get("evidence", ""))
    out = {"style": _style_fit(body, ctx.get("profile"))}
    cov = _memo_coverage(body, ctx.get("memo", ""))
    out["experience"] = (_clamp(0.25 + 0.75 * cov - 0.2 * len(risks)),
                         f"메모·인터뷰 단어 반영 {round(cov * 100)}% · 근거 없는 경험 {len(risks)}종")
    out["natural"] = (_clamp(1 - 0.12 * len([t for t in types if t not in ("최근 글과 비슷한 도입", "최근 글과 비슷한 마무리")])),
                      f"자연스러움 문제 {len(nat['issues'])}개")
    usage = ctx.get("photo_usage")
    if usage is None or not ctx.get("photo_names"):
        out["photo"] = (0.7, "사진 없이 쓴 글 — 중립 점수")
    else:
        ok = not usage["missing"] and not usage["duplicate"]
        sc = 0.5 * ok + 0.25 * ("사진마다 설명" not in types) + 0.25 * ("사진 내용 되풀이" not in types)
        out["photo"] = (sc, f"빠진 사진 {len(usage['missing'])} · 중복 {len(usage['duplicate'])}")
    ki = key_info(body, ctx.get("info"))
    have = [k for k, v in ki.items() if v]
    out["useful"] = (len(have) / 4, "있는 정보: " + (", ".join(have) or "없음"))
    first = " ".join(split_sentences(body)[:2])
    hook = 0.4 * ("뻔한 인사말" not in types) + 0.3 * bool(CONCRETE.search(first) or re.search(r"\d", first)) + \
        0.3 * ("최근 글과 비슷한 도입" not in types)
    out["hook"] = (hook, "첫 두 문장 기준")
    n_ad = len(next((i["sentences"] for i in nat["issues"] if i["type"] == "광고성·과장 표현"), []))
    out["no_ad"] = (_clamp(1 - 0.3 * n_ad), f"과장 표현 {n_ad}문장")
    uniq = 0.5 * bool((post.get("차별화포인트") or "").strip()) + 0.5 * _clamp(cov * 1.5)
    out["unique"] = (uniq, "차별화 포인트·나만의 디테일")
    return out, nat, risks


QUALITY_PROMPT = """너는 깐깐한 블로그 편집장이야. [원고]를 아래 기준으로 평가한다. 후하게 주지 마라.
점수는 항목별 0~10 정수. 기준:
- style(문체 일치): [말투 가이드]와 어미·호흡·이모티콘 습관이 같으면 8+, 다른 사람 글 같으면 4-
- experience(실제 경험·관점): [근거 자료]에 있는 구체적 경험이 글의 중심이면 8+, 일반론·상위 글 요약 같으면 4-
- natural(자연스러움): 사람이 쓴 리듬이면 8+, 정형 패턴(사진마다 설명, 같은 어미, 뻔한 인사)이 보이면 5-
- photo(사진-이야기 연결): 사진이 이야기 흐름을 받쳐 주면 8+, 사진 나열·설명 반복이면 4-
- useful(유용한 정보): 가격·위치·시간·주차·추천 대상 등 독자가 바로 쓸 정보가 정확하면 8+
- hook(도입 흥미): 첫 2~3줄이 계속 읽고 싶게 만들면 8+, 정형 인사면 3-
- no_ad(광고·과장 적음): 과장·광고 문구가 없으면 9+
- unique(차별화): [상위 노출 글]에 없는 관점·디테일이 있으면 8+
감점할 때는 반드시 원고 속 문장을 그대로 인용하고 이유와 고칠 방향을 쓴다. 인용할 문장이 없으면 감점하지 마라.
JSON만: {"scores": {"style": 0, "experience": 0, "natural": 0, "photo": 0, "useful": 0, "hook": 0, "no_ad": 0, "unique": 0},
"issues": [{"category": "natural", "sentence": "원고 문장 그대로", "reason": "", "fix": ""}]}"""


def content_quality(post: dict, kw: str, ctx: dict, ai_fn=None) -> dict:
    """콘텐츠 품질 100점 = Σ 가중치 × 항목 점수
    항목 점수 = 규칙 점수와 AI 점수의 평균. 단 AI 점수는 규칙 점수 +0.2를 넘지 못해요(AI가 점수를 부풀리지 못하게).
    ai_fn(system, user) -> (text, meta)  · 없거나 실패하면 규칙만 쓰고 '규칙 기반'으로 표시"""
    rules, nat, risks = rule_scores(post, kw, ctx)
    ai_scores, ai_issues, ai_used = {}, [], False
    if ai_fn:
        try:
            from services.llm import extract_json
            user = (f"[말투 가이드]\n{ctx.get('style', '')[:1500]}\n\n[근거 자료]\n{ctx.get('evidence', '')[:2500]}\n\n"
                    f"[상위 노출 글]\n" + "\n".join(f"- {c.get('title', '')}" for c in (ctx.get("competitors") or [])[:8]) +
                    f"\n\n[원고]\n{post.get('본문', '')}")
            raw, _ = ai_fn(QUALITY_PROMPT, user)
            got = extract_json(raw, "object") or {}
            for k, _, _ in QUALITY_WEIGHTS:
                v = (got.get("scores") or {}).get(k)
                if isinstance(v, (int, float)):
                    ai_scores[k] = _clamp(float(v) / 10)
            body = post.get("본문", "")
            for it in got.get("issues") or []:
                sent = str(it.get("sentence", "")).strip()
                if sent and sent[:20] in body:            # 원고에 실제로 있는 문장만 (지어낸 지적 제외)
                    ai_issues.append({"category": it.get("category", ""), "sentence": sent, "reason": str(it.get("reason", "")),
                                      "fix": str(it.get("fix", "")), "by": "AI"})
            ai_used = bool(ai_scores)
        except Exception:
            ai_used = False
    items, total = [], 0.0
    for k, label, w in QUALITY_WEIGHTS:
        r, note = rules[k]
        if k in ai_scores:
            a = min(ai_scores[k], r + 0.2)
            sc = (r + a) / 2
        else:
            sc = r
        pts = round(w * sc, 1)
        total += pts
        items.append({"key": k, "label": label, "weight": w, "points": pts, "rule": round(r, 2),
                      "ai": round(ai_scores[k], 2) if k in ai_scores else None, "note": note})
    deductions = []
    for i in nat["issues"]:
        for sent in (i["sentences"] or [""])[:3]:
            deductions.append({"category": i["type"], "sentence": sent, "reason": i["detail"],
                               "fix": FIX_HINT.get(i["type"], ""), "by": "규칙"})
    for r_ in risks:
        for sent in r_["sentences"][:2]:
            deductions.append({"category": "근거 없는 경험", "sentence": sent,
                               "reason": f"메모·인터뷰·가게 정보에 없는 {r_['type']} 이야기예요.", "fix": FIX_HINT["근거 없는 경험"],
                               "by": "규칙"})
    deductions += ai_issues
    return {"total": round(total), "items": items, "deductions": deductions[:25], "ai_used": ai_used,
            "risks": risks, "disclaimer": QUALITY_DISCLAIMER}


def publish_warnings(post: dict, ctx: dict) -> list:
    """발행 전 경고 (점수와 별개): 근거 없는 경험 · 확인 안 된 중요한 사실 · 확인 후보 · 채울 빈칸"""
    out = []
    for r_ in experience_risks(post.get("본문", ""), ctx.get("evidence", "")):
        out.append(f"근거 없는 {r_['type']} 서술: “{r_['sentences'][0][:60]}”")
    blanks = re.findall(r"\[✍️[^\]]*\]", post.get("본문", ""))
    if blanks:
        out.append(f"직접 채울 빈칸 {len(blanks)}곳이 남아 있어요.")
    for l in ctx.get("fact_blockers") or []:
        out.append(f"확인 안 된 가격·날짜: “{l[:60]}”")
    if post.get("확인후보") and post["확인후보"].strip() not in ("없음", "- 없음"):
        out.append("확인 후보(본문에 안 넣은 감상)가 있어요. 실제로 그랬다면 직접 넣어 주세요.")
    return out
