"""
domain/learning.py — 수정 이력 학습 (v3.0)
AI가 처음 쓴 원고와 내가 고친 최종본을 문장 단위로 비교해 기록하고,
'서로 다른 글 2편 이상에서 반복된' 수정만 규칙 후보로 올려요. 승인한 규칙만 다음 원고의 말투 가이드에 들어가요.
- 모델을 다시 학습(fine-tuning)하지 않아요. 프롬프트에 규칙 문장을 넣을 뿐이에요.
- 가게 이름·메뉴·지명처럼 그 글에만 있는 단어, 숫자가 든 단어는 규칙으로 만들지 않아요.
"""
import difflib
import re
import statistics
from datetime import datetime

from domain.quality import AD_WORDS, CONJ_START, EMPTY_INTERJ, STOCK_CLOSING, STOCK_GREETING, text_paragraphs
from domain.style import ending_of, split_sentences

MAX_HISTORY = 30
MIN_POSTS = 2                       # 서로 다른 글 몇 편에서 반복돼야 규칙 후보가 되는지
EMOJI = re.compile(r"[\U0001F300-\U0001FAFF☀-➿]|[ㅋㅎ]{2,}|\^\^|:\)")
PARTICLE = re.compile(r"(은|는|이|가|을|를|에|에서|으로|로|와|과|도|만|의|요|까지|부터)$")


def _content_sentences(text: str) -> list:
    return [s for s in split_sentences(text or "") if not s.startswith(("[📷", "[🖼", "#"))]


def _words(s: str) -> list:
    return [w for w in re.findall(r"[가-힣A-Za-z~]+", s or "") if len(w) >= 2]


def sentence_diff(original: str, final: str) -> list:
    """[{op: replace|delete|insert, before: [..], after: [..]}] — 바뀐 곳만"""
    a, b = _content_sentences(original), _content_sentences(final)
    ops = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            ops.append({"op": tag, "before": a[i1:i2], "after": b[j1:j2]})
    return ops


def _stem(w: str) -> str:
    return PARTICLE.sub("", w) if len(w) > 2 else w


def _expr_changes(ops: list) -> tuple:
    """바뀐 문장 쌍에서 지운 표현·넣은 표현 (어절 단위)"""
    deleted, added = [], []
    for op in ops:
        bw = [w for s in op["before"] for w in _words(s)]
        aw = [w for s in op["after"] for w in _words(s)]
        bs, as_ = {_stem(w) for w in bw}, {_stem(w) for w in aw}
        deleted += [w for w in dict.fromkeys(bw) if _stem(w) not in as_]
        added += [w for w in dict.fromkeys(aw) if _stem(w) not in bs]
    return deleted[:60], added[:60]


def _structure(text: str) -> dict:
    sents = _content_sentences(text)
    paras = text_paragraphs(text)
    plen = [len(p) for p in paras] or [0]
    return {"sentences": len(sents), "paragraphs": len(paras),
            "avg_sentence": round(statistics.mean([len(s) for s in sents]), 1) if sents else 0,
            "avg_paragraph": round(statistics.mean(plen), 1), "chars": len(re.sub(r"\s", "", text or "")),
            "emoji": len(EMOJI.findall(text or "")), "exclaim": (text or "").count("!")}


