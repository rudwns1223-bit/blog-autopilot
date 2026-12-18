"""
domain/writer.py — AI를 부르는 작업 흐름 (원고 생성 · 검수 · 제목 · 체험단 · 섹션 사진 · 팩트체크)
모든 함수는 첫 인자로 cfg(Settings)를 받아요. 전역 변수에 기대지 않아서 테스트·재사용이 쉬워요.
"""
import re

import streamlit as st

from config import Settings
from domain.analyzer import copied_from_sample
from domain.parser import parse_post
from domain.prompts import (HUMANIZE_PROMPT, POLISH_PROMPT, QUESTION_PROMPT, RECEIPT_PROMPT, RESTORE_PROMPT,
                            SECTION_IMG_PROMPT, SEED_SYSTEM,
                            SPONSOR_PROMPT, STYLE_PROFILE_PROMPT, TITLE_PROMPT, VERIFY_PROMPT, seed_prompt)
from domain.factcheck import guard_ai, info_type, match_line
from services.llm import call_llm, extract_json, strip_think
from services.naver_api import verify_snippets


def _toast(msg: str):
    try:
        st.toast(msg)
    except Exception:
        pass


def ask(cfg: Settings, system: str, user: str, temperature: float = 0.5, max_tokens: int = 6000,
        images: list = None, search: bool = False, timeout: int = None, json_mode: bool = False) -> tuple:
    """사이드바 설정(cfg)으로 AI 1회 호출 → (text, meta)"""
    return call_llm(cfg.provider, cfg.model, cfg.ai_key, system, user, temperature=temperature,
                    max_tokens=max_tokens, images=images if cfg.can_see_photos else None,
                    search=search and cfg.provider == "Gemini", fallback=cfg.gemini_fallback, notify=_toast,
                    timeout=timeout, json_mode=json_mode)


def write_post(cfg: Settings, user_prompt: str, system: str, kw: str, temperature: float = 0.5,
               images=None, search: bool = False) -> dict:
    """원고 1회 생성 (무료 한도 절약: 자동 재호출 없음, 제목이 모자랄 때만 보충)"""
    raw, meta = ask(cfg, system, user_prompt, temperature=temperature, max_tokens=8000, images=images, search=search)
    post = parse_post(raw)
    post["_meta"] = meta
    return ensure_titles(cfg, post, kw)


def ensure_titles(cfg: Settings, post: dict, kw: str) -> dict:
    if len(post.get("제목목록", [])) >= 3:
        return post
    raw, _ = ask(cfg, TITLE_PROMPT, f"메인 키워드: {kw}\n본문 앞부분:\n{post['본문'][:800]}",
                 temperature=0.6, max_tokens=1500)
    titles = [re.sub(r"^[\s\-\d.)•*]+", "", t).strip() for t in strip_think(raw).splitlines()]
    post["제목목록"] = (post.get("제목목록", []) + [t for t in titles if len(t) > 5])[:5]
    return post


def _draft_text(post: dict) -> str:
    draft = "\n".join(f"==={k}===\n{post.get(k, '')}" for k in ("제목", "본문", "해시태그", "요약카드")
                      if post.get(k) or k in ("제목", "본문"))
    if not post.get("제목") and post.get("제목목록"):
        draft = draft.replace("===제목===\n", "===제목===\n" + "\n".join(post["제목목록"]), 1)
    return draft


