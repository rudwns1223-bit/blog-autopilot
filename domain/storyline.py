"""
domain/storyline.py — 사진 스토리텔링 (v3.0)
사진 기록(P01…) → AI 사진 분석(보이는 것만) → 글 기획(관점·섹션·사진 배치) → 검증(모든 선택 사진을 정확히 한 번)
Streamlit에 기대지 않는 순수 함수만 있어요 (테스트하기 쉽게).
"""
import json
import re

ANGLES = ["방문 계기", "대표 메뉴", "의외의 발견", "가성비·가격", "재방문", "데이트·모임", "장단점 비교", "방문 팁"]
LAYOUTS = ("single", "collage", "sequence", "text")
LAYOUT_LABEL = {"single": "1장", "collage": "2장 나란히", "sequence": "연속 사진", "text": "사진 없는 문단"}
VISION_BATCH = 4          # 사진 분석 1번에 보내는 장수 (많으면 응답이 180초를 넘기 쉬워요)
MERGE_MAX = 3            # 이 장수 이하면 분석+기획을 AI 1번으로
NOT_VISIBLE = re.compile(r"(맛있|맛이|달콤|짭짤|고소|향긋|냄새|향이|부드럽|바삭|쫄깃|촉촉|뜨거|따뜻|직원|사장|친절|웨이팅|대기|손님이\s?많)")


def photo_records(items: list, notes: dict = None, meta: dict = None) -> list:
    """사진 보드에서 고른 사진 → [{id, file, digest, time, group, best, memo, required}]
    meta = {파일명: {"group": 유사컷 번호, "best": 추천 컷인지, "time": 'YYYY:MM:DD HH:MM:SS', "digest": md5}}"""
    notes, meta = notes or {}, meta or {}
    out = []
    for i, it in enumerate(items or [], 1):
        name = it if isinstance(it, str) else it.name
        m = meta.get(name, {})
        out.append({"id": f"P{i:02d}", "file": name, "digest": m.get("digest", ""), "time": m.get("time", ""),
                    "group": m.get("group"), "best": m.get("best", True), "memo": (notes.get(name) or "").strip(),
                    "required": True})
    return out


BODY_MAX = 25            # 본문에 넣을 사진 최대 장수 (네이버 맛집 후기는 보통 15~30장)


def pick_for_body(items: list, notes: dict = None, limit: int = BODY_MAX) -> list:
    """고른 사진이 너무 많을 때 본문용으로 limit장만 — 메모 단 사진은 꼭 넣고, 나머지는 촬영 순서에서 고르게.
    순서는 원래 순서 그대로. 빠진 사진은 ZIP의 99_후보로 가요."""
    items = list(items or [])
    if len(items) <= limit:
        return items
    notes = notes or {}
    name = lambda it: it if isinstance(it, str) else it.name
    must = [i for i, it in enumerate(items) if (notes.get(name(it)) or "").strip()][:limit]
    rest = [i for i in range(len(items)) if i not in must]
    k = limit - len(must)
    picked = set(must)
    if k > 0 and rest:
        step = len(rest) / k
        picked |= {rest[min(int(j * step + step / 2), len(rest) - 1)] for j in range(k)}
    return [it for i, it in enumerate(items) if i in picked]


def sample_evenly(items: list, n: int) -> list:
    items = list(items or [])
    if len(items) <= n:
        return items
    step = len(items) / n
    return [items[int(j * step + step / 2)] for j in range(n)]