def signals(rec: dict) -> set:
    """기록 1건에서 '어떤 종류의 수정을 했는지' 신호들 — 이 신호가 여러 글에서 반복되면 규칙 후보"""
    out = set()
    ai, fin = rec.get("ai", ""), rec.get("final", "")
    banned = set(_words(rec.get("kw", ""))) | {_stem(w) for w in _words(rec.get("kw", ""))}
    for op in rec.get("changes", []):
        if op["op"] == "replace" and len(op["before"]) == len(op["after"]):
            for x, y in zip(op["before"], op["after"]):
                ex, ey = ending_of(x), ending_of(y)
                if ex != ey and "기타" not in (ex, ey):
                    out.add(f"ending:{ex}>{ey}")
        if op["op"] == "delete":
            for s in op["before"]:
                if EMPTY_INTERJ.search(s):
                    out.add("drop:interjection_sentence")
                if AD_WORDS.search(s):
                    out.add("drop:hype_sentence")
    for w in rec.get("deleted", []):
        if not re.search(r"\d", w) and w not in banned and _stem(w) not in banned:
            if AD_WORDS.search(w) or EMPTY_INTERJ.search(w) or CONJ_START.search(w):
                out.add(f"del:{_stem(w)}")
            elif len(w) <= 6:
                out.add(f"delw:{_stem(w)}")
    for w in rec.get("added", []):
        if not re.search(r"\d", w) and w not in banned and _stem(w) not in banned and len(w) <= 6:
            out.add(f"add:{_stem(w)}")
    sa, sf = rec.get("structure_ai", {}), rec.get("structure_final", {})
    pairs = [(x, y) for op in rec.get("changes", []) if op["op"] == "replace" and len(op["before"]) == len(op["after"])
             for x, y in zip(op["before"], op["after"])]
    if len(pairs) >= 3:                           # 문장 길이는 '고쳐 쓴 문장 쌍'끼리만 비교 (지운 문장에 휘둘리지 않게)
        r = statistics.mean(len(y) for _, y in pairs) / max(statistics.mean(len(x) for x, _ in pairs), 1)
        if r < 0.85:
            out.add("shape:shorter_sentences")
        elif r > 1.18:
            out.add("shape:longer_sentences")
    keep_ratio = (sf.get("chars") or 0) / max(sa.get("chars") or 1, 1)
    if keep_ratio > 0.8 and sa.get("paragraphs") and sf.get("paragraphs"):     # 분량이 비슷할 때만 문단 나누기 판단
        r = sf["paragraphs"] / sa["paragraphs"]
        if r >= 1.3:
            out.add("shape:shorter_paragraphs")
        elif r <= 0.75:
            out.add("shape:longer_paragraphs")
    if sa.get("chars") and sf.get("chars"):
        r = sf["chars"] / sa["chars"]
        if r < 0.85:
            out.add("shape:cut_length")
    if sa.get("emoji", 0) > sf.get("emoji", 0) + 1:
        out.add("shape:fewer_emoji")
    if sa.get("exclaim", 0) > sf.get("exclaim", 0) + 1:
        out.add("shape:fewer_exclaim")
    a1, f1 = _content_sentences(ai)[:1], _content_sentences(fin)[:1]
    if a1 and f1 and STOCK_GREETING.search(a1[0]) and not STOCK_GREETING.search(f1[0]):
        out.add("shape:no_stock_greeting")
    al, fl = " ".join(_content_sentences(ai)[-2:]), " ".join(_content_sentences(fin)[-2:])
    if STOCK_CLOSING.search(al) and not STOCK_CLOSING.search(fl):
        out.add("shape:no_stock_closing")
    if rec.get("title_ai") and rec.get("title_final") and rec["title_ai"] != rec["title_final"]:
        ta, tf = rec["title_ai"], rec["title_final"]
        if len(tf) < len(ta) - 4:
            out.add("title:shorter")
        if ("|" in ta or "," in ta) and not ("|" in tf or "," in tf):
            out.add("title:no_separator")
    return out


SHAPE_TEXT = {
    "drop:interjection_sentence": "감탄사·강조만 있는 문장은 지우는 편이에요.",
    "drop:hype_sentence": "광고처럼 들리는 칭찬 문장은 지우는 편이에요.",
    "shape:shorter_sentences": "AI 초안보다 문장을 짧게 끊어 써요.",
    "shape:longer_sentences": "짧은 문장을 이어서 조금 길게 쓰는 편이에요.",
    "shape:shorter_paragraphs": "문단을 더 잘게 나눠요.",
    "shape:longer_paragraphs": "짧은 문단을 합쳐 조금 긴 문단으로 써요.",
    "shape:cut_length": "초안의 군더더기를 덜어 전체 분량을 줄이는 편이에요.",
    "shape:fewer_emoji": "이모티콘·ㅋㅋ를 덜 써요.",
    "shape:fewer_exclaim": "느낌표를 덜 써요.",
    "shape:no_stock_greeting": "정형화된 인사로 시작하지 않고 바로 본론으로 들어가요.",
    "shape:no_stock_closing": "정형화된 마무리 인사를 쓰지 않아요.",
    "title:shorter": "제목은 초안보다 짧고 간결하게 써요.",
    "title:no_separator": "제목에 구분 기호(|, 쉼표)로 키워드를 나열하지 않아요.",
}


