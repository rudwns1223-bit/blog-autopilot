"""
domain/pipeline.py — 방문 후기 다단계 파이프라인 (v3.0)

빠른 작성 : 원고 1번 (v2.1과 같은 방식, 개선된 REVIEW_PROMPT)
고품질 작성: ① 사진 분석+글 기획 → ② 기획대로 원고 → ③ 사람처럼 편집(사실 보존 검사)
  - 사진 3장 이하 + 사진을 볼 수 있는 모델: ①을 AI 1번으로 (분석과 기획을 같이). 시간 초과면 자동으로 나눠서 다시
  - 4장 이상: 4장씩 나눠 분석(1024px) → 기획은 글자만으로 1번
    한 묶음이 시간 초과·오류면 1장씩 다시, 그래도 안 되면 그 사진만 '분석 실패'로 두고 계속 (단계 전체를 멈추지 않음)
    분석이 끝난 사진은 바로 캐시 → 다시 눌러도 그 사진은 다시 보내지 않음
  - 사진을 못 보는 모델(Groq): 분석 없이 파일명·메모로만 기획 ('미분석'으로 표시, 사진 내용을 지어내지 않음)
  - 단계마다 결과를 state에 저장 → 중간에 실패해도 끝난 단계는 남고, 다시 누르면 실패한 단계부터 이어서
  - 같은 사진의 분석 결과는 (사진 지문, 모델)로 캐시 → 인터뷰·재생성 때 다시 분석하지 않음
ask(system, user, temperature=, max_tokens=, images=) -> (text, meta) 를 주입받아요 (테스트에서 가짜 AI로 바꿀 수 있게).
"""
import hashlib
import json
import time

from config import POST_TYPES
from domain.parser import parse_post
from domain.prompts import (ANALYZE_PLAN_PROMPT, LAYOUT_FIX_PROMPT, PHOTO_ANALYSIS_PROMPT, PLAN_PROMPT,
                            REVIEW_V3_PROMPT, SMART_INTERVIEW_PROMPT)
from domain.storyline import (ANGLES, MERGE_MAX, batches, layout_problems, normalize_plan, parse_analyses, plan_text,
                              records_text, validate_storyline)
from services.llm import extract_json

STAGES = [("plan", "사진 분석·글 기획"), ("write", "기획대로 원고 쓰기"), ("edit", "사람처럼 편집·사실 보존 검사")]
STAGE_LABEL = dict(STAGES)


class StageError(Exception):
    def __init__(self, stage: str, cause: Exception):
        super().__init__(f"{STAGE_LABEL.get(stage, stage)} 단계 실패: {cause}")
        self.stage, self.cause = stage, cause