def polish_post(cfg: Settings, post: dict, evidence: str, kw: str, images=None, mode: str = "info",
                style: str = "", must: dict = None, recent_intros: list = None, recent_closings: list = None,
                extra_issues: list = None) -> dict:
    """원고 다듬기
    mode="review": 휴머나이징 편집(자연스러움 검사 결과를 짚어서 고침) · mode="info": 사실 검수 중심(기존 방식)
    편집 뒤 사진 파일명·숫자·출처·체험단 필수 조건이 빠졌으면 1번 되살리기를 시도하고, 그래도 빠지면 원래 본문을 지켜요."""
    from domain.quality import naturalness_report, preservation_check
    copied = copied_from_sample(post.get("본문", ""))
    copy_note = ("\n\n[예전 글과 똑같은 문장 — 뜻은 살리되 반드시 새 표현으로 바꿀 것. 근거 없는 경험이면 지울 것]\n" +
                 "\n".join(f"- {c}" for c in copied)) if copied else ""
    before = naturalness_report(post.get("본문", ""), kw, recent_intros, recent_closings)
    if mode == "review":
        issues = "\n".join(f"- {i['type']}: {i['detail']}" + "".join(f"\n    · {x}" for x in i["sentences"][:4])
                           for i in before["issues"]) or "- (자동 검사로 찾은 문제 없음 — 전체 흐름만 다듬기)"
        if extra_issues:
            issues += "\n" + "\n".join(f"- {x}" for x in extra_issues[:12])
        must_txt = ", ".join((must or {}).get("keywords", []) + (must or {}).get("phrases", []) + (must or {}).get("links", []))
        user = (f"[말투 가이드]\n{style or '(기본: 친근한 해요체)'}\n\n[검출된 문제]\n{issues}\n\n"
                f"[근거 자료]\n{evidence.strip() or '(없음)'}\n\n[체험단 필수 조건]\n{must_txt or '(없음)'}\n\n"
                f"[원고]\n{_draft_text(post)}{copy_note}")
        system = HUMANIZE_PROMPT
    else:
        user = f"[근거 자료]\n{evidence.strip() or '(없음)'}\n\n[원고]\n{_draft_text(post)}{copy_note}"
        system = POLISH_PROMPT
    raw, meta = ask(cfg, system, user, temperature=0.4 if mode == "review" else 0.3, max_tokens=8000, images=images)
    new = parse_post(raw)
    lost = preservation_check(post.get("본문", ""), new.get("본문", ""), must) if new.get("본문") else ["본문 전체"]
    restored = False
    if lost and new.get("본문"):
        try:
            raw2, _ = ask(cfg, RESTORE_PROMPT, "[빠진 항목]\n" + "\n".join(f"- {x}" for x in lost) +
                          f"\n\n[원본]\n{_draft_text(post)}\n\n[편집본]\n{raw}", temperature=0.1, max_tokens=8000)
            fixed = parse_post(raw2)
            lost2 = preservation_check(post.get("본문", ""), fixed.get("본문", ""), must) if fixed.get("본문") else lost
            if len(lost2) < len(lost):
                new, lost, restored = fixed, lost2, True
        except Exception:
            pass
    if lost:                      # 그래도 빠지면 편집본 대신 원래 본문을 지켜요 (제목·태그만 반영)
        new["본문"] = post.get("본문", "")
    for k in ("참고자료", "차별화포인트", "이미지기획", "요약카드", "확인후보", "기획메모"):
        new[k] = new.get(k) or post.get(k, "")
    new["_meta"] = post.get("_meta", {})
    for k in ("_ai_original", "_versions", "_pipeline", "_photo_plan"):
        if k in post:
            new[k] = post[k]
    after = naturalness_report(new.get("본문", ""), kw, recent_intros, recent_closings)
    new["_edit_report"] = {"mode": mode, "issues_before": len(before["issues"]), "issues_after": len(after["issues"]),
                           "lost": lost, "restored": restored, "kept_original": bool(lost),
                           "calls": 2 if restored or lost else 1, "usage": meta.get("usage", {})}
    return ensure_titles(cfg, new, kw)


def suggest_seeds(cfg: Settings, month: int, category: str, region: str = "") -> list:
    """시즌 시드 키워드 12개 추천"""
    txt, _ = ask(cfg, SEED_SYSTEM, seed_prompt(month, category, region), temperature=0.6, max_tokens=1500)
    return [s.strip(" .#\n") for s in re.split(r"[,\n]", strip_think(txt)) if s.strip(" .#\n")][:15]


def interview_questions(cfg: Settings, kw: str, post_type: str, memo: str, competitors: list) -> list:
    comp_titles = "\n".join(f"- {c['title']} — {c.get('desc', '')[:80]}" for c in competitors[:10]) or "- (없음)"
    txt, _ = ask(cfg, QUESTION_PROMPT,
                 f"키워드: {kw}\n글 유형: {post_type}\n현재 메모: {memo or '(없음)'}\n상위 노출 글:\n{comp_titles}",
                 temperature=0.5, max_tokens=2000)
    qs = [re.sub(r"^[\s\-\d.)•*]+", "", line).strip() for line in strip_think(txt).splitlines()]
    return [q for q in qs if len(q) > 3][:8]


