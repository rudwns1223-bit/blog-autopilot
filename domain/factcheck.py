"""
domain/factcheck.py — 원고 숫자 사실 확인 (v3.0)
v2.1은 여러 자료에 '흩어진' 숫자를 모아서 맞으면 확인으로 봤어요(오탐). v3.0은
  - 한 자료 안에 [가게 이름(지점) + 그 줄의 숫자·단위]가 함께 있어야 '확인됨'
  - 일부 숫자만 한 자료에서 맞으면 '일부 확인', 같은 가게·같은 항목인데 값이 다르면 '상충'
  - 근거가 없으면 '확인 불가' — 절대 값을 채워 넣지 않아요
  - AI 판정도 인용한 자료로 다시 검사해서, 자료가 뒷받침하지 않으면 낮춰요
"""
import re

STATUSES = ["확인됨", "일부 확인", "상충", "확인 불가", "일반"]
LEGACY = {"확인": "확인됨", "다름": "상충", "못찾음": "확인 불가"}
ICON = {"확인됨": "✅", "일부 확인": "🟡", "상충": "⚠️", "확인 불가": "❓", "일반": "💬"}
GENERIC = {"가격", "원", "기준", "정도", "이상", "이하", "약", "최대", "최소", "매장", "메뉴", "예약", "마감", "판매", "케이크",
           "맛집", "후기", "오늘", "이번", "올해", "기간", "시간", "영업", "확인", "필요"}


def normalize_status(s: str) -> str:
    return LEGACY.get(s, s if s in STATUSES else "확인 불가")


def info_type(line: str) -> str:
    if re.search(r"\d[\d,]*\s?(만\s?)?원", line):
        return "가격"
    if re.search(r"\d{1,2}월\s?\d{1,2}일|\d{1,2}/\d{1,2}", line):
        return "날짜"
    if re.search(r"\d{1,2}(시|:\d{2})", line):
        return "시간"
    if re.search(r"주차", line):
        return "주차"
    return "기타"


def num_tokens(text: str) -> set:
    """비교용 숫자 표기: 60만원=600000원, 12월 20일=12/20, 오후 3시=15시, 3개, 10% …"""
    toks = set()
    for m in re.finditer(r"(\d[\d,]*)\s?(만)?\s?(천)?\s?원", text):
        v = int(m.group(1).replace(",", "")) * (10000 if m.group(2) else 1000 if m.group(3) else 1)
        toks.add(f"{v}원")
    for m in re.finditer(r"(\d{1,2})월\s?(\d{1,2})일", text):
        toks.add(f"{int(m.group(1))}/{int(m.group(2))}")
    for m in re.finditer(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])", text):
        toks.add(f"{int(m.group(1))}/{int(m.group(2))}")
    for m in re.finditer(r"(오후\s?)?(\d{1,2})\s?시(?!간)", text):
        h = int(m.group(2)) + (12 if m.group(1) and int(m.group(2)) < 12 else 0)
        toks.add(f"{h}시")
    for m in re.finditer(r"(\d{1,2}):(\d{2})", text):
        toks.add(f"{int(m.group(1))}시" if m.group(2) == "00" else f"{int(m.group(1))}:{m.group(2)}")
    for m in re.finditer(r"(\d+)\s?(개|명|%|인분|대)", text):
        toks.add(f"{m.group(1)}{m.group(2)}")
    return toks


def _unit(tok: str) -> str:
    return re.sub(r"[\d:/]", "", tok) or ("날짜" if "/" in tok else "시각")


def split_name(name: str) -> tuple:
    """'데모돈까스 공릉점' → ({'데모돈까스'}, '공릉점')"""
    name = re.sub(r"[()\[\]]", " ", name or "")
    branch = next((w for w in name.split() if len(w) >= 3 and w.endswith("점")), "")
    base = {w for w in name.split() if len(w) >= 2 and w != branch}
    if not base and branch:
        base = {branch[:-1]}
    return base, branch


def name_ok(text: str, name: str) -> bool:
    """자료가 '이 가게(이 지점)' 이야기인지: 가게 이름이 있고, 다른 지점 이름만 있으면 아님"""
    base, branch = split_name(name)
    t = (text or "").replace(" ", "")
    if base and not any(b.replace(" ", "") in t for b in base):
        return False
    if branch:
        others = {w for w in re.findall(r"[가-힣A-Za-z]{1,8}점", text or "") if w != branch and len(w) >= 3}
        if branch.replace(" ", "") not in t and others:
            return False
    return True


def _words(s: str) -> set:
    return {w for w in re.findall(r"[가-힣A-Za-z]{2,}", s or "") if w not in GENERIC}


def match_line(line: str, name: str, snippets: list) -> dict:
    """규칙 대조 1줄 → {status, src, note} 또는 None(숫자가 없거나 판단 불가 → AI에게)"""
    lt = num_tokens(line)
    if not lt:
        return None
    best_full, best_part, conflict = None, (0, None), None
    words = _words(line) - split_name(name)[0]
    for i, sn in enumerate(snippets):
        text = f"{sn.get('title', '')} {sn.get('desc', '')}"
        if not name_ok(text, name):
            continue
        st = num_tokens(text)
        hit = lt & st
        if hit == lt:
            best_full = i
            break
        if len(hit) > best_part[0]:
            best_part = (len(hit), i, hit)
        same_unit_diff = {t for t in st if _unit(t) in {_unit(x) for x in lt}} - lt
        if not hit and same_unit_diff and words & _words(text) and conflict is None:
            conflict = (i, sorted(same_unit_diff)[:3])
    if best_full is not None:
        return {"status": "확인됨", "src": best_full, "note": "같은 자료에 가게 이름과 숫자가 함께 있음"}
    if best_part[0]:
        miss = sorted(lt - best_part[2])
        return {"status": "일부 확인", "src": best_part[1], "note": f"확인 안 된 값: {', '.join(miss)}"}
    if conflict:
        return {"status": "상충", "src": conflict[0], "note": f"자료 값: {', '.join(conflict[1])}"}
    return None


def guard_ai(line: str, status: str, name: str, snippet: dict) -> tuple:
    """AI가 '확인됨'이라 했어도 인용 자료에 가게 이름·숫자가 없으면 낮춰요 → (상태, 메모)"""
    status = normalize_status(status)
    if status != "확인됨":
        return status, ""
    if not snippet:
        return "확인 불가", "AI가 근거 자료를 대지 못함"
    text = f"{snippet.get('title', '')} {snippet.get('desc', '')}"
    lt, st = num_tokens(line), num_tokens(text)
    if not name_ok(text, name):
        return ("일부 확인" if lt and lt & st else "확인 불가"), "인용 자료가 이 가게 이야기인지 확인 못 함"
    if lt and not lt <= st:
        return ("일부 확인" if lt & st else "확인 불가"), "인용 자료에 숫자가 다 있지 않음"
    return "확인됨", ""


def summarize(results: dict) -> dict:
    cnt = {s: 0 for s in STATUSES}
    for v in results.values():
        cnt[normalize_status(v.get("status", ""))] += 1
    return cnt


def publish_blockers(results: dict) -> list:
    """발행 전 꼭 볼 줄: 상충·확인 불가 (가격·날짜·시간)"""
    return [l for l, v in results.items() if normalize_status(v.get("status", "")) in ("상충", "확인 불가")
            and info_type(l) in ("가격", "날짜", "시간")]
