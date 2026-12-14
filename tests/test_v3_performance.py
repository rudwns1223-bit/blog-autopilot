"""v3.0 Phase 6 — 성과 분석 (입력한 값만, 인과 단정 없음)"""
from datetime import date

from domain.performance import (apply_csv, compare, parse_csv, renewal_candidates, table, title_type, top_traits)


def post(i, title, kind="방문 후기", views30=None, body_len=1000, photos=5, ranks=None, published="2026-06-01", url=""):
    body = "가" * body_len + "\n" + "\n".join("[📷 사진: a.jpg]" for _ in range(photos))
    return {"id": str(i), "title": title, "kind": kind, "status": "발행 완료", "body": body, "keyword": "k",
            "published": published, "ranks": ranks or [], "url": url,
            "perf": {"views_30": views30} if views30 is not None else {}}


def test_title_types():
    assert title_type("공릉 맛집 어디가 좋을까?") == "질문형"
    assert title_type("크리스마스 케이크 예약 총정리") == "정보정리형"
    assert title_type("성수 카페 BEST 5") == "리스트형"
    assert title_type("공릉 돈까스 12,000원 등심") == "숫자 포함 후기형"


def test_no_fabricated_values_and_small_groups_not_compared():
    rows = table([post(1, "a"), post(2, "b?", views30=100)])
    assert rows[0]["30일 조회수"] is None and rows[1]["30일 조회수"] == 100
    g = compare(rows, "30일 조회수", "제목 유형")
    assert all(x["중앙값"] is None for x in g)                  # 3편 미만 → 비교 안 함
    assert top_traits(rows, "30일 조회수") == []


def test_top_traits_and_renewal():
    ps = [post(i, f"정리 {i} 총정리", kind="정보성 글", views30=1000 + i, body_len=3000) for i in range(3)] + \
         [post(10 + i, f"후기 {i}", views30=50 + i) for i in range(6)]
    notes = top_traits(table(ps), "30일 조회수")
    assert notes and "정보정리형" in " ".join(notes)
    drop = post(99, "x", ranks=[{"date": "2026-07-01", "rank": 3}, {"date": "2026-11-01", "rank": 40}])
    old_info = post(98, "y", kind="정보성 글", published="2026-01-01")
    old_info["body"] += "\n가격 60만원"
    rc = {r["id"]: r["이유"] for r in renewal_candidates([drop, old_info], today=date(2026, 12, 14))}
    assert "순위" in rc["99"] and "가격" in rc["98"]


def test_csv_import_matches_by_url_then_title():
    ps = [post(1, "공릉 돈까스 후기", url="https://blog.naver.com/noori_world/223000000001"), post(2, "성수 카페 BEST 5")]
    raw = ("주소,제목,조회수,30일,수익\n"
           "https://m.blog.naver.com/noori_world/223000000001,,1234,800,\"1,200\"\n"
           ",성수 카페 BEST 5,99,,\n,없는 글,1,1,1\n").encode("utf-8-sig")
    n, miss = apply_csv(ps, parse_csv(raw))
    assert n == 2 and miss == ["없는 글"]
    assert ps[0]["perf"]["views"] == 1234 and ps[0]["perf"]["revenue"] == 1200 and ps[1]["perf"]["views"] == 99
    assert "views_30" not in ps[1]["perf"]                        # 빈칸은 비워 둠 (0으로 채우지 않음)
