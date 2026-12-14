"""
domain/style.py — 개인화 문체 프로필 (v3.0)
- 14개 항목으로 나눈 '구조화된 문체 프로필' + 실제 글에서 잰 숫자(종결어미 분포·문장/문단 길이·이모티콘 빈도)
- 근거 글: 내 블로그 RSS(제목·요약) + 사용자가 붙여넣은 본문 (정상적으로 접근 가능한 것만)
- 과거 글의 고유 문장·에피소드·가게 이름은 규칙에 남기지 않아요 (sanitize_rule)
- 수정 이력에서 승인한 규칙(learned_rules)을 함께 프롬프트에 넣어요
- 예전 프로필({"style_guide": "…"})도 그대로 읽어요 (하위 호환)
"""
import re
from collections import Counter
from datetime import datetime

STYLE_FIELDS = [
    ("endings", "문장 종결"), ("rhythm", "문장·문단 길이"), ("intro", "도입부"), ("address", "독자에게 말 걸기"),
    ("interjection", "감탄사·이모티콘"), ("taste", "맛 표현"), ("opinion", "개인 평가·취향"), ("humor", "유머·위트"),
    ("downside", "아쉬운 점 표현"), ("photo_link", "사진 전후 연결"), ("menu_price", "메뉴·가격 표기"),
    ("closing", "마무리"), ("avoid", "자주 피하는 표현"), ("flow", "방문 후기 이야기 흐름"),
]
FIELD_LABEL = dict(STYLE_FIELDS)

# 프로필이 없을 때 쓰는 기본 문체 (추상 규칙만 · 예문 없음)
DEFAULT_FIELDS = {
    "endings": "친근한 해요체. ~했어요 · ~더라고요 · ~거든요 · ~네요를 섞어 같은 어미가 3번 연속되지 않게.",
    "rhythm": "한 문단 1~3문장. 정보 문단은 짧게, 감상 문단은 조금 길게 — 문단 길이가 일정하지 않게.",
    "intro": "인사말로 시작하지 않고, 이번 방문의 계기나 가장 인상적인 장면 한 가지로 바로 들어간다.",
    "address": "가끔 독자에게 짧게 묻거나 권한다(글 전체 1~2번).",
    "interjection": "가벼운 :) 나 ! 는 가끔, ㅎㅎ 는 글 전체 1~2번. 의미 없는 감탄사는 쓰지 않는다.",
    "taste": "식감·온도·간·양처럼 구체적인 감각과 비교로. '맛있다'만으로 끝내지 않는다.",
    "opinion": "좋은 점과 별로인 점을 내 기준으로 솔직하게. 단정 대신 '제 입맛엔'처럼 기준을 밝힌다.",
    "humor": "그 글의 음식·상황에서 나온 가벼운 한마디를 드물게.",
    "downside": "아쉬운 점은 돌려 말하지 않고 짧게, 대신 누구에게는 괜찮을지 덧붙인다.",
    "photo_link": "사진마다 설명을 붙이지 않는다. 사진이 보여주는 건 반복하지 않고, 사진에 없는 맥락(왜 시켰는지, 먹어보니)을 쓴다.",
    "menu_price": "메뉴 이름과 가격을 먼저 한 줄로, 그 아래에 설명.",
    "closing": "짧게, 이번 방문에서 실제로 느낀 한 가지로 끝낸다. 매번 같은 인사로 끝내지 않는다.",
    "avoid": "광고 같은 칭찬, 번역투, '포스팅', '알아보겠습니다', 과장된 미사여구.",
    "flow": "고정된 순서(외관→내부→메뉴판→음식→총평) 대신 그 방문의 핵심 소재를 중심으로 이야기를 짠다.",
}

ENDING_PATTERNS = [   # 먼저 맞는 것으로 (긴 어미부터)
    ("~더라고요", r"더라고요"), ("~거든요", r"거든요"), ("~네요", r"네요"), ("~답니다", r"답니다"),
    ("~습니다", r"습니다|[^답]니다"), ("~었어요", r"었어요|았어요|였어요|했어요"), ("~해요", r"해요"),
    ("~죠", r"[죠조]"), ("~어요/아요", r"[어아여예에]요|이에요"), ("~요(기타)", r"요"),
    ("~다(반말)", r"다"), ("~음", r"[음함됨]"),
]
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF☀-➿]")


