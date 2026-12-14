"""🧪 v2.1 vs v3.0 비교 — 같은 사진 8장·같은 메모. 실제 AI가 아니라 '각 버전 프롬프트가 요구하는 구조'를 흉내 낸 원고로
비교 지표가 차이를 잡아내는지 확인해요. (실제 모델 출력 품질 비교는 앱의 '🧪 v2.1 vs v3.0 비교'에서 API 키로 해야 해요)"""
from domain.compare import compare_versions
from domain.prompts import REVIEW_PROMPT, REVIEW_PROMPT_V21, REVIEW_V3_PROMPT

PHOTOS = [f"IMG_{i:02d}.jpg" for i in range(1, 9)]
MEMO = "등심 12,000원 두툼함. 소스는 좀 짰음. 퇴근길에 지나가다 들어감. 다음엔 치즈돈까스 먹어볼 생각"

V21_LIKE = "안녕하세요 여러분! 오늘은 공릉 돈까스 맛집을 소개해 드릴게요.\n\n" + "\n\n".join(
    f"[📷 사진: {p} - 사진]\n사진처럼 정말 맛있어 보이는 모습이에요. 정말 좋았어요." for p in PHOTOS) + \
    "\n\n다음에 또 올게요! 강력 추천합니다."
V3_LIKE = ("퇴근길에 지나가다 들어간 집이에요. 등심이 생각보다 두툼했거든요.\n\n▶ 두툼한 등심\n"
           + "\n".join(f"[📷 사진: {p} - 등심]" for p in PHOTOS[:3]) +
           "\n등심은 12,000원. 두께가 꽤 있는 편이었어요.\n\n소스는 제 입엔 조금 짰어요.\n\n▶ 가게 안\n"
           + "\n".join(f"[📷 사진: {p} - 내부]" for p in PHOTOS[3:5]) +
           "\n\n▶ 다음엔\n" + "\n".join(f"[📷 사진: {p} - 메뉴판]" for p in PHOTOS[5:8]) +
           "\n메뉴판을 보니 치즈돈까스가 눈에 밟히더라고요. 다음엔 그걸로 먹어 볼 생각이에요.")


def test_prompts_differ_where_v3_should():
    assert "외관·내부(인테리어" in REVIEW_PROMPT_V21 and "외관·내부(인테리어" not in REVIEW_PROMPT
    assert "사진마다 설명 문단을 붙이지" in REVIEW_PROMPT and "사진마다 설명을 붙이지" in REVIEW_V3_PROMPT
    assert "===확인후보===" in REVIEW_V3_PROMPT


def test_compare_table_catches_v21_patterns():
    ctx = {"evidence": "[메모]\n" + MEMO, "memo": MEMO, "photo_names": PHOTOS}
    rows = {r["지표"]: r for r in compare_versions({"본문": V21_LIKE}, {"본문": V3_LIKE, "차별화포인트": "- 소스 솔직"}, "공릉 돈까스", ctx)}
    assert rows["자연스러움 문제 수"]["v2.1"] > rows["자연스러움 문제 수"]["v3.0"]
    assert rows["사진 바로 뒤 설명 비율"]["v2.1"] == "100%"
    assert rows["콘텐츠 품질(규칙만)"]["v3.0"] > rows["콘텐츠 품질(규칙만)"]["v2.1"]
    assert rows["빠진·중복 사진"]["v3.0"] == "0 / 0"
