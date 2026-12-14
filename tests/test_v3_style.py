"""v3.0 Phase 1·4 — 문체 프로필 · 자연스러움 검사 · 사실 보존 · 수정 이력 학습"""
from domain.learning import add_history, merge_rules, mine_rules, new_edit_record, sentence_diff, signals
from domain.quality import experience_risks, naturalness_report, preservation_check
from domain.style import (approved_rules, build_profile_v3, ending_of, normalize_profile, pasted_samples, sanitize_rule,
                          style_prompt, text_stats)

MECH = """[📷 사진: a.jpg - 외관]
가게 외관이 깔끔한 모습이에요. 입구도 넓은 편이에요.

[📷 사진: b.jpg - 메뉴판]
메뉴판이 보기 쉽게 되어 있어요. 가격도 적혀 있어요.

[📷 사진: c.jpg - 돈까스]
돈까스가 맛있어 보이는 모습이에요. 양도 많은 편이에요.

[📷 사진: d.jpg - 소스]
소스가 같이 나오는 모습이에요. 종류가 두 가지예요.

[📷 사진: e.jpg - 내부]
내부가 넓은 편이에요. 테이블도 많은 편이에요.

다음에 또 올게요! 강력 추천합니다."""


def test_endings_and_stats():
    assert ending_of("맛있더라고요 :)") == "~더라고요"
    assert ending_of("12,000원이었어요!") == "~었어요"
    st = text_stats(["고기가 부드럽더라고요. 버섯도 괜찮았어요.\n\n가격은 12,000원이에요!"])
    assert st["sentences"] == 3 and st["avg_sentence"] > 0


def test_sanitize_rule_strips_examples_and_names():
    r = sanitize_rule('~더라고요를 자주 쓴다. 예: "유키가츠 진짜 맛있더라고요"', {"유키가츠"})
    assert "유키가츠" not in r and "예" not in r and "더라고요" in r


def test_profile_v3_build_and_legacy():
    def ask(system, user):
        assert "실측 숫자" in user
        return ('{"endings": "~더라고요와 ~어요를 섞는다", "intro": "방문 계기로 시작 (예: \\"공릉 카레집\\")",'
                ' "closing": "근거 부족"}', {})
    prof = build_profile_v3(ask, [{"title": "공릉 카레집 후기", "text": "카레가 진하더라고요. 가격은 9천원이었어요." * 3}] * 3)
    assert prof["version"] == 3 and "공릉" not in prof["fields"]["intro"]
    assert prof["fields"]["closing"] != ""                       # 근거 부족 → 그대로 두거나 기본값
    legacy = normalize_profile({"blog_id": "x", "style_guide": "- 말투: 해요체"})
    assert legacy["fields"]["legacy"] == "- 말투: 해요체" and "말투" in style_prompt(legacy)
    legacy["learned_rules"] = [{"rule": "문장을 짧게", "status": "approved"}, {"rule": "X", "status": "pending"}]
    assert approved_rules(legacy) == ["문장을 짧게"]
    assert "문장을 짧게" in style_prompt(legacy) and "X" not in style_prompt(legacy).split("승인")[-1]


def test_pasted_samples_split():
    text = ("가" * 90) + "\n---\n" + ("나" * 90) + "\n---\n짧음"
    assert len(pasted_samples(text)) == 2


def test_naturalness_finds_mechanical_patterns():
    rep = naturalness_report(MECH, "공릉 돈까스")
    types = {i["type"] for i in rep["issues"]}
    assert "사진마다 설명" in types and "뻔한 마무리" in types and "광고성·과장 표현" in types
    assert "같은 어미 반복" in types or "어미 쏠림" in types


def test_naturalness_recent_intro_similarity():
    body = "퇴근하고 배가 너무 고파서 공릉역 근처를 걷다가 들어간 집이에요. 돈까스가 두툼하더라고요."
    rep = naturalness_report(body, recent_intros=["퇴근하고 배가 너무 고파서 공릉역 근처를 걷다가 들어간 곳이에요."])
    assert any(i["type"] == "최근 글과 비슷한 도입" for i in rep["issues"])


def test_preservation_check():
    before = "[📷 사진: IMG_01.jpg - 돈까스]\n등심 12,000원이에요 [3]. #협찬 내돈내산 아님"
    after_ok = "등심은 12,000원.\n[📷 사진: IMG_01.jpg - 돈까스] [3] 내돈내산 아님"
    assert preservation_check(before, after_ok, {"phrases": ["내돈내산 아님"]}) == []
    lost = preservation_check(before, "등심이 맛있어요.", {"phrases": ["내돈내산 아님"]})
    assert any("IMG_01.jpg" in x for x in lost) and any("12,000원" in x for x in lost)
    assert any("[3]" in x for x in lost) and any("내돈내산" in x for x in lost)


def test_experience_risks():
    body = "사장님이 정말 친절하셨어요. 웨이팅은 20분 정도 했어요. 돈까스는 두툼했어요."
    risks = experience_risks(body, "메모: 돈까스 두꺼움")
    labels = {r["type"] for r in risks}
    assert "직원·응대" in labels and "대기·웨이팅" in labels
    assert not experience_risks(body, "메모: 사장님 친절, 웨이팅 20분")