def extract_sponsor_rules(cfg: Settings, guide: str) -> dict:
    raw, _ = ask(cfg, SPONSOR_PROMPT, f"[가이드]\n{guide}", temperature=0.1, max_tokens=2000)
    got = extract_json(raw, "object")
    return got if isinstance(got, dict) else {}


def section_image_prompts(cfg: Settings, sections: list, kw: str) -> dict:
    """섹션 카드마다 어울리는 영문 사진 프롬프트 (AI 1회 호출). 실패하면 기본 문장"""
    base = (f"Warm editorial lifestyle photo for a Korean blog post about {kw}, soft natural light, "
            "shallow depth of field, cozy seasonal mood")
    if not cfg.ai_ready or not sections:
        return {t: base for t, _ in sections}
    listing = "\n".join(f"- {t}: {', '.join(l[:5])}" for t, l in sections)
    try:
        raw, _ = ask(cfg, SECTION_IMG_PROMPT, f"Blog keyword: {kw}\nSections:\n{listing}",
                     temperature=0.6, max_tokens=2000)
        got = extract_json(raw, "object") or {}
    except Exception:
        got = {}
    return {t: (got.get(t) or base) for t, _ in sections}


def auto_verify(cfg: Settings, blocks: list, kw: str) -> dict:
    """매장별로 네이버 뉴스·블로그를 찾아 원고 숫자와 대조 → {줄: {status, link, note, as_of, type}}
    상태: 확인됨 / 일부 확인 / 상충 / 확인 불가 / 일반 (domain.factcheck)
    1차 규칙: 한 자료 안에 가게 이름 + 그 줄의 숫자가 함께 있어야 확인됨 (여러 자료에 흩어진 숫자는 확인 아님)
    2차 AI: 규칙으로 못 정한 줄만. AI가 '확인됨'이라 해도 인용 자료로 다시 검사해서 낮출 수 있어요."""
    core = " ".join(kw.split()[1:]) if len(kw.split()) >= 3 else kw
    results, bundle, refs, owner = {}, [], [], {}
    for b_ in blocks:
        snips = verify_snippets(f"{b_['name']} {core}".strip(), cfg.nv_id, cfg.nv_sec, cfg.nv_kind) \
            if cfg.has_naver else []
        start = len(refs) + 1
        refs.extend(snips)
        idx_text = "\n".join(f"[{start + i}] {sn['title']} — {sn['desc']}" + (f" ({sn['date']})" if sn.get("date") else "")
                             for i, sn in enumerate(snips)) or "(없음)"
        bundle.append(f"[블록] 가게: {b_['name']}\n원고 줄:\n" + "\n".join(f"- {l}" for l in b_["lines"]) +
                      f"\n근거 자료:\n{idx_text}")
        for l in b_["lines"]:
            owner[l] = b_["name"]
            got = match_line(l, b_["name"], snips)
            if got:
                sn = snips[got["src"]]
                results[l] = {"status": got["status"], "link": sn["link"], "note": got["note"],
                              "as_of": sn.get("date", ""), "type": info_type(l)}
    rest = [l for b_ in blocks for l in b_["lines"] if l not in results or results[l]["status"] == "일부 확인"]
    rest = [l for l in rest if l not in results]
    if rest and cfg.ai_ready:
        try:
            raw, _ = ask(cfg, VERIFY_PROMPT, "\n\n".join(bundle), temperature=0.1, max_tokens=6000)
            for it in (extract_json(raw, "array") or []):
                line = str(it.get("line", "")).strip()
                match = next((l for l in rest if l == line or l[:30] == line[:30]), None)
                if not match or match in results:
                    continue
                src = it.get("source")
                sn = refs[src - 1] if isinstance(src, int) and 0 < src <= len(refs) else None
                status, why = guard_ai(match, it.get("status", "확인 불가"), owner.get(match, ""), sn)
                results[match] = {"status": status, "link": (sn or {}).get("link", ""),
                                  "note": why or str(it.get("note", "")), "as_of": (sn or {}).get("date", ""),
                                  "type": info_type(match)}
        except Exception:
            pass
    for l in rest:
        results.setdefault(l, {"status": "확인 불가", "link": "", "note": "", "as_of": "", "type": info_type(l)})
    return results