def layout_problems(body: str, plan: dict = None, lo: int = 0) -> list:
    """원고 배치 검사 → 고칠 점 목록 (비어 있으면 통과)
    사진 4장 이상 연속 · 소제목 부족 · 사진 대비 글이 너무 적음 · 분량 부족"""
    lines = [l.strip() for l in (body or "").splitlines() if l.strip()]
    run, max_run, runs4 = 0, 0, 0
    for l in lines:
        if l.startswith("[📷"):
            run += 1
            max_run = max(max_run, run)
        else:
            if run >= 4:
                runs4 += 1
            run = 0
    if run >= 4:
        runs4 += 1
    n_photo = sum(1 for l in lines if l.startswith("[📷"))
    heads = sum(1 for l in lines if l.startswith("▶"))
    chars = len(re.sub(r"\s", "", "\n".join(l for l in lines if not l.startswith("[📷"))))
    out = []
    if max_run >= 4:
        out.append(f"사진이 최대 {max_run}장 연달아 붙어 있어요({runs4}곳). 사진은 1~3장씩 나누고, 묶음 사이마다 글 1~3문장을 넣어요.")
    want_heads = min(3, len((plan or {}).get("sections") or [])) or (3 if n_photo >= 6 else 0)
    if heads < want_heads:
        out.append(f"소제목(▶)이 {heads}개뿐이에요. 기획의 섹션마다 ▶ 소제목을 붙여요.")
    if n_photo and chars / n_photo < 45:
        out.append(f"사진 {n_photo}장에 글이 {chars}자뿐이에요(사진 1장당 {round(chars / n_photo)}자). "
                   "사진 묶음마다 그 장면에서 실제로 한 일·고른 이유·소감을 메모 범위 안에서 1~3문장씩 써요.")
    if lo and chars < lo * 0.7:
        out.append(f"본문 글이 공백 제외 {chars}자예요. 최소 {lo:,}자 이상 — 근거 없는 말로 채우지 말고, 메모·인터뷰·가게 정보·사진 분석을 빠짐없이 녹여요.")
    return out


def records_text(records: list, analyses: dict = None) -> str:
    """기획·인터뷰 프롬프트에 넣을 사진 목록 (분석 결과가 있으면 함께)"""
    analyses = analyses or {}
    lines = []
    for r in records:
        a = analyses.get(r["id"]) or {}
        bits = [f"{r['id']} · {r['file']}"]
        bits.append(f"촬영 {r['time'][5:16].replace(':', '/', 1)}" if r.get("time") else "촬영시각 없음")
        if r.get("group"):
            bits.append(f"유사컷 묶음 #{r['group']}" + (" 대표" if r.get("best") else ""))
        if r.get("memo"):
            bits.append(f"내 메모: {r['memo']}")
        if a:
            if a.get("status") == "미분석":
                bits.append("내용 미분석(파일명·메모만)")
            else:
                for k, lab in (("type", "종류"), ("menu", "메뉴"), ("text", "글자"), ("visible", "보이는 것"), ("story", "소재")):
                    if a.get(k):
                        v = ", ".join(a[k]) if isinstance(a[k], list) else str(a[k])
                        bits.append(f"{lab}: {v[:120]}")
                if a.get("confidence") not in (None, ""):
                    bits.append(f"확신 {a['confidence']}")
        lines.append("- " + " | ".join(bits))
    return "\n".join(lines) or "- (사진 없음)"


def clean_analysis(a: dict) -> dict:
    """사진으로 알 수 없는 표현(맛·향·식감·직원·웨이팅)이 분석에 섞이면 그 필드에서 지워요"""
    a = dict(a or {})
    for k in ("visible", "story"):
        if isinstance(a.get(k), str) and NOT_VISIBLE.search(a[k]):
            a[k] = NOT_VISIBLE.sub("", a[k]).strip(" ,.") + " (보이는 것만)"
            a["_cleaned"] = True
    try:
        a["confidence"] = round(float(a.get("confidence", 0.5)), 2)
    except (TypeError, ValueError):
        a["confidence"] = 0.5
    return a


def parse_analyses(raw_list, ids: list) -> tuple:
    """AI가 돌려준 분석 배열 → ({id: 분석}, 빠진 id 목록)"""
    got = {}
    for a in raw_list or []:
        if isinstance(a, dict) and a.get("id") in ids and a["id"] not in got:
            got[a["id"]] = clean_analysis(a)
    return got, [i for i in ids if i not in got]


def batches(seq: list, n: int = VISION_BATCH) -> list:
    return [seq[i:i + n] for i in range(0, len(seq), n)]


def _as_list(x):
    return x if isinstance(x, list) else ([] if x in (None, "") else [x])


