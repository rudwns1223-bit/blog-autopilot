"""v3.0 Phase 2·3 — 사진 기록·스토리라인 검증·고품질 파이프라인 (가짜 AI로 실행)
시나리오: 적은 입력 / 사진 많음(분할 분석) / 사진 없음 / 체험단 / 사진 못 보는 모델 / API 오류 / JSON 깨짐"""
import json

import pytest

from domain.pipeline import StageError, input_hash, new_state, run_hq, smart_questions
from domain.storyline import photo_records, photo_usage, validate_storyline


def recs(n, groups=None):
    meta = {f"IMG_{i:02d}.jpg": {"digest": f"d{i}", "time": f"2026:12:01 18:{i:02d}:00",
                                  "group": (groups or {}).get(i)} for i in range(1, n + 1)}
    return photo_records([f"IMG_{i:02d}.jpg" for i in range(1, n + 1)], {"IMG_01.jpg": "첫 입 바삭"}, meta)


class FakeAI:
    """시스템 프롬프트로 단계를 알아보고 그럴듯한 응답을 돌려줘요. 호출 기록을 남겨요."""
    def __init__(self, fail_on=None, broken_json=False, plan_photos=None, bad_layout=False):
        self.calls, self.fail_on, self.broken, self.plan_photos = [], fail_on, broken_json, plan_photos
        self.bad_layout = bad_layout

    def __call__(self, system, user, temperature=0.5, max_tokens=6000, images=None, **kw):
        kind = ("layout_fix" if "[고칠 점]처럼" in system else "analyze_plan" if "그다음 아래 규칙으로" in system else "analysis" if "사진 분석가" in system
                else "plan" if "기획한다" in system else "write" if "[글 기획]대로" in system
                else "interview" if "인터뷰어" in system else "repair" if "JSON 형식으로만 다시" in system
                else "layout_fix" if "[고칠 점]처럼" in system else "other")
        self.calls.append((kind, len(images or [])))
        if self.fail_on == kind:
            raise RuntimeError("503 서버가 붐벼요")
        meta = {"usage": {"in": 100, "out": 50}, "images_sent": len(images or [])}
        ids = [line.split(" · ")[0].strip("- ").strip() for line in user.splitlines() if line.startswith("- P")]
        photos = [{"id": i, "type": "음식", "menu": "등심돈까스", "visible": "두툼한 단면", "story": "맛있어 보이는 단면",
                   "confidence": 0.8} for i in ids]
        plan = {"angle": "대표 메뉴", "core": "두툼한 등심", "experiences": [{"fact": "첫 입 바삭", "source": "사진 P01"}],
                "to_confirm": ["소스가 달았는지"], "facts": {"ordered": [{"menu": "등심돈까스", "price": "12,000원", "source": "메모"}],
                                                             "menu_board": [{"menu": "치즈돈까스", "price": "13,500원"}]},
                "sections": [{"title": "등심", "photos": self.plan_photos if self.plan_photos is not None else ids[:2],
                              "layout": "collage", "points": ["두께"]}, {"title": "마무리", "photos": [], "layout": "text"}],
                "excluded": [{"id": ids[-1], "reason": "비슷함"}] if ids else []}
        if kind == "analyze_plan":
            out = json.dumps({"photos": photos, "plan": plan}, ensure_ascii=False)
        elif kind == "analysis":
            out = json.dumps(photos, ensure_ascii=False)
        elif kind == "plan":
            out = json.dumps(plan, ensure_ascii=False)
        elif kind == "repair":
            out = json.dumps(plan, ensure_ascii=False)
        elif kind == "interview":
            out = '{"enough": false, "questions": [{"q": "다시 갈 의향은?", "options": ["네", "글쎄요"], "why": "재방문"}]}'
        elif kind in ("write", "layout_fix"):
            import re
            plan_part = user.split("[글 기획]")[1].split("[가게 정보]")[0]
            secs = re.findall(r"▶ ([^—\n]+?) —[^\n]*?: ([^\n]*)", plan_part)
            body = "두툼한 등심이 먼저 눈에 들어왔어요. 퇴근길에 메모해 둔 집이라 기대가 컸거든요. 첫 입부터 바삭했어요.\n\n"
            if self.bad_layout and kind == "write":        # 소제목 없이 사진만 쭉
                body += "\n".join(f"[📷 사진: {n} - 등심]" for _, ph in secs for n in re.findall(r"P\d\d=(IMG_\d\d\.jpg)", ph))
            else:
                for title, ph in secs:
                    body += f"▶ {title.strip()}\n"
                    for n in re.findall(r"P\d\d=(IMG_\d\d\.jpg)", ph):
                        body += f"[📷 사진: {n} - 등심]\n"
                    body += "등심 두께가 꽤 있어서 첫 입부터 든든했어요. 소스는 조금 짠 편이라 살짝만 찍어 먹었어요.\n\n"
            body += "\n\n소스는 [✍️ 확인 필요: 소스 맛]."
            out = (f"===제목===\n1. 공릉 돈까스 두툼한 등심\n===본문===\n{body}\n가격은 12,000원이었어요.\n"
                   "===해시태그===\n#공릉맛집\n===확인후보===\n- 소스가 달았는지")
        else:
            out = "{}"
        if self.broken and kind in ("analyze_plan", "plan", "repair"):
            out = "기획을 이렇게 해 볼게요 (JSON 아님)"
        return out, meta