def split_sentences(text: str) -> list:
    text = re.sub(r"\[(?:📷|🖼️|✍️)[^\]]*\]", " ", text or "")
    parts = re.split(r"(?<=[.!?~])\s+|(?<=요)\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) >= 4]


def ending_of(sentence: str) -> str:
    s = re.sub(r"[\s.!?~:)ㅎㅋ^♡❤️😊🙂😋\U0001F300-\U0001FAFF]+$", "", sentence)
    for label, pat in ENDING_PATTERNS:
        if re.search(f"(?:{pat})$", s):
            return label
    return "기타"


def text_stats(texts: list) -> dict:
    """실제 글에서 잰 숫자 — 종결어미 분포, 문장·문단 길이, 이모티콘·느낌표·질문 빈도(1,000자당)"""
    sents, paras, chars = [], [], 0
    for t in texts or []:
        t = t or ""
        chars += len(re.sub(r"\s", "", t))
        sents += split_sentences(t)
        paras += [p for p in re.split(r"\n\s*\n|\n", t) if len(p.strip()) >= 4]
    if not sents:
        return {}
    endings = Counter(ending_of(s) for s in sents)
    total = sum(endings.values())
    per_k = lambda n: round(n * 1000 / max(chars, 1), 1)
    joined = "\n".join(texts)
    slen = [len(s) for s in sents]
    plen = [len(p.strip()) for p in paras] or [0]
    return {
        "sentences": len(sents), "chars": chars,
        "endings": {k: round(v * 100 / total) for k, v in endings.most_common(6)},
        "avg_sentence": round(sum(slen) / len(slen)), "avg_paragraph": round(sum(plen) / len(plen)),
        "short_para_ratio": round(sum(1 for p in plen if p <= 40) * 100 / len(plen)),
        "emoticon_per_1k": per_k(len(re.findall(r":\)|:D|\^\^|ㅎㅎ|ㅋㅋ", joined)) + len(EMOJI_RE.findall(joined))),
        "exclaim_per_1k": per_k(joined.count("!")), "question_per_1k": per_k(joined.count("?")),
    }


def stats_summary(st_: dict) -> str:
    if not st_:
        return ""
    ends = ", ".join(f"{k} {v}%" for k, v in st_.get("endings", {}).items())
    return (f"실측(문장 {st_['sentences']}개): 종결어미 {ends} · 평균 문장 {st_['avg_sentence']}자 · "
            f"평균 문단 {st_['avg_paragraph']}자(40자 이하 짧은 문단 {st_['short_para_ratio']}%) · "
            f"이모티콘 1,000자당 {st_['emoticon_per_1k']}회 · 느낌표 {st_['exclaim_per_1k']}회 · 질문 {st_['question_per_1k']}회")


def proper_tokens(samples: list) -> set:
    """과거 글의 가게 이름·지명처럼 규칙에 남으면 안 되는 고유 단어 후보 (제목에 나온 2글자 이상 명사 덩어리)"""
    toks = set()
    for s in samples or []:
        for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", s.get("title", "")):
            if not re.fullmatch(r"(후기|맛집|추천|방문|솔직|리뷰|카페|메뉴|가격|위치|주차|웨이팅|내돈내산|정리)", w):
                toks.add(w)
    return toks


def sanitize_rule(text: str, banned: set) -> str:
    """규칙에서 따옴표 예문·고유명사 지우기 → 과거 글 문장·가게 이름이 새 원고로 새지 않게"""
    t = re.sub(r"[\"“”'‘’「」『』][^\"“”'‘’「」『』]{2,40}[\"“”'‘’「」『』]", "", text or "")
    for w in sorted(banned, key=len, reverse=True):
        if len(w) >= 2:
            t = t.replace(w, "")
    t = re.sub(r"\(?\s*(예|예시|ex|e\.g)\s*[:)\.]\s*[^.。\n]*", "", t, flags=re.I)    # '예: …' 꼬리 통째로
    t = re.sub(r"\(\s*\)", "", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ,·:;")


def default_profile() -> dict:
    return {"version": 3, "fields": dict(DEFAULT_FIELDS), "stats": {}, "learned_rules": [], "source": "기본 문체",
            "updated": ""}


def normalize_profile(prof: dict) -> dict:
    """예전 프로필(style_guide 문자열)도 v3 형태로 읽기"""
    prof = dict(prof or {})
    if prof.get("version") == 3 and isinstance(prof.get("fields"), dict):
        prof.setdefault("learned_rules", [])
        prof.setdefault("stats", {})
        return prof
    base = default_profile()
    if prof.get("style_guide"):
        base["fields"]["legacy"] = prof["style_guide"]
        base["source"] = f"{prof.get('blog_id', '')} 예전 말투 규칙"
    for k in ("blog_id", "blog_name", "n_posts", "updated"):
        if k in prof:
            base[k] = prof[k]
    return base


def approved_rules(prof: dict) -> list:
    return [r["rule"] for r in (prof.get("learned_rules") or []) if r.get("status") == "approved"]


def style_prompt(prof: dict) -> str:
    """프롬프트에 넣을 [말투 가이드] — 항목별 규칙 + 실측 숫자 + 내가 승인한 수정 규칙"""
    prof = normalize_profile(prof)
    fields = prof.get("fields", {})
    lines = [f"- {FIELD_LABEL.get(k, '예전 규칙')}: {v}" for k, v in
             [(k, fields.get(k)) for k, _ in STYLE_FIELDS] + [("legacy", fields.get("legacy"))] if v]
    if prof.get("stats"):
        lines.append("- " + stats_summary(prof["stats"]) + " → 이 분포와 호흡을 비슷하게 맞춘다.")
    rules = approved_rules(prof)
    if rules:
        lines.append("[내가 직접 고치면서 반복해 온 습관 — 꼭 따를 것]")
        lines += [f"- {r}" for r in rules]
    lines.append("※ 위 규칙의 말투·호흡만 따르고, 과거 글의 문장·에피소드·가게 이름은 절대 가져오지 마라.")
    return "\n".join(lines)


def build_profile_v3(ask_fn, samples: list) -> dict:
    """samples = [{"title", "text"}] (RSS 요약 + 붙여넣은 본문) → v3 프로필
    ask_fn(system, user) -> (text, meta)  (domain.writer.ask를 감싼 함수)"""
    from domain.prompts import STYLE_PROFILE_V3_PROMPT
    from services.llm import extract_json
    texts = [s.get("text", "") for s in samples if s.get("text")]
    stats = text_stats(texts)
    listing = "\n\n".join(f"[글 {i}] {s.get('title', '')}\n{s.get('text', '')[:1500]}" for i, s in enumerate(samples[:20], 1))
    raw, _ = ask_fn(STYLE_PROFILE_V3_PROMPT, f"[실측 숫자]\n{stats_summary(stats)}\n\n[최근 글]\n{listing}")
    got = extract_json(raw, "object") or {}
    banned = proper_tokens(samples)
    fields = {}
    for k, _ in STYLE_FIELDS:
        v = got.get(k)
        if isinstance(v, list):
            v = " · ".join(str(x) for x in v)
        v = sanitize_rule(str(v or ""), banned)
        fields[k] = v if len(v) >= 6 else DEFAULT_FIELDS[k]
    return {"version": 3, "fields": fields, "stats": stats, "learned_rules": [],
            "source": f"최근 글 {len(samples)}편 분석", "n_posts": len(samples),
            "updated": f"{datetime.now():%Y-%m-%d %H:%M}"}


def pasted_samples(text: str) -> list:
    """붙여넣은 본문 여러 편을 '---' 줄로 나눠 샘플로"""
    parts = [p.strip() for p in re.split(r"\n-{3,}\n", text or "") if len(p.strip()) >= 80]
    return [{"title": p.splitlines()[0][:40], "text": p} for p in parts]