# ════════════════════════════════════════════════════════════════
# Phase 2 — 말투 프로필 · 영수증/메뉴판 추출
# ════════════════════════════════════════════════════════════════
def build_style_profile(cfg: Settings, posts: list) -> str:
    """내 블로그 최근 글(제목+요약) 10~20편 → 추상적인 말투 규칙 (예문·고유명사 없이)"""
    listing = "\n\n".join(f"[글 {i}] {p['title']}\n{p.get('desc', '')[:600]}" for i, p in enumerate(posts[:20], 1))
    raw, _ = ask(cfg, STYLE_PROFILE_PROMPT, f"[최근 글]\n{listing}", temperature=0.3, max_tokens=2000)
    lines = [l.strip() for l in strip_think(raw).splitlines() if l.strip().startswith("-")]
    return "\n".join(lines[:12])


def extract_receipt(cfg: Settings, images: list) -> dict:
    """사진 속 영수증·메뉴판·간판 → {가게이름, 먹은메뉴[{이름,가격,수량}], 총결제금액, 주소, 전화, 영업시간, 메뉴판}"""
    if not images:
        return {}
    raw, _ = ask(cfg, RECEIPT_PROMPT, f"사진 {len(images)}장입니다. 글자가 있는 사진만 읽어 주세요.",
                 temperature=0.1, max_tokens=3000, images=images[:16])
    got = extract_json(raw, "object")
    return got if isinstance(got, dict) else {}


def receipt_to_fields(info: dict, current: dict) -> dict:
    """추출 결과 → 가게 정보 입력칸 값 (이미 적어 둔 칸은 덮어쓰지 않아요, 메뉴는 합쳐요)"""
    out = {}
    if info.get("가게이름") and not current.get("f_shop"):
        out["f_shop"] = info["가게이름"]
    menu = info.get("먹은메뉴") or []
    parts = []
    for m in menu:
        if not m.get("이름"):
            continue
        q = m.get("수량")
        parts.append(f"{m['이름']}{f' x{q}' if q and str(q) not in ('1', '') else ''} {m.get('가격') or ''}".strip())
    if not parts and info.get("메뉴판"):
        parts = [f"{m.get('이름', '')} {m.get('가격') or ''}".strip() for m in info["메뉴판"][:6] if m.get("이름")]
        parts = ["(메뉴판) " + ", ".join(parts)] if parts else []
    menu_txt = ", ".join(parts)
    if info.get("총결제금액"):
        menu_txt += (" / " if menu_txt else "") + f"총 {info['총결제금액']}"
    if menu_txt:
        cur = (current.get("f_menu") or "").strip()
        out["f_menu"] = menu_txt if not cur else (cur if menu_txt in cur else f"{cur} / {menu_txt}")
    for src, key in (("주소", "f_addr"), ("전화", "f_tel"), ("영업시간", "f_hours")):
        if info.get(src) and not current.get(key):
            out[key] = info[src]
    return out


def fix_layout(cfg: Settings, post: dict, problems: list, context: str, plan_txt: str = "") -> dict:
    """무너진 배치(사진 연속·소제목 없음·글 부족)를 1번 다시 짜기. 사진 파일명이 빠지면 원래 원고 유지"""
    from domain.prompts import LAYOUT_FIX_PROMPT
    from domain.quality import preservation_check
    draft = "\n".join(f"==={k}===\n{post.get(k, '')}" for k in ("제목", "본문", "해시태그", "차별화포인트", "확인후보"))
    if not post.get("제목") and post.get("제목목록"):
        draft = draft.replace("===제목===\n", "===제목===\n" + "\n".join(post["제목목록"]), 1)
    raw, _ = ask(cfg, LAYOUT_FIX_PROMPT, "[고칠 점]\n" + "\n".join(f"- {p}" for p in problems) +
                 (f"\n\n[글 기획]\n{plan_txt}" if plan_txt else "") + f"\n\n{context}\n\n[원고]\n{draft}",
                 temperature=0.4, max_tokens=8000, timeout=240)
    new = parse_post(raw)
    lost = preservation_check(post.get("본문", ""), new.get("본문", ""))
    if not new.get("본문") or any(x.startswith("사진") for x in lost):
        raise RuntimeError("다시 짠 원고에서 사진이 빠져서 원래 원고를 그대로 뒀어요")
    for k in ("_ai_original", "_versions", "_pipeline", "_photo_plan", "_meta", "참고자료", "이미지기획", "요약카드"):
        if k in post:
            new[k] = post[k]
    new["확인후보"] = new.get("확인후보") or post.get("확인후보", "")
    return ensure_titles(cfg, new, "")
