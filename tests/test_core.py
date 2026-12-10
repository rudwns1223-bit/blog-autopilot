"""
블로그 오토파일럿 핵심 단위 테스트 — 외부 API 호출 없이 실행돼요.
실행:  pip install pytest  →  프로젝트 폴더에서  pytest -q
"""
import io
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFilter

from domain import analyzer
from domain.parser import body_to_html, parse_post, strip_cites, strip_photo_marks, tidy_line
from services import media

KW = "공릉역 돈까스"


def _days_ago(*ages):
    return [(date.today() - timedelta(days=a)).strftime("%Y%m%d") for a in ages]


def _jpeg(img, **kw) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, **kw)
    return buf.getvalue()


def _scene(seed=1, base=(150, 95, 60), size=(800, 1000)):
    import random
    r = random.Random(seed)
    im = Image.new("RGB", size, base)
    d = ImageDraw.Draw(im)
    d.ellipse([120, 220, 680, 780], fill=(235, 215, 180))
    for _ in range(25):
        x, y = r.randint(160, 600), r.randint(260, 700)
        d.ellipse([x, y, x + r.randint(20, 70), y + r.randint(15, 45)], fill=(r.randint(120, 200), 80, 40))
    return im


# ───────────────────────── domain/parser.py ─────────────────────────
def test_parse_post_sections_and_titles():
    raw = ("===제목===\n1. 공릉역 돈까스 웨이팅 20분 후기\n2) 공릉 돈까스 맛집\n"
           "===본문===\n안녕하세요 :)\n===해시태그===\n#공릉역돈까스\n===요약카드===\n등심 12,000원")
    p = parse_post(raw)
    assert p["제목목록"] == ["공릉역 돈까스 웨이팅 20분 후기", "공릉 돈까스 맛집"]
    assert p["본문"] == "안녕하세요 :)"
    assert p["해시태그"] == "#공릉역돈까스"
    assert p["요약카드"] == "등심 12,000원"


def test_parse_post_without_markers_uses_whole_text():
    p = parse_post("<think>생각</think>그냥 본문만 왔어요")
    assert p["본문"] == "그냥 본문만 왔어요"
    assert p["제목목록"] == []


BODY = ("도입이에요 <script>alert(1)</script>\n\n[📷 사진: a.jpg - 외관]\n\n▶ 메뉴\n◾ **등심돈까스**\n"
        "· 가격: 12,000원\n- 링크 : https://blog.naver.com/x/1\n[🖼️ 이미지: 요약 카드]\n출처 문장[3]")


def test_body_to_html_clean_uses_editor_safe_tags_only():
    out = body_to_html(BODY, clean=True)
    assert "style=" not in out
    assert "<h3" not in out and "<ul" not in out and "<li" not in out
    assert "<b>▶ 메뉴</b>" in out and "<b>◾ 등심돈까스</b>" in out
    assert '<a href="https://blog.naver.com/x/1">' in out
    assert "<script>" not in out and "&lt;script&gt;" in out          # 원고 속 태그는 글자로


def test_body_to_html_styled_has_headings_lists_and_photo_box():
    out = body_to_html(BODY, mapping={"a.jpg": "01_외관.jpg"}, clean=False)
    assert "<h3" in out and "style=" in out and "<li" in out
    assert "01_외관.jpg" in out                                          # 사진 자리에 ZIP 속 새 이름
    assert "<script>" not in out


def test_body_to_html_embeds_preview_images():
    out = body_to_html("[📷 사진: a.jpg - 외관]", images={"a.jpg": "data:image/jpeg;base64,AAAA"})
    assert '<img src="data:image/jpeg;base64,AAAA"' in out


def test_strip_photo_marks_and_cites():
    s = strip_photo_marks(BODY)
    assert "[📷" not in s and "[🖼️" not in s and "도입이에요" in s
    assert strip_cites("가격은 12,000원이에요[3]. 마감은 11일[3, 4]") == "가격은 12,000원이에요. 마감은 11일"


def test_tidy_line_never_cuts_mid_sentence():
    assert tidy_line("수령할 지점 위치와 상세 픽업 시간을 미리 확인하세요") == "수령할 지점 위치와 상세 픽업 시간을 미리 확인"
    assert tidy_line("남은 케이크 보관을 위해 밀폐 용기를 챙기세요") == "남은 케이크 보관을 위해 밀폐 용기를 챙기기"
    long = tidy_line("아주 긴 문장입니다, " + "가" * 60)
    assert long == "아주 긴 문장입니다" or long.endswith("…")