def test_polish_preserves_or_keeps_original(monkeypatch):
    import domain.writer as w
    post = {"제목": "a", "제목목록": ["공릉 돈까스 후기"], "본문": "[📷 사진: a.jpg - 외관]\n등심 12,000원이었어요.", "해시태그": "#a"}
    calls = []

    def fake_ask(cfg, system, user, **kw):
        calls.append(system[:20])
        return "===제목===\n1. 새 제목\n===본문===\n등심이 맛있었어요.\n===해시태그===\n#a\n===수정내역===\n- 다듬음", {}
    monkeypatch.setattr(w, "ask", fake_ask)
    monkeypatch.setattr(w, "ensure_titles", lambda cfg, p, kw: p)
    out = w.polish_post(None, post, "", "공릉 돈까스", mode="review", style="해요체")
    assert out["본문"] == post["본문"]                  # 사진·가격이 빠져서 원래 본문을 지킴
    assert out["_edit_report"]["kept_original"] and len(calls) == 2   # 되살리기 1번 시도


def test_learning_diff_and_generalization():
    ai1 = "안녕하세요 여러분! 오늘은 공릉 돈까스집에 다녀왔답니다. 고기가 정말 부드러웠답니다. 다음에 또 올게요!"
    fin1 = "공릉 돈까스집에 다녀왔어요. 고기가 부드럽더라고요."
    ai2 = "안녕하세요 여러분! 오늘은 성수 카페에 다녀왔답니다. 케이크가 정말 촉촉했답니다. 다음에 또 올게요!"
    fin2 = "성수 카페에 다녀왔어요. 케이크가 촉촉하더라고요."
    assert sentence_diff(ai1, fin1)
    r1 = new_edit_record("공릉 돈까스", ai1, fin1, post_id="p1")
    assert "shape:no_stock_greeting" in signals(r1)
    assert mine_rules([r1]) == []                        # 한 번뿐인 수정은 규칙으로 안 만듦
    hist = add_history([], r1)
    hist = add_history(hist, new_edit_record("성수 카페", ai2, fin2, post_id="p2"))
    hist = add_history(hist, new_edit_record("공릉 돈까스", ai1, fin1, post_id="p1"))   # 같은 글 재기록 → 교체
    assert len(hist) == 2
    rules = mine_rules(hist)
    sigs = {r["signal"] for r in rules}
    assert "shape:no_stock_greeting" in sigs and "shape:no_stock_closing" in sigs
    assert not any("공릉" in r["rule"] or "돈까스" in r["rule"] or "성수" in r["rule"] for r in rules)
    merged = merge_rules([{"signal": "shape:no_stock_greeting", "rule": "x", "status": "rejected"}], rules)
    assert next(r for r in merged if r["signal"] == "shape:no_stock_greeting")["status"] == "rejected"
    assert all(r["status"] == "pending" for r in merged if r["signal"] != "shape:no_stock_greeting")


# ── Phase 5: 콘텐츠 품질 점수 ──
def test_content_quality_ai_cannot_inflate_and_needs_real_sentences():
    from domain.quality import content_quality, publish_warnings
    post = {"본문": MECH, "차별화포인트": ""}
    ctx = {"evidence": "메모: 돈까스", "memo": "돈까스", "photo_names": ["a.jpg"], "photo_usage": {"missing": [], "duplicate": []}}
    rule_only = content_quality(post, "공릉 돈까스", ctx)
    assert 0 <= rule_only["total"] <= 100 and not rule_only["ai_used"]
    assert sum(i["weight"] for i in rule_only["items"]) == 100

    def generous(system, user):
        return ('{"scores": {"style": 10, "experience": 10, "natural": 10, "photo": 10, "useful": 10, "hook": 10, '
                '"no_ad": 10, "unique": 10}, "issues": [{"category": "natural", "sentence": "원고에 없는 지어낸 문장", '
                '"reason": "x", "fix": "y"}, {"category": "hook", "sentence": "가게 외관이 깔끔한 모습이에요.", "reason": "평범", "fix": "z"}]}', {})
    with_ai = content_quality(post, "공릉 돈까스", ctx, generous)
    assert with_ai["ai_used"]
    for i in with_ai["items"]:
        assert i["points"] <= i["weight"] * min(1.0, (i["rule"] + (min(1.0, i["rule"] + 0.2))) / 2) + 0.05
    assert with_ai["total"] - rule_only["total"] <= 12          # 기계적인 원고는 AI가 만점을 줘도 크게 못 오름
    ai_issues = [d for d in with_ai["deductions"] if d["by"] == "AI"]
    assert len(ai_issues) == 1 and "외관" in ai_issues[0]["sentence"]   # 원고에 없는 문장 지적은 버림
    warns = publish_warnings({"본문": "사장님이 친절했어요. [✍️ 확인 필요: 가격]", "확인후보": "- 소스 맛"}, {"evidence": ""})
    assert len(warns) == 3