def base_inp(records, vision=True, **kw):
    return {"kw": "공릉 돈까스", "post_type": list(__import__("config").POST_TYPES)[0], "info": {"가게 이름": "데모돈까스"},
            "memo": "등심 12,000원. 첫 입 바삭.", "answers": "", "records": records,
            "images": [(r["file"], "b64") for r in records], "vision": vision, "model": "m", "style": "해요체",
            "lo": 150, "hi": 1500, **kw}


def test_validate_storyline_uses_every_photo_once():
    r = recs(6, groups={2: 1, 3: 1})
    plan = {"sections": [{"title": "a", "photos": ["P01", "P02", "P02", "P99"]}, {"title": "b", "photos": ["P04"]}],
            "excluded": [{"id": "P06", "reason": "중복"}]}
    fixed, rep = validate_storyline(plan, r)
    used = [p for s in fixed["sections"] for p in s["photos"]]
    assert sorted(used) == [x["id"] for x in r] and len(used) == len(set(used))
    assert rep["duplicate"] == ["P02"] and rep["unknown"] == ["P99"] and set(rep["missing"]) == {"P03", "P05", "P06"}
    assert fixed["excluded"][0]["kept"] is True                     # 고른 사진은 제외 제안이 있어도 유지
    sec_of = {p: i for i, s in enumerate(fixed["sections"]) for p in s["photos"]}
    assert sec_of["P03"] == sec_of["P02"]                           # 같은 유사컷 묶음으로
    assert all(len(s["photos"]) <= 3 for s in fixed["sections"])
    assert all(s["layout"] == ("text" if not s["photos"] else s["layout"]) for s in fixed["sections"])


def test_hq_small_photos_merged_call_and_cache():
    r = recs(3)
    ai, cache, state = FakeAI(), {}, new_state("x")
    post = run_hq(ai, base_inp(r), state, edit_fn=lambda p: {**p, "_edit_report": {"calls": 1}}, cache=cache)
    kinds = [k for k, _ in ai.calls]
    assert kinds == ["analyze_plan", "write"]                       # 분석+기획 1번, 쓰기 1번 (+편집은 edit_fn)
    assert ai.calls[0][1] == 3 and ai.calls[1][1] == 0              # 쓰기 단계엔 사진을 다시 안 보냄
    assert post["_pipeline"]["total"]["calls"] == 3 and len(cache) == 3
    u = photo_usage(post["본문"], [x["file"] for x in r])
    assert not u["missing"] and not u["duplicate"], u
    assert "소스가 달았는지" in post["확인후보"] and "소스가 달았는지" not in post["본문"]
    # 같은 사진으로 인터뷰 → 캐시된 분석 재사용 (사진 다시 안 보냄)
    ai2 = FakeAI()
    q = smart_questions(ai2, base_inp(r))
    assert q["questions"][0]["options"] == ["네", "글쎄요"] and all(n == 0 for _, n in ai2.calls)


def test_hq_many_photos_batched():
    r = recs(19)
    ai = FakeAI()
    post = run_hq(ai, base_inp(r), new_state("x"), cache={})
    kinds = [k for k, _ in ai.calls]
    assert kinds.count("analysis") == 5 and [n for k, n in ai.calls if k == "analysis"] == [4, 4, 4, 4, 3]
    assert "plan" in kinds and "analyze_plan" not in kinds
    u = photo_usage(post["본문"], [x["file"] for x in r])
    assert not u["missing"] and not u["duplicate"], u


def test_hq_no_photos():
    ai = FakeAI()
    post = run_hq(ai, base_inp([]), new_state("x"))
    assert [k for k, _ in ai.calls] == ["plan", "write"] and post["본문"]
    assert post["_photo_plan"]["plan"]["sections"]