# ───────────────────────── domain/analyzer.py ─────────────────────────
def test_score_row_rewards_volume_and_low_competition():
    good, grade, ratio = analyzer.score_row(5000, 1000, 1.5)
    bad, grade_bad, _ = analyzer.score_row(100, 100000, 0.8)
    assert good > bad and grade == "S" and grade_bad in ("B", "C")
    assert ratio == 0.2


def test_vacancy_stats_title_match_and_age():
    fresh_targeted = analyzer.vacancy_stats(_days_ago(3, 5, 9, 12, 20, 25, 30, 33, 40, 50), [f"{KW} 후기"] * 10, KW)
    old_untargeted = analyzer.vacancy_stats(_days_ago(100, 150, 200, 250, 300, 120, 90, 400, 60, 180),
                                           ["공릉 맛집 모음"] * 10, KW)
    assert fresh_targeted["제목일치"] == "10/10"
    assert analyzer.vacancy_label(fresh_targeted["빈집점수"]) == "꽉 참"
    assert old_untargeted["빈집점수"] >= analyzer.VACANCY_EMPTY
    assert analyzer.vacancy_label(old_untargeted["빈집점수"]) == "🏚 빈집"
    assert analyzer.vacancy_stats([], [], KW)["빈집점수"] is None


def test_quality_check_counts_photos_tone_and_blanks():
    body = ("공릉역 돈까스 다녀왔어요. 이야기꽃이 피었어요.\n[📷 사진: a.jpg - 외관]\n[📷 사진: b.jpg - 메뉴]\n"
            "[📷 사진: c.jpg - 등심]\n[📷 사진: d.jpg - 단면]\n가격은 [✍️ 직접 확인] 이에요. 공릉역 돈까스 추천해요.")
    q = analyzer.quality_check(body, KW, 4)
    assert q["사진 표시"] == 4
    assert q["사진 최대 연속"] >= 3
    assert q["직접 채울 빈칸"]
    assert any("이야기꽃" in t for t in q["AI 말투"])
    assert q["키워드 반복"] >= 2


def test_title_ctr_flags_cutline_front_keyword_numbers_and_ads():
    good = analyzer.title_ctr(f"{KW} 웨이팅 20분 등심 후기", KW)
    bad = analyzer.title_ctr("두꺼운 등심이 최고! 역대급 대박 맛집 " + KW + " 솔직 방문 후기 정리", KW)
    assert good["front"] and good["num"] and not good["ads"] and not good["cut"]
    assert not bad["front"] and bad["cut"] and {"최고", "역대급", "대박"} <= set(bad["ads"])
    assert good["score"] > bad["score"]


def test_readiness_scores_better_post_higher():
    weak = {"본문": "짧은 글", "제목목록": ["제목"], "해시태그": ""}
    body = "\n".join([f"{KW} 다녀왔어요. 등심이 두툼하고 바삭했어요 :)"] * 40 +
                     [f"[📷 사진: {i}.jpg - 사진{i}]" for i in range(10)])
    strong = {"본문": body, "제목목록": [f"{KW} 웨이팅 20분 후기"] * 5, "해시태그": "#공릉역돈까스 #공릉맛집 #돈까스"}
    s_weak, items = analyzer.readiness(weak, KW, analyzer.quality_check(weak["본문"], KW, 10), 10)
    s_strong, _ = analyzer.readiness(strong, KW, analyzer.quality_check(strong["본문"], KW, 10), 10)
    assert 0 <= s_weak < s_strong <= 100
    assert all(len(it) == 3 for it in items)


def test_upcoming_events_include_lunar_holidays():
    names = [e["name"] for e in analyzer.upcoming_events(date(2027, 1, 20), weeks=4)]
    assert "설날" in names
    chuseok = [e for e in analyzer.upcoming_events(date(2028, 9, 15), weeks=4) if e["name"] == "추석"]
    assert chuseok and chuseok[0]["date"] == date(2028, 10, 3)
    bok = [e for e in analyzer.upcoming_events(date(2027, 7, 1), weeks=8) if "복" in e["name"]]
    assert [e["date"] for e in bok] == [date(2027, 7, 20), date(2027, 7, 30), date(2027, 8, 9)]