def normalize_plan(plan: dict) -> dict:
    p = dict(plan or {})
    if p.get("angle") not in ANGLES:
        p["angle"] = next((a for a in ANGLES if a.split("·")[0] in str(p.get("angle", ""))), "대표 메뉴")
    secs = []
    for s in _as_list(p.get("sections")):
        if not isinstance(s, dict):
            continue
        s = dict(s)
        s["photos"] = [str(x).strip().upper() for x in _as_list(s.get("photos"))]
        s["layout"] = s.get("layout") if s.get("layout") in LAYOUTS else ("text" if not s["photos"] else "single")
        s["points"] = [str(x) for x in _as_list(s.get("points"))]
        s["title"] = str(s.get("title") or "").strip() or "이야기"
        secs.append(s)
    p["sections"] = secs
    for k in ("experiences", "to_confirm", "excluded", "differentiation"):
        p[k] = _as_list(p.get(k))
    f = p.get("facts") if isinstance(p.get("facts"), dict) else {}
    p["facts"] = {k: _as_list(f.get(k)) for k in ("ordered", "menu_board", "info")}
    return p


def _fix_layout(sec: dict):
    n = len(sec["photos"])
    if n == 0:
        sec["layout"] = "text"
    elif n == 1:
        sec["layout"] = "single"
    elif n == 2 and sec["layout"] not in ("collage", "sequence"):
        sec["layout"] = "collage"
    elif n >= 3:
        sec["layout"] = "sequence"


def validate_storyline(plan: dict, records: list) -> tuple:
    """선택한 사진이 섹션에 정확히 한 번씩 → (고친 기획, 보고서{missing, duplicate, unknown, excluded, split})
    - 없는 id는 빼고, 두 번 나온 사진은 처음 자리만 남기고, 빠진 사진은 같은 유사컷 묶음이나 촬영시각이 가까운 섹션에 넣어요
    - 필수(사용자가 고른) 사진은 '빼면 좋을 사진' 제안에 있어도 본문에서 빠지지 않아요
    - 연속 사진이 4장 이상이면 섹션을 둘로 나눠요"""
    plan = normalize_plan(plan)
    ids = [r["id"] for r in records]
    by_id = {r["id"]: r for r in records}
    rep = {"missing": [], "duplicate": [], "unknown": [], "excluded": [], "split": 0}
    seen = set()
    for s in plan["sections"]:
        keep = []
        for pid in s["photos"]:
            if pid not in by_id:
                rep["unknown"].append(pid)
            elif pid in seen:
                rep["duplicate"].append(pid)
            else:
                seen.add(pid)
                keep.append(pid)
        s["photos"] = keep
    missing = [i for i in ids if i not in seen]
    rep["missing"] = list(missing)
    photo_secs = [s for s in plan["sections"] if s["photos"]]
    for pid in missing:
        r = by_id[pid]
        target = None
        if r.get("group"):
            target = next((s for s in photo_secs if any(by_id[x].get("group") == r["group"] for x in s["photos"])), None)
        if target is None and r.get("time"):
            dist = [(min(abs(_tnum(by_id[x]["time"]) - _tnum(r["time"])) for x in s["photos"] if by_id[x].get("time")), i)
                    for i, s in enumerate(photo_secs) if any(by_id[x].get("time") for x in s["photos"])]
            if dist:
                target = photo_secs[min(dist)[1]]
        if target is None:
            idx = ids.index(pid)
            prev = [s for s in photo_secs if any(ids.index(x) < idx for x in s["photos"])]
            target = prev[-1] if prev else (photo_secs[0] if photo_secs else None)
        if target is None:
            target = {"title": "사진", "role": "남은 사진", "photos": [], "layout": "single", "points": []}
            plan["sections"].append(target)
            photo_secs.append(target)
        target["photos"].append(pid)
    for s in plan["sections"]:
        s["photos"].sort(key=lambda x: ids.index(x))
    out = []
    for s in plan["sections"]:                     # 4장 이상 연속이면 3장씩 나눠요
        if len(s["photos"]) > 3:
            chunks = batches(s["photos"], 3)
            for j, c in enumerate(chunks):
                out.append({**s, "photos": c, "title": s["title"] if j == 0 else s["title"] + " (이어서)",
                            "points": s["points"] if j == 0 else []})
            rep["split"] += len(chunks) - 1
        else:
            out.append(s)
    for s in out:
        _fix_layout(s)
    plan["sections"] = out
    ex = []
    for e in plan["excluded"]:
        pid = (e.get("id") if isinstance(e, dict) else str(e)).strip().upper() if e else ""
        if pid in by_id:
            ex.append({"id": pid, "file": by_id[pid]["file"], "reason": (e.get("reason") if isinstance(e, dict) else "") or "",
                       "kept": bool(by_id[pid].get("required"))})
    plan["excluded"] = ex
    rep["excluded"] = [e["id"] for e in ex]
    return plan, rep


