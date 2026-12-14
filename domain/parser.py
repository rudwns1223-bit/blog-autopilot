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


def tidy_line(text: str, limit: int = 40) -> str:
    """카드용 문장 다듬기: '…를 미리 확인하세요' → '… 확인', 너무 길면 쉼표 앞에서 끊고 '…'
    (글자 수로 중간을 자르지 않아요 — 카드에서 2줄까지 줄바꿈해요)"""
    t = re.sub(r"\*\*|\[\d+\]|\[✍️[^\]]*\]", "", text or "").strip()
    t = re.sub(r"(확인|체크|준비|예약|문의|추천|이용)(?:해\s?두세요|해\s?주세요|하세요|해요|하기|하는\s?게\s?좋아요|하시길|"
               r"하시는\s?걸\s?추천해요|필수)[.!~]*$", r"\1", t)
    t = re.sub(r"(챙기|챙겨)(?:세요|\s?주세요|\s?두세요|요)[.!~]*$", "챙기기", t)
    t = re.sub(r"(하는\s?게\s?좋아요|하는\s?것이\s?좋아요|하시면\s?돼요|하세요|해\s?주세요|해요|좋아요|이에요|예요|입니다|"
               r"됩니다|돼요)[.!~]*$", "", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.")
    if len(t) > limit:
        head = re.split(r",\s|\s-\s|;\s", t)[0]
        t = head if 8 <= len(head) <= limit else short(t, limit - 1) + "…"
    return t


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
            lines.append(tidy_line(name, 22))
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
            lines.append(tidy_line(re.sub(r"^(\d+\.|☑|-|·)\s?", "", t), 40))
    flush()
    return out[:6]


def parse_post(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # 추론형 모델 대비
    parts = {"제목": "", "본문": "", "해시태그": "", "차별화포인트": "", "요약카드": "", "참고자료": "", "수정내역": "",
             "이미지기획": "", "확인후보": "", "기획메모": ""}
    pattern = r"===\s*(제목|본문|해시태그|차별화포인트|요약카드|참고자료|수정내역|이미지기획|확인후보|기획메모)\s*==="
    pieces = re.split(pattern, text)
    for i in range(1, len(pieces) - 1, 2):
        parts[pieces[i]] = pieces[i + 1].strip()
    if not parts["본문"]:
        parts["본문"] = text.strip()
    titles = [re.sub(r"^\s*\d+[.)]\s*", "", t).strip()
              for t in parts["제목"].splitlines() if t.strip()]
    parts["제목목록"] = titles
    parts["본문"] = publishable_body(parts["본문"])
    return parts


INTERNAL_LINE = re.compile(r"^\s*(\[(내부|검수|확인\s?후보|기획|분석|AI)[^\]]*\]|※\s?(검수|AI|내부)|\((AI|검수|내부)\s)")


def publishable_body(body: str) -> str:
    """발행용 본문에 AI 내부 메모·검수 표시가 섞여 들어오면 그 줄만 빼요 (사진 자리·[✍️] 빈칸은 그대로)"""
    lines = [l for l in (body or "").splitlines() if not INTERNAL_LINE.match(l)]
    return "\n".join(lines).strip()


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


def strip_photo_marks(body: str) -> str:
    """[📷 사진: …] · [🖼️ 이미지: …] · [📷 추가 사진 후보] 줄 빼기 (사진은 에디터에서 따로 넣을 때)"""
    out = [l for l in body.splitlines() if not l.strip().startswith(("[📷", "[🖼️"))]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def body_to_html(body: str, mapping: dict = None, clean: bool = False, images: dict = None) -> str:
    """원고 텍스트 → 스마트에디터에 붙여넣기 좋은 HTML
    clean=True  : 스마트에디터 ONE 호환 태그만(p·b·br·a), 색·여백 스타일 없이 → 붙여넣은 뒤 에디터 서식이 깨지지 않아요
    images      : {원래 파일명: 이미지 주소(data URI)} → 사진 자리에 실제 사진 (모바일 미리보기용)"""
    mapping = mapping or {}
    images = images or {}
    ink, accent, muted = C["ink"], C["accent"], C["muted"]
    out, in_list = [], False

    def inline(t: str) -> str:
        t = html.escape(t)
        if clean:
            t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
            return re.sub(r"(https?://[^\s<\"']+)", r'<a href="\1">\1</a>', t)
        t = re.sub(r"\[✍️([^\]]*)\]", r'<span style="background:#FFF1B8;padding:1px 4px;border-radius:4px;">✍️\1</span>', t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"(https?://[^\s<\"']+)", rf'<a href="\1" style="color:{accent};">\1</a>', t)   # 링크는 눌리게
        return t

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    def para(text_html: str, style: str = ""):
        out.append(f"<p>{text_html}</p>" if clean or not style else f'<p style="{style}">{text_html}</p>')

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            close_list()
            if clean:
                out.append("<p><br></p>")                     # 에디터에서 문단 사이 빈 줄
            continue
        m = PHOTO_RE.fullmatch(line)
        if m:
            close_list()
            fname, _, desc = m.group(1).partition(" - ")
            fname = fname.strip()
            label = mapping.get(fname, fname)
            if images.get(fname):
                out.append(f'<figure style="margin:14px 0;"><img src="{images[fname]}" style="width:100%;border-radius:4px;">'
                           f'<figcaption style="text-align:center;color:{muted};font-size:12px;margin-top:4px;">'
                           f'{html.escape(desc.strip() or label)}</figcaption></figure>')
            elif clean:
                para(f"[📷 {html.escape(label)}{(' - ' + html.escape(desc.strip())) if desc.strip() else ''}]")
            else:
                out.append(f'<p style="text-align:center;color:{muted};font-size:13px;border:1px dashed #E8DCC8;'
                           f'padding:14px;border-radius:8px;">📷 {html.escape(label)}<br>{html.escape(desc.strip())}</p>')
            continue
        if line.startswith("[📷 추가 사진 후보") or line.startswith("[🖼️"):
            close_list()
            para(html.escape(line), f"color:{muted};font-size:13px;")
            continue
        if line.startswith("▶"):
            close_list()
            title = inline(line.lstrip("▶ ").strip())
            if clean:
                para(f"<b>▶ {title}</b>")
            else:
                out.append(f'<h3 style="font-size:20px;font-weight:700;color:{ink};margin:28px 0 10px;'
                           f'border-left:4px solid {accent};padding-left:10px;">{title}</h3>')
            continue
        if line.startswith(("📌", "❓", "☑️", "📍")):
            close_list()
            para(f"<b>{inline(line)}</b>" if clean else inline(line), f"font-size:17px;font-weight:700;color:{accent};margin:22px 0 6px;")
            continue
        if line.startswith(("Q.", "Q ")):
            close_list()
            para(f"<b>{inline(line)}</b>" if clean else inline(line), "font-weight:700;margin:12px 0 2px;")
            continue
        if line.startswith("◾"):
            close_list()
            name = inline(line.lstrip("◾ ").replace("**", ""))
            para(f"<b>◾ {name}</b>" if clean else f"◾ {name}", f"font-size:17px;font-weight:700;color:{ink};margin:18px 0 4px;")
            continue
        if line.startswith(("· ", "- ", "• ", "☑", "✔")) or re.match(r"^\d+\.\s", line):
            if clean:                                          # 에디터 목록 서식 대신 '· ' 줄로 (붙여넣기 호환성)
                bullet = re.match(r"^(\d+\.\s|[·\-•☑✔]\s?)", line).group(1).strip()
                item = line[len(re.match(r"^(\d+\.\s|[·\-•☑✔]\s?)", line).group(1)):].strip()
                para(f"{html.escape(bullet if bullet[0].isdigit() or bullet in ('☑', '✔') else '·')} {inline(item)}")
                continue
            if not in_list:
                out.append('<ul style="margin:4px 0 4px 18px;">')
                in_list = True
            item = re.sub(r"^(\d+\.\s|[·\-•☑✔]\s?)", "", line).strip()
            out.append(f"<li style=\"line-height:1.8;\">{inline(item)}</li>")
            continue
        if line.startswith("|"):
            close_list()
            para(html.escape(line), "font-family:monospace;font-size:13px;")
            continue
        close_list()
        para(inline(line), f"font-size:16px;line-height:1.9;color:{ink};margin:6px 0;")
    close_list()
    html_out = "\n".join(out)
    if clean:
        html_out = re.sub(r"(<p><br></p>\n?){2,}", "<p><br></p>\n", html_out)
    return html_out