def input_hash(inp: dict) -> str:
    """입력이 같으면 같은 값 → 같은 입력으로 다시 누르면 끝난 단계는 건너뛰어요"""
    keys = ("kw", "post_type", "info", "memo", "answers", "style", "lo", "hi", "sponsor")
    d = {k: inp.get(k) for k in keys}
    d["photos"] = [(r["file"], r.get("digest"), r.get("memo")) for r in inp.get("records", [])]
    d["vision"] = inp.get("vision")
    return hashlib.md5(json.dumps(d, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]


def new_state(h: str) -> dict:
    return {"hash": h, "stages": {}, "failed": None, "log": []}


class _Meter:
    """단계별 호출 수·시간·토큰"""
    def __init__(self, ask):
        self._ask, self.calls, self.tin, self.tout, self.images, self.t0 = ask, 0, 0, 0, 0, time.time()

    def __call__(self, system, user, **kw):
        text, meta = self._ask(system, user, **kw)
        self.calls += 1
        u = (meta or {}).get("usage") or {}
        self.tin += int(u.get("in") or 0)
        self.tout += int(u.get("out") or 0)
        self.images += int((meta or {}).get("images_sent") or 0)
        self.last_meta = meta or {}
        return text, meta

    def meta(self) -> dict:
        return {"calls": self.calls, "seconds": round(time.time() - self.t0, 1), "tokens_in": self.tin,
                "tokens_out": self.tout, "images": self.images}


def _json(ask, system, user, kind, **kw):
    """JSON 응답 → 파싱 실패하면 'JSON만 다시' 1번 더 (그래도 실패하면 None)"""
    kw.setdefault("json_mode", True)
    raw, _ = ask(system, user, **kw)
    got = extract_json(raw, kind)
    if got is None:
        kw.pop("images", None)
        raw2, _ = ask("앞의 응답을 지시한 JSON 형식으로만 다시 출력해. 설명·코드블록 없이 JSON만.",
                      f"[지시]\n{system[-1500:]}\n\n[앞의 응답]\n{raw[:6000]}", temperature=0.0,
                      max_tokens=kw.get("max_tokens", 4000), json_mode=True)
        got = extract_json(raw2, kind)
    return got


def _labeled(records, images):
    return [(f"{r['id']} · {r['file']}", img[1]) for r, img in zip(records, images) if img]


def base_context(inp: dict, analyses: dict = None) -> str:
    info = "\n".join(f"- {k}: {v}" for k, v in (inp.get("info") or {}).items() if str(v).strip()) or "- (입력 없음)"
    comp = "\n".join(f"- {c['title']} — {c.get('desc', '')[:100]}" for c in (inp.get("competitors") or [])[:8]) or "- (없음)"
    memo = (inp.get("memo") or "").strip()
    ans = (inp.get("answers") or "").strip()
    return (f"메인 키워드: {inp['kw']}\n글 유형: {inp.get('post_type', '')}\n\n[가게 정보]\n{info}\n\n"
            f"[메모와 인터뷰 — 실제 경험]\n{memo or '(메모 없음)'}" + (f"\n{ans}" if ans else "") +
            f"\n\n[선택한 사진]\n{records_text(inp.get('records', []), analyses)}\n\n"
            f"[상위 노출 글 — 일반 정보 참고용, 경험 아님]\n{comp}")


def analyze_photos(ask, records: list, images: list, vision: bool, cache: dict, model: str) -> tuple:
    """사진 분석만 (8장씩) → ({id: 분석}, 정보{batches, cached, missing})"""
    if not records:
        return {}, {"batches": 0, "cached": 0, "missing": []}
    if not vision or not images:
        return {r["id"]: {"status": "미분석"} for r in records}, {"batches": 0, "cached": 0, "missing": []}
    out, todo = {}, []
    for r, img in zip(records, images):
        if not img:                                   # 열지 못한 사진(손상·지원 안 되는 형식)
            out[r["id"]] = {"status": "사진 열기 실패"}
            continue
        hit = cache.get(f"{r.get('digest')}|{model}") if r.get("digest") else None
        if hit:
            out[r["id"]] = {**hit, "id": r["id"]}
        else:
            todo.append((r, img))
    cached = len(out)
    n_batches, missing, failed = 0, [], []

    def run(chunk):
        recs = [r for r, _ in chunk]
        got = _json(ask, PHOTO_ANALYSIS_PROMPT, "사진마다 분석해줘. id는 라벨의 P번호를 그대로.\n" +
                    "\n".join(f"- {r['id']} · {r['file']}" + (f" (내 메모: {r['memo']})" if r.get("memo") else "") for r in recs),
                    "array", temperature=0.2, max_tokens=600 * len(recs) + 400, timeout=120,
                    images=_labeled(recs, [i for _, i in chunk]))
        return recs, got

    queue = list(batches(todo))
    while queue:
        chunk = queue.pop(0)
        n_batches += 1
        try:
            recs, got = run(chunk)
        except Exception as e:                       # 시간 초과·서버 오류 → 1장씩 다시, 1장도 안 되면 그 사진만 실패
            if len(chunk) > 1:
                queue = [[c] for c in chunk] + queue
            else:
                out[chunk[0][0]["id"]] = {"status": "분석 실패", "error": str(e)[:120]}
                failed.append(chunk[0][0]["id"])
            continue
        parsed, miss = parse_analyses(got, [r["id"] for r in recs])
        for r in recs:
            if r["id"] in parsed:
                out[r["id"]] = parsed[r["id"]]
                if r.get("digest"):
                    cache[f"{r['digest']}|{model}"] = {k: v for k, v in parsed[r["id"]].items() if k != "id"}
            else:
                out[r["id"]] = {"status": "분석 실패"}
        missing += miss
    return out, {"batches": n_batches, "cached": cached, "missing": missing, "failed": failed}


def fallback_plan(records: list, analyses: dict, memo: str) -> dict:
    """기획 응답을 끝내 못 읽었을 때: 사진 순서대로 2~3장씩 묶은 기본 기획 (경험은 메모만)"""
    secs = []
    for i, chunk in enumerate(batches([r["id"] for r in records], 3)):
        a = (analyses or {}).get(chunk[0], {})
        secs.append({"title": a.get("menu") or a.get("type") or f"이야기 {i + 1}", "role": "", "photos": chunk,
                     "layout": "sequence", "points": []})
    if not secs:
        secs = [{"title": "방문 이야기", "role": "", "photos": [], "layout": "text", "points": []}]
    return {"angle": "대표 메뉴", "angle_reason": "기획 응답을 읽지 못해 기본 구성", "core": "",
            "experiences": [{"fact": memo[:300], "source": "메모"}] if memo else [], "to_confirm": [],
            "facts": {}, "sections": secs, "excluded": [], "intro": "", "ending": "", "differentiation": [],
            "_fallback": True}


def stage_plan(ask, inp: dict, cache: dict) -> dict:
    m = _Meter(ask)
    records, images, vision = inp.get("records", []), inp.get("images") or [], bool(inp.get("vision"))
    recent = inp.get("recent_intros") or []
    recent_txt = ("\n\n[최근 내 글 도입·마무리 — 비슷하게 쓰지 말 것]\n" +
                  "\n".join(f"- {x[:80]}" for x in recent[:5] + (inp.get("recent_closings") or [])[:3])) if recent else ""
    uncached = [r for r in records if not cache.get(f"{r.get('digest')}|{inp.get('model')}")]
    plan, analyses, info = None, {}, {}
    if vision and images and all(images) and 0 < len(records) <= MERGE_MAX and uncached:   # 분석+기획 한 번에
        try:
            got = _json(m, ANALYZE_PLAN_PROMPT, base_context(inp) + recent_txt, "object",
                        temperature=0.3, max_tokens=6000, timeout=150, images=_labeled(records, images))
        except Exception:
            got = None                                   # 시간 초과 등 → 아래에서 나눠서 다시
        if isinstance(got, dict):
            analyses, miss = parse_analyses(got.get("photos"), [r["id"] for r in records])
            for r in records:
                if r["id"] in analyses and r.get("digest"):
                    cache[f"{r['digest']}|{inp.get('model')}"] = {k: v for k, v in analyses[r["id"]].items() if k != "id"}
                analyses.setdefault(r["id"], {"status": "분석 실패"})
            plan = got.get("plan") if isinstance(got.get("plan"), dict) else None
            info = {"batches": 1, "cached": 0, "missing": miss, "merged": True}
    if plan is None:
        if not analyses or all(a.get("status") for a in analyses.values()):
            analyses, info = analyze_photos(m, records, images, vision, cache, inp.get("model", ""))
        got = _json(m, PLAN_PROMPT, base_context(inp, analyses) + recent_txt, "object", temperature=0.3, max_tokens=5000,
                    timeout=150)
        plan = got if isinstance(got, dict) and got.get("sections") is not None else None
    if plan is None:
        plan = fallback_plan(records, analyses, inp.get("memo", ""))
    plan, report = validate_storyline(plan, records)
    return {"analyses": analyses, "analysis_info": info, "plan": plan, "report": report, "meta": m.meta()}


def sponsor_text(sp: dict) -> str:
    if not sp:
        return ""
    return ("\n\n[체험단 원고 조건 — 반드시 지킬 것]\n"
            f"- 글 첫 부분에 이 문구를 그대로 넣어라: {sp.get('대가표시', '')}\n"
            f"- 필수 키워드(제목·본문에 자연스럽게): {', '.join(sp.get('필수키워드') or []) or '없음'}\n"
            f"- 필수 링크(본문 끝 방문 정보에): {', '.join(sp.get('필수링크') or []) or '없음'}\n"
            f"- 필수 문구: {', '.join(sp.get('필수문구') or []) or '없음'}\n"
            f"- 금지 표현(절대 쓰지 마): {', '.join(sp.get('금지표현') or []) or '없음'}\n"
            f"- 기타: {', '.join(sp.get('기타') or []) or '없음'}\n"
            "- 체험단이어도 근거 없는 칭찬·과장은 쓰지 마.")


def stage_write(ask, inp: dict, planned: dict) -> dict:
    m = _Meter(ask)
    plan, records = planned["plan"], inp.get("records", [])
    sub = ", ".join(inp.get("sub_kws") or []) or "없음"
    pt = inp.get("post_type", "")
    user = (f"메인 키워드: {inp['kw']}\n보조 키워드(가능하면 1~2개 자연스럽게): {sub}\n"
            f"글 유형: {pt} — {POST_TYPES.get(pt, '')}\n"
            + ("사진 없음 — [📷 사진: 무엇을 찍은 사진] 자리를 섹션마다 1개 이하로만 제안\n" if not records else "") +
            f"\n[글 기획]\n{plan_text(plan, records)}\n\n" + base_context(inp, planned.get("analyses")) +
            (f"\n\n[말투 가이드 — 이 사람의 글쓰기 습관]\n{inp['style']}" if inp.get("style") else "") +
            sponsor_text(inp.get("sponsor")) + "\n\n위 기획과 규칙대로 원고를 써줘.")
    system = REVIEW_V3_PROMPT.replace("{lo}", f"{inp.get('lo', 1500):,}").replace("{hi}", f"{inp.get('hi', 2500):,}")
    raw, meta = m(system, user, temperature=0.55, max_tokens=8000, timeout=240)
    post = parse_post(raw)
    if not post.get("본문") or len(post["본문"]) < 80:
        raise RuntimeError("원고가 비어 있어요")
    probs = layout_problems(post["본문"], plan, int(inp.get("lo") or 0))
    fixed_layout = False
    if probs:                                          # 배치가 무너졌으면 1번만 다시 짜기 (나아졌을 때만 바꿈)
        try:
            raw2, _ = m(LAYOUT_FIX_PROMPT, "[고칠 점]\n" + "\n".join(f"- {p}" for p in probs) +
                        f"\n\n[글 기획]\n{plan_text(plan, records)}\n\n" + base_context(inp, planned.get("analyses")) +
                        f"\n\n[원고]\n{raw}", temperature=0.4, max_tokens=8000, timeout=240)
            post2 = parse_post(raw2)
            probs2 = layout_problems(post2.get("본문", ""), plan, int(inp.get("lo") or 0))
            if post2.get("본문") and len(probs2) < len(probs):
                for k in ("확인후보", "차별화포인트", "해시태그"):
                    post2[k] = post2.get(k) or post.get(k, "")
                post2["제목목록"] = post2.get("제목목록") or post.get("제목목록", [])
                post, probs, fixed_layout = post2, probs2, True
        except Exception:
            pass
    post["_meta"] = meta
    post["_layout"] = {"problems": probs, "fixed": fixed_layout}
    return {"post": post, "prompt": user, "system": system, "meta": m.meta()}


def run_hq(ask, inp: dict, state: dict, edit_fn=None, cache: dict = None, notify=None) -> dict:
    """고품질 작성. 끝난 단계는 건너뛰고, 실패하면 StageError (state에는 끝난 단계가 남아요)
    edit_fn(post) -> post : 편집 단계 (writer.polish_post를 감싼 함수). None이면 편집 생략"""
    cache = cache if cache is not None else {}
    notify = notify or (lambda *a: None)
    st_ = state.setdefault("stages", {})
    state["failed"] = None
    for key, label in STAGES:
        if key in st_:
            continue
        if key == "edit" and edit_fn is None:
            continue
        notify(key, label)
        try:
            if key == "plan":
                st_["plan"] = stage_plan(ask, inp, cache)
            elif key == "write":
                st_["write"] = stage_write(ask, inp, st_["plan"])
            else:
                t0 = time.time()
                edited = edit_fn(dict(st_["write"]["post"]))
                rep = edited.get("_edit_report", {})
                st_["edit"] = {"post": edited, "meta": {"calls": rep.get("calls", 1), "seconds": round(time.time() - t0, 1),
                                                         "tokens_in": (rep.get("usage") or {}).get("in") or 0,
                                                         "tokens_out": (rep.get("usage") or {}).get("out") or 0, "images": 0}}
        except Exception as e:
            state["failed"] = key
            raise StageError(key, e) from e
    final = dict((st_.get("edit") or st_["write"])["post"])
    final["_pipeline"] = summary(state)
    final["_photo_plan"] = {"plan": st_["plan"]["plan"], "report": st_["plan"]["report"],
                            "analyses": st_["plan"]["analyses"], "info": st_["plan"].get("analysis_info", {}),
                            "files": {r["id"]: r["file"] for r in inp.get("records", [])}}
    if not final.get("확인후보") and st_["plan"]["plan"].get("to_confirm"):
        final["확인후보"] = "\n".join(f"- {x}" for x in st_["plan"]["plan"]["to_confirm"])
    final["_draft_before_edit"] = st_["write"]["post"].get("본문", "")
    return final


def summary(state: dict) -> dict:
    """단계별 호출·시간·토큰 합계 (화면 표시용)"""
    rows = []
    for key, label in STAGES:
        s = (state.get("stages") or {}).get(key)
        if s:
            rows.append({"stage": label, **s["meta"]})
    tot = {k: sum((r.get(k) or 0) for r in rows) for k in ("calls", "seconds", "tokens_in", "tokens_out", "images")}
    tot["seconds"] = round(tot["seconds"], 1)
    return {"mode": "고품질", "stages": rows, "total": tot, "failed": state.get("failed")}


def smart_questions(ask, inp: dict, analyses: dict = None) -> dict:
    """0~3개 차별화 질문 → {"enough": bool, "questions": [{"q", "options", "why"}], "calls": n}"""
    m = _Meter(ask)
    raw_box = {}

    def keep_raw(system, user, **kw):
        text, meta = m(system, user, **kw)
        raw_box.setdefault("raw", text)
        return text, meta
    got = _json(keep_raw, SMART_INTERVIEW_PROMPT, base_context(inp, analyses), "object", temperature=0.4, max_tokens=1500)
    qs = []
    if got is None:                 # JSON을 못 읽으면 줄 단위 질문으로 (최대 3개, 보기 없음)
        import re as _re
        lines = [_re.sub(r"^[\s\-\d.)•*]+", "", x).strip() for x in (raw_box.get("raw") or "").splitlines()]
        qs = [{"q": x, "options": [], "why": ""} for x in lines if 3 < len(x) <= 60 and x.endswith("?")][:3]
    if isinstance(got, dict):
        for q in (got.get("questions") or [])[:3]:
            if isinstance(q, dict) and str(q.get("q", "")).strip():
                opts = [str(o).strip() for o in (q.get("options") or []) if str(o).strip()][:4]
                qs.append({"q": str(q["q"]).strip(), "options": opts, "why": str(q.get("why", "")).strip()})
            elif isinstance(q, str) and q.strip():
                qs.append({"q": q.strip(), "options": [], "why": ""})
    return {"enough": bool(isinstance(got, dict) and got.get("enough") and not qs), "questions": qs, "meta": m.meta(),
            "parsed": got is not None}


def angle_list() -> list:
    return list(ANGLES)


__all__ = ["run_hq", "stage_plan", "stage_write", "smart_questions", "analyze_photos", "input_hash", "new_state",
           "StageError", "STAGES", "summary", "normalize_plan", "sponsor_text"]
