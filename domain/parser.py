"""
domain/parser.py — AI 답 → 원고 구조 / 본문 → 발행용 서식
- parse_post: ===제목=== 같은 구역 나누기
- 표·이미지 기획표·섹션 카드 내용 뽑기
- 사진 표시 순서, 출처 번호 제거, 스마트에디터 붙여넣기용 HTML
"""
import html
import re

from config import C


def extract_tables(body: str) -> list:
    """본문 속 마크다운 표만 뽑아서 미리보기용으로"""
    tables, cur = [], []
    for line in body.splitlines():
        if line.strip().startswith("|") and line.strip().endswith("|"):
            cur.append(line.strip())
        else:
            if len(cur) >= 2:
                tables.append("\n".join(cur))
            cur = []
    if len(cur) >= 2:
        tables.append("\n".join(cur))
    return tables


def short(text: str, n: int) -> str:
    """n글자 안에서 띄어쓰기 기준으로 자르기"""
    text = text.strip()
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0]
    return (cut if len(cut) >= n // 2 else text[:n]).strip()


def parse_image_plan(text: str) -> list:
    """===이미지기획=== → [{no, where, kind, what, how, prompt}] (영문 프롬프트는 무드 사진·썸네일만)"""
    rows = []
    for line in (text or "").splitlines():
        if "|" not in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or cells[0] in ("번호", "No", "#") or set(cells[0]) <= set("-: "):
            continue
        cells += [""] * (6 - len(cells))
        prompt = cells[5] if cells[5] not in ("-", "—", "") and re.search(r"[A-Za-z]{4,}", cells[5]) else ""
        rows.append({"no": cells[0], "where": cells[1], "kind": cells[2], "what": cells[3], "how": cells[4],
                     "prompt": prompt})
    return rows


def section_cards(body: str) -> list:
    """▶ 소제목마다 [(카드 제목, 핵심 줄 최대 5개)] — 매장명(◾)이나 목록에서 뽑아요"""
    out, title, lines = [], None, []

    def flush():
        if title and lines:
            out.append((title, lines[:5]))

    for raw in body.splitlines():
        t = raw.strip()
        if t.startswith("▶"):
            flush()
            head = t.lstrip("▶ ").strip()
            title, lines = (head.split(":")[0] if ":" in head else head)[:22], []
            continue
        if t.startswith("☑️"):
            flush()
            title, lines = "방문 전 체크리스트", []
            continue
        if title is None or not t or t.startswith(("[🖼️", "[📷", "❓", "Q.", "A.")):
            continue
        if t.startswith("◾"):
            name = re.sub(r"\s*\(.*?\)", "", t.lstrip("◾ ").replace("**", "")).strip()
            lines.append(short(name, 16))
        elif t.startswith(("· 가격", "- 가격", "· 예약 마감", "- 예약 마감")) and lines and " · " not in lines[-1]:
            prices = re.findall(r"\d[\d,]*\s?원", t)
            if prices:
                vals = sorted(int(re.sub(r"\D", "", p_)) for p_ in prices)
                lines[-1] += f" · {vals[0]:,}원~" if len(vals) > 1 else f" · {vals[0]:,}원"
            else:
                m_ = re.search(r"\d{1,2}월\s?\d{1,2}일", t)
                if m_:
                    lines[-1] += f" · {m_.group(0)} 마감"
        elif re.match(r"^(\d+\.|☑|-|·)\s?", t) and title == "방문 전 체크리스트":
            lines.append(short(re.sub(r"^(\d+\.|☑|-|·)\s?", "", t), 20))
    flush()
    return out[:6]


def parse_post(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # 추론형 모델 대비
    parts = {"제목": "", "본문": "", "해시태그": "", "차별화포인트": "", "요약카드": "", "참고자료": "", "수정내역": "", "이미지기획": ""}
    pattern = r"===\s*(제목|본문|해시태그|차별화포인트|요약카드|참고자료|수정내역|이미지기획)\s*==="
    pieces = re.split(pattern, text)
    for i in range(1, len(pieces) - 1, 2):
        parts[pieces[i]] = pieces[i + 1].strip()
    if not parts["본문"]:
        parts["본문"] = text.strip()
    titles = [re.sub(r"^\s*\d+[.)]\s*", "", t).strip()
              for t in parts["제목"].splitlines() if t.strip()]
    parts["제목목록"] = titles
    return parts


PHOTO_RE = re.compile(r"\[📷 사진:\s*([^\]]+?)\]")


def photo_order(body: str, names: list) -> list:
    """본문에 나온 순서대로 [(번호, 원래파일명, 설명)] — 업로드 파일명과 맞는 것만"""
    out, seen = [], set()
    for m in PHOTO_RE.finditer(body):
        inner = m.group(1)
        fname, _, desc = inner.partition(" - ")
        fname = fname.strip()
        match = next((n for n in names if n == fname or n.rsplit(".", 1)[0] == fname.rsplit(".", 1)[0]), None)
        if match and match not in seen:
            seen.add(match)
            out.append((len(out) + 1, match, desc.strip()))
    return out


CITE_RE = re.compile(r"\s?\[\d+(?:\s*,\s*\d+)*\]")


def strip_cites(text: str) -> str:
    """본문 속 출처 번호 [3], [3, 4] 지우기 (발행용)"""
    return CITE_RE.sub("", text)


def body_to_html(body: str, mapping: dict = None) -> str:
    """원고 텍스트 → 스마트에디터에 붙여넣기 좋은 서식 HTML"""
    mapping = mapping or {}
    ink, accent, muted = C["ink"], C["accent"], C["muted"]
    out, in_list = [], False

    def inline(t: str) -> str:
        t = html.escape(t)
        t = re.sub(r"\[✍️([^\]]*)\]", r'<span style="background:#FFF1B8;padding:1px 4px;border-radius:4px;">✍️\1</span>', t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"(https?://[^\s<\"']+)", rf'<a href="\1" style="color:{accent};">\1</a>', t)   # 링크는 눌리게
        return t

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            close_list()
            continue
        m = PHOTO_RE.fullmatch(line)
        if m:
            close_list()
            fname, _, desc = m.group(1).partition(" - ")
            label = mapping.get(fname.strip(), fname.strip())
            out.append(f'<p style="text-align:center;color:{muted};font-size:13px;border:1px dashed #E8DCC8;'
                       f'padding:14px;border-radius:8px;">📷 {html.escape(label)}<br>{html.escape(desc.strip())}</p>')
            continue
        if line.startswith("[📷 추가 사진 후보") or line.startswith("[🖼️"):
            close_list()
            out.append(f'<p style="color:{muted};font-size:13px;">{html.escape(line)}</p>')
            continue
        if line.startswith("▶"):
            close_list()
            out.append(f'<h3 style="font-size:20px;font-weight:700;color:{ink};margin:28px 0 10px;'
                       f'border-left:4px solid {accent};padding-left:10px;">{inline(line.lstrip("▶ ").strip())}</h3>')
            continue
        if line.startswith(("📌", "❓", "☑️", "📍")):
            close_list()
            out.append(f'<p style="font-size:17px;font-weight:700;color:{accent};margin:22px 0 6px;">{inline(line)}</p>')
            continue
        if line.startswith(("Q.", "Q ")):
            close_list()
            out.append(f'<p style="font-weight:700;margin:12px 0 2px;">{inline(line)}</p>')
            continue
        if line.startswith("◾"):
            close_list()
            out.append(f'<p style="font-size:17px;font-weight:700;color:{ink};margin:18px 0 4px;">'
                       f'◾ {inline(line.lstrip("◾ ").replace("**", ""))}</p>')
            continue
        if line.startswith(("· ", "- ", "• ", "☑", "✔")) or re.match(r"^\d+\.\s", line):
            if not in_list:
                out.append('<ul style="margin:4px 0 4px 18px;">')
                in_list = True
            item = re.sub(r"^(\d+\.\s|[·\-•☑✔]\s?)", "", line).strip()
            out.append(f"<li style=\"line-height:1.8;\">{inline(item)}</li>")
            continue
        if line.startswith("|"):
            close_list()
            out.append(f'<p style="font-family:monospace;font-size:13px;">{html.escape(line)}</p>')
            continue
        close_list()
        out.append(f'<p style="font-size:16px;line-height:1.9;color:{ink};margin:6px 0;">{inline(line)}</p>')
    close_list()
    return "\n".join(out)