def signal_text(sig: str) -> str:
    if sig in SHAPE_TEXT:
        return SHAPE_TEXT[sig]
    kind, _, val = sig.partition(":")
    if kind == "ending":
        a, b = val.split(">")
        return f"'{a}' 어미를 '{b}'로 바꾸는 경우가 많아요."
    if kind in ("del", "delw"):
        return f"'{val}' 같은 표현은 지우는 편이에요."
    if kind == "add":
        return f"'{val}' 같은 표현을 자주 덧붙여요."
    return sig


def new_edit_record(kw: str, ai_text: str, final_text: str, title_ai: str = "", title_final: str = "",
                    source: str = "앱에서 수정", post_id: str = "") -> dict:
    ops = sentence_diff(ai_text, final_text)
    deleted, added = _expr_changes(ops)
    fin_s = _content_sentences(final_text)
    return {"id": datetime.now().strftime("%Y%m%d%H%M%S%f"), "date": datetime.now().strftime("%Y-%m-%d"),
            "kw": kw, "source": source, "post_id": post_id, "ai": ai_text, "final": final_text,
            "changes": ops[:60], "deleted": deleted, "added": added,
            "structure_ai": _structure(ai_text), "structure_final": _structure(final_text),
            "title_ai": title_ai, "title_final": title_final, "intro_final": " ".join(fin_s[:2])}


def change_ratio(rec: dict) -> float:
    return 1 - difflib.SequenceMatcher(None, rec.get("ai", ""), rec.get("final", ""), autojunk=False).ratio()


def add_history(history: list, rec: dict) -> list:
    """같은 글(post_id 또는 키워드+AI 원고)의 이전 기록은 새 기록으로 바꿔요. 최근 30건까지"""
    key = rec.get("post_id") or (rec["kw"], rec["ai"][:200])
    keep = [h for h in history if (h.get("post_id") or (h.get("kw"), h.get("ai", "")[:200])) != key]
    return ([rec] + keep)[:MAX_HISTORY]


def mine_rules(history: list, min_posts: int = MIN_POSTS) -> list:
    """반복되는 수정만 → [{signal, rule, evidence(글 수), examples(키워드)}]  ('add:'는 3편 이상)"""
    seen = {}
    for h in history:
        if change_ratio(h) < 0.03:
            continue
        for s in signals(h):
            seen.setdefault(s, set()).add(h.get("post_id") or h.get("kw") or h["id"])
    out = []
    for s, posts in seen.items():
        need = min_posts + 1 if s.startswith(("add:", "delw:")) else min_posts
        if len(posts) >= need:
            out.append({"signal": s, "rule": signal_text(s), "evidence": len(posts), "examples": sorted(posts)[:4]})
    return sorted(out, key=lambda r: -r["evidence"])


def merge_rules(rules: list, candidates: list) -> list:
    """기존 규칙 목록에 후보 합치기 — 승인·거절한 규칙의 상태는 유지(거절한 건 다시 올리지 않음), 근거 수만 갱신"""
    rules = [dict(r) for r in (rules or [])]
    by = {r.get("signal") or r["rule"]: r for r in rules}
    today = datetime.now().strftime("%Y-%m-%d")
    for c in candidates:
        r = by.get(c["signal"])
        if r:
            r["evidence"] = c["evidence"]
        else:
            rules.append({"signal": c["signal"], "rule": c["rule"], "evidence": c["evidence"], "status": "pending",
                          "created": today})
    return rules