def test_hq_non_vision_model_marks_unanalyzed():
    r = recs(3)
    ai = FakeAI()
    post = run_hq(ai, base_inp(r, vision=False), new_state("x"))
    assert all(n == 0 for _, n in ai.calls) and "analysis" not in [k for k, _ in ai.calls]
    assert all(a.get("status") == "미분석" for a in post["_photo_plan"]["analyses"].values())


def test_hq_stage_failure_keeps_finished_stages_and_resumes():
    r = recs(2)
    state = new_state(input_hash(base_inp(r)))
    with pytest.raises(StageError) as e:
        run_hq(FakeAI(fail_on="write"), base_inp(r), state, cache={})
    assert e.value.stage == "write" and "plan" in state["stages"] and state["failed"] == "write"
    ai = FakeAI()
    post = run_hq(ai, base_inp(r), state, cache={})                  # 이어서: 기획은 다시 안 함
    assert [k for k, _ in ai.calls] == ["write"] and post["본문"]


def test_hq_broken_json_falls_back_to_basic_plan():
    r = recs(5)
    post = run_hq(FakeAI(broken_json=True), base_inp(r, vision=False), new_state("x"))
    plan = post["_photo_plan"]["plan"]
    assert plan.get("_fallback") and sorted(p for s in plan["sections"] for p in s["photos"]) == [x["id"] for x in r]


def test_hq_sponsor_conditions_in_prompt():
    r = recs(2)
    sp = {"대가표시": "본 포스팅은 업체로부터 식사를 제공받아 작성했어요", "필수키워드": ["공릉 맛집"], "필수링크": [], "필수문구": []}
    ai = FakeAI()
    seen = {}

    def spy(system, user, **kw):
        if "[글 기획]대로" in system:
            seen["user"] = user
        return ai(system, user, **kw)
    run_hq(spy, base_inp(r, sponsor=sp), new_state("x"), cache={})
    assert sp["대가표시"] in seen["user"] and "공릉 맛집" in seen["user"]


def test_input_hash_changes_with_memo():
    r = recs(2)
    assert input_hash(base_inp(r)) != input_hash({**base_inp(r), "memo": "다름"})
    assert input_hash(base_inp(r)) == input_hash(base_inp(r))


def test_photo_usage_report():
    body = "[📷 사진: a.jpg - x]\n[📷 사진: a.jpg - y]\n[📷 사진: zz.jpg - ?]"
    u = photo_usage(body, ["a.jpg", "b.jpg"], ["a.jpg", "b.jpg", "c.jpg"])
    assert u["duplicate"] == ["a.jpg"] and u["missing"] == ["b.jpg"] and u["unknown"] == ["zz.jpg"]
    assert u["unused_uploaded"] == ["c.jpg"]


# ── Phase 5: 사실 확인 (흩어진 숫자 오탐 방지) ──
from domain.factcheck import guard_ai, match_line, name_ok, normalize_status  # noqa: E402


def test_scattered_numbers_are_not_confirmed():
    line = "서울신라호텔 케이크 60만원, 12월 11일 예약 마감"
    snips = [{"title": "서울신라호텔 케이크", "desc": "올해 가격 60만원"},
             {"title": "서울신라호텔 예약", "desc": "12월 11일 마감"}]
    got = match_line(line, "서울신라호텔", snips)
    assert got["status"] == "일부 확인"                     # v2.1은 '확인'으로 오탐
    both = [{"title": "서울신라호텔", "desc": "케이크 600,000원 12월 11일 예약 마감"}]
    assert match_line(line, "서울신라호텔", both)["status"] == "확인됨"


def test_other_store_or_branch_is_not_evidence():
    line = "등심돈까스 12,000원"
    assert match_line(line, "데모돈까스 공릉점", [{"title": "다른집", "desc": "등심돈까스 12,000원"}]) is None
    assert not name_ok("데모돈까스 하계점 등심 12,000원", "데모돈까스 공릉점")
    assert name_ok("데모돈까스 공릉점 등심 12,000원", "데모돈까스 공릉점")
    got = match_line(line, "데모돈까스", [{"title": "데모돈까스 메뉴", "desc": "등심돈까스 13,000원"}])
    assert got["status"] == "상충" and "13000원" in got["note"]


