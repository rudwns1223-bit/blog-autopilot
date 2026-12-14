"""
domain/compare.py — 🧪 v2.1 vs v3.0 비교 (같은 사진·메모)
두 원고를 같은 규칙 지표로 나란히 재요. AI 평가는 쓰지 않아요(같은 잣대, 추가 비용 없음).
"""
from domain.quality import block_pattern, content_quality, experience_risks, naturalness_report
from domain.storyline import photo_usage


def metrics(post: dict, kw: str, ctx: dict) -> dict:
    body = post.get("본문", "")
    nat = naturalness_report(body, kw, ctx.get("recent_intros"), ctx.get("recent_closings"))
    pat = block_pattern(body)
    n_p = pat.count("P")
    usage = photo_usage(body, ctx.get("photo_names") or []) if ctx.get("photo_names") else None
    q = content_quality(post, kw, {**ctx, "photo_usage": usage})
    return {
        "글자수(공백 제외)": len("".join(body.split())),
        "자연스러움 문제 수": len(nat["issues"]),
        "문제 종류": ", ".join(i["type"] for i in nat["issues"]) or "-",
        "사진 바로 뒤 설명 비율": f"{round(pat.count('PT') * 100 / n_p)}%" if n_p else "-",
        "근거 없는 경험 서술": sum(len(r["sentences"]) for r in experience_risks(body, ctx.get("evidence", ""))),
        "빠진·중복 사진": (f"{len(usage['missing'])} / {len(usage['duplicate'])}" if usage else "-"),
        "콘텐츠 품질(규칙만)": q["total"],
    }


def compare_versions(old: dict, new: dict, kw: str, ctx: dict) -> list:
    a, b = metrics(old, kw, ctx), metrics(new, kw, ctx)
    return [{"지표": k, "v2.1": a[k], "v3.0": b[k]} for k in a]