def _tnum(t: str) -> int:
    d = re.sub(r"\D", "", t or "")
    if len(d) < 12:
        return 0
    return int(d[6:8]) * 1440 + int(d[8:10]) * 60 + int(d[10:12])


def plan_text(plan: dict, records: list) -> str:
    """글쓰기 프롬프트용 [글 기획]"""
    by_id = {r["id"]: r for r in records}
    L = [f"- 관점(angle): {plan.get('angle')} — {plan.get('angle_reason', '')}", f"- 핵심 소재: {plan.get('core', '')}",
         f"- 도입 전략: {plan.get('intro', '')}", f"- 마무리 전략: {plan.get('ending', '')}", "- 확인된 경험(이것만 경험으로 쓸 것):"]
    for e in plan.get("experiences", []):
        L.append(f"  · {e.get('fact', e) if isinstance(e, dict) else e} [{e.get('source', '') if isinstance(e, dict) else ''}]")
    f = plan.get("facts", {})
    if f.get("ordered"):
        L.append("- 실제로 먹은 메뉴: " + ", ".join(f"{x.get('menu', '')} {x.get('price', '')}".strip()
                                             for x in f["ordered"] if isinstance(x, dict)))
    if f.get("menu_board"):
        L.append("- 메뉴판에만 있는 메뉴(먹은 것 아님): " + ", ".join(f"{x.get('menu', '')} {x.get('price', '')}".strip()
                                                       for x in f["menu_board"] if isinstance(x, dict)))
    if f.get("info"):
        L.append("- 방문 정보: " + ", ".join(f"{x.get('type', '')} {x.get('value', '')}" for x in f["info"] if isinstance(x, dict)))
    L.append("- 섹션 (순서대로, 섹션마다 ▶ 소제목. 사진 묶음 하나가 끝날 때마다 그 묶음에 대한 글 1~3문장):")
    for i, s in enumerate(plan.get("sections", []), 1):
        ph = ", ".join(f"{p}={by_id[p]['file']}" for p in s["photos"] if p in by_id) or "사진 없음"
        L.append(f"  {i}. ▶ {s['title']} — {s.get('role', '')} | 사진 묶음 [{LAYOUT_LABEL.get(s['layout'], s['layout'])}]: {ph}")
        for pt in s.get("points", [])[:5]:
            L.append(f"     · {pt}")
    if plan.get("to_confirm"):
        L.append("- 확인 필요(본문에 경험으로 쓰지 말 것 → ===확인후보===로): " + " / ".join(map(str, plan["to_confirm"])))
    if plan.get("differentiation"):
        L.append("- 차별화: " + " / ".join(map(str, plan["differentiation"])))
    return "\n".join(L)


PHOTO_MARK = re.compile(r"\[📷\s*사진:\s*(.+?)(?:\s+-\s+[^\]]*)?\]")


def photo_usage(body: str, selected: list, uploaded: list = None) -> dict:
    """본문 사진 표시 검사 → {used, missing(고른 사진인데 빠짐), duplicate(두 번 이상), unknown(올린 적 없는 파일명), unused_uploaded}"""
    marks = [m.strip() for m in PHOTO_MARK.findall(body or "")]
    names = list(selected or [])
    stem = lambda n: n.rsplit(".", 1)[0]
    match = lambda m: next((n for n in names if n == m or stem(n) == stem(m)), None)
    used, dup, unk = [], [], []
    for m in marks:
        n = match(m)
        if not n:
            if names and not re.match(r"^(무엇|사진|외관|메뉴|음식)", m):
                unk.append(m)
            continue
        (dup if n in used else used).append(n)
    return {"used": used, "missing": [n for n in names if n not in used], "duplicate": sorted(set(dup)), "unknown": unk,
            "unused_uploaded": [n for n in (uploaded or []) if n not in names]}


def plan_json(plan: dict) -> str:
    return json.dumps(plan, ensure_ascii=False)