def test_ai_confirmed_is_rechecked():
    assert guard_ai("케이크 60만원", "확인됨", "신라호텔", None)[0] == "확인 불가"
    assert guard_ai("케이크 60만원", "확인됨", "신라호텔", {"title": "롯데호텔", "desc": "60만원"})[0] == "일부 확인"
    assert guard_ai("케이크 60만원", "확인됨", "신라호텔", {"title": "신라호텔", "desc": "600,000원"})[0] == "확인됨"
    assert normalize_status("다름") == "상충" and normalize_status("못찾음") == "확인 불가"


def test_hq_little_input_does_not_invent_experience():
    inp = {**base_inp([]), "memo": "", "info": {}}
    seen = {}
    ai = FakeAI()

    def spy(system, user, **kw):
        if "[글 기획]대로" in system:
            seen["user"] = user
        return ai(system, user, **kw)
    post = run_hq(spy, inp, new_state("x"))
    assert "(메모 없음)" in seen["user"]                   # 없는 경험을 채워 넣지 않고 '없음'으로 전달
    assert post["본문"]


def test_photo_batch_timeout_retries_singly_and_keeps_going():
    """4장 묶음이 시간 초과 → 1장씩 다시 → 계속 실패하는 1장만 '분석 실패', 단계는 끝까지 (기획·원고 진행)"""
    r = recs(6)
    base = FakeAI()

    def flaky(system, user, images=None, **kw):
        if images and len(images) > 1 and "사진 분석가" in system and "그다음" not in system:
            raise TimeoutError("Gemini 응답 시간 초과(120초)")
        if images and len(images) == 1 and "IMG_05" in images[0][0]:
            raise TimeoutError("Gemini 응답 시간 초과(120초)")
        return base(system, user, images=images, **kw)
    cache = {}
    post = run_hq(flaky, base_inp(r), new_state("x"), cache=cache)
    an = post["_photo_plan"]["analyses"]
    assert an["P05"]["status"] == "분석 실패" and all("status" not in an[f"P0{i}"] for i in (1, 2, 3, 4, 6))
    assert len(cache) == 5 and post["_photo_plan"]["info"]["failed"] == ["P05"]
    assert not photo_usage(post["본문"], [x["file"] for x in r])["missing"]


def test_merged_call_timeout_falls_back_to_split():
    r = recs(2)
    base = FakeAI()

    def slow_merged(system, user, **kw):
        if "그다음 아래 규칙으로" in system:
            raise TimeoutError("시간 초과")
        return base(system, user, **kw)
    post = run_hq(slow_merged, base_inp(r), new_state("x"), cache={})
    assert [k for k, _ in base.calls][:2] == ["analysis", "plan"] and post["본문"]


def test_timeout_is_retryable_in_http_layer(monkeypatch):
    import requests
    from services import llm
    urls = []

    def boom(url, *a, **k):
        urls.append(url)
        raise requests.exceptions.ReadTimeout("read timeout=180")
    monkeypatch.setattr(requests, "post", boom)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    import pytest as _pt
    with _pt.raises(TimeoutError):
        llm.call_llm("Gemini", "gemini-x", "k", "s", "u", fallback=False)
    assert len(urls) == 1                                           # 같은 요청은 다시 안 보냄
    urls.clear()
    with _pt.raises(TimeoutError):
        llm.call_llm("Gemini", "gemini-x", "k", "s", "u", fallback=True)
    assert len(urls) == 2 and llm.GEMINI_FALLBACK in urls[1]        # 가벼운 모델로 1번만 바꿔 봄



def test_layout_problems_catch_photo_dump_and_fix_once():
    from domain.storyline import layout_problems, pick_for_body
    dump = "본 포스팅은 협찬이에요.\n\n" + "\n".join(f"[📷 사진: k{i}.jpg]" for i in range(23)) + "\n\n해산물이 많았어요."
    probs = layout_problems(dump, None, 1500)
    assert any("연달아" in p for p in probs) and any("소제목" in p for p in probs) and any("1장당" in p for p in probs)
    picked = pick_for_body([f"p{i:02d}.jpg" for i in range(64)], {"p63.jpg": "라면"}, 25)
    assert len(picked) == 25 and "p63.jpg" in picked and picked == sorted(picked)
    r = recs(9)
    ai = FakeAI(bad_layout=True)
    post = run_hq(ai, base_inp(r, lo=300), new_state("x"), cache={})
    assert "layout_fix" in [k for k, _ in ai.calls] and post["_layout"]["fixed"]
    left = layout_problems(post["본문"], post["_photo_plan"]["plan"], 300)
    assert not any("연달아" in p or "소제목" in p for p in left), left
    assert not photo_usage(post["본문"], [x["file"] for x in r])["missing"]