def test_match_published_pairs_drafts_with_rss():
    posts = [{"id": "1", "status": "초안", "keyword": KW, "title": "공릉역 돈까스 웨이팅 후기", "titles": []},
             {"id": "2", "status": "발행 완료", "keyword": "성수 카페", "title": "성수 카페", "url": "https://x/9"},
             {"id": "3", "status": "사진 넣는 중", "keyword": "노량진 방어회", "title": "노량진 방어회 가격"}]
    rss = [{"title": "공릉역 돈까스 다녀왔어요", "link": "https://blog.naver.com/me/1"},
           {"title": "전혀 다른 글", "link": "https://blog.naver.com/me/2"}]
    m = analyzer.match_published(posts, rss)
    assert [x["post_id"] for x in m] == ["1"] and m[0]["link"].endswith("/1")


# ───────────────────────── services/media.py ─────────────────────────
def test_dhash_groups_similar_shots_and_picks_sharpest():
    base = _scene(1)
    items = [media.PhotoItem("a_sharp.jpg", _jpeg(base)),
             media.PhotoItem("a_blur.jpg", _jpeg(base.filter(ImageFilter.GaussianBlur(5)))),
             media.PhotoItem("a_shift.jpg", _jpeg(base.crop((8, 0, 800, 1000)).resize((800, 1000)))),
             media.PhotoItem("other_color.jpg", _jpeg(_scene(7, base=(60, 90, 120))))]
    info = media.analyze_photos(items)
    gid = info["a_sharp.jpg"]["group_id"]
    assert gid is not None and info["a_blur.jpg"]["group_id"] == gid and info["a_shift.jpg"]["group_id"] == gid
    assert not info["a_blur.jpg"]["is_best"]
    assert sum(info[n]["is_best"] for n in ("a_sharp.jpg", "a_blur.jpg", "a_shift.jpg")) == 1
    assert info["other_color.jpg"]["group_id"] is None and info["other_color.jpg"]["is_best"]


def test_hamming_and_group_similar_no_chaining():
    groups = media.group_similar({"a": 0b0000, "b": 0b0111, "c": 0b111111})   # a~b 3, b~c 3, a~c 6+
    assert media.hamming(0b1010, 0b0101) == 4
    assert ["a", "b"] in groups or ["a", "b", "c"] in groups


def test_process_photo_strips_gps_and_resizes():
    exif = Image.Exif()
    exif[0x0110] = "iPhone"
    exif.get_ifd(0x8769)[36867] = "2026:12:01 12:00:00"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (37.0, 30.0, 0.0)
    data = _jpeg(Image.new("RGB", (2000, 1500), "orange"), exif=exif.tobytes())
    assert 0x8825 in Image.open(io.BytesIO(data)).getexif()
    out, ext = media.process_photo(data, "a.jpg", strip_gps=True, width=966, tone_preset="실내 맛집 톤업",
                                   blur_bottom=True)
    im = Image.open(io.BytesIO(out))
    assert ext == "jpg" and im.size == (966, round(1500 * 966 / 2000))
    assert 0x8825 not in im.getexif()
    assert im.getexif().get_ifd(0x8769).get(36867) == "2026:12:01 12:00:00"   # 촬영 시각은 남겨요


def test_process_photo_without_options_returns_original():
    data = _jpeg(Image.new("RGB", (100, 100), "white"))
    assert media.process_photo(data, "a.jpg", strip_gps=False) == (data, "jpg")


def test_make_collage_2up_size():
    a = Image.new("RGB", (900, 1200), "red")
    b = _jpeg(Image.new("RGB", (1600, 900), "blue"))
    out = Image.open(io.BytesIO(media.make_collage_2up(a, b, width=966, gap=12)))
    cell_w = (966 - 3 * 12) // 2
    assert out.size == (966, round(cell_w * 4 / 3) + 24)
    assert out.getpixel((12 + 5, 12 + 5))[0] > 200 and out.getpixel((966 - 20, 100))[2] > 200


def test_apply_tone_changes_pixels_and_blur_bottom_only():
    im = _scene(3)
    toned = media.apply_tone(im, "밝은 카페·디저트")
    assert toned.size == im.size and toned.tobytes() != im.tobytes()
    blurred = media.blur_bottom_area(im)
    top_box = (0, 0, im.width, int(im.height * 0.6))
    assert blurred.crop(top_box).tobytes() == im.crop(top_box).tobytes()
    assert blurred.tobytes() != im.tobytes()
