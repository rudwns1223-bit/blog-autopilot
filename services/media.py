"""
services/media.py — 사진·이미지 처리 (Pillow)
- prepare_images: 업로드 사진 → AI 전송용 JPEG(base64). 파일명+크기+해시로 캐시해 리런마다 다시 줄이지 않아요.
- 한글 폰트: assets/fonts → 시스템 폰트 순서로 찾고, 못 찾으면 font_status()로 화면에 안내
- 에디토리얼 요약 카드 / 매거진 썸네일 (같은 입력이면 캐시)
- 사진 순서 ZIP(옵션: GPS 삭제 · 966px · 워터마크), 이미지 카드 ZIP
- 아이폰 HEIC/HEIF (pillow-heif 있을 때), EXIF 촬영 시각 정렬
"""
import base64
import functools
import hashlib
import io
import re
import zipfile
from pathlib import Path

import streamlit as st

from config import C

try:                                    # 아이폰 HEIC/HEIF 사진 열기 (pillow-heif가 있을 때만)
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF_OK = True
except Exception:
    HEIF_OK = False

PHOTO_TYPES = ["jpg", "jpeg", "png", "webp", "heic", "heif"]
NAVER_WIDTH = 966                       # 네이버 블로그 본문 최적 폭

ASSET_FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
SYSTEM_FONTS = [
    "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",   # Streamlit Cloud: packages.txt의 fonts-nanum
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf",           # 내 PC(윈도우)에서 실행할 때
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",                              # 맥에서 실행할 때
]


# ════════════════════════════════════════════════════════════════
# AI 전송용 사진 전처리 (캐시)
# ════════════════════════════════════════════════════════════════
@st.cache_data(show_spinner=False, max_entries=256)
def _prep_one(name: str, size: int, digest: str, _data: bytes, max_side: int = 1600, quality: int = 85):
    """사진 1장 → (파일명, base64 JPEG). _data는 캐시 키에서 빼고 name·size·digest로만 구분해요."""
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(_data))).convert("RGB")
        im.thumbnail((max_side, max_side))   # 메뉴판·키오스크·안내문 글자가 뭉개지지 않게
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality)
        return name, base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return None


@st.cache_data(show_spinner=False, max_entries=256)
def _thumb(name: str, digest: str, _data: bytes, width: int = 720) -> str:
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(_data))).convert("RGB")
        im.thumbnail((width, width * 3))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=72)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def thumb_data_uri(name: str, data: bytes) -> str:
    """모바일 미리보기용 작은 사진 (data URI, 같은 사진은 캐시)"""
    return _thumb(name, file_digest(data), data)


def file_digest(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def prepare_images(files, max_side: int = 1600, quality: int = 85) -> list:
    """업로드 사진 → 긴 변 1600px·품질 85 JPEG(base64) 목록. 같은 사진은 다시 처리하지 않아요.
    고품질 작성의 사진 분석은 1024px·80으로 보내요(메뉴판 글자는 읽히고 전송량은 절반 이하)."""
    out = []
    for f in files or []:
        try:
            data = f.getvalue()
        except Exception:
            continue
        got = _prep_one(f.name, len(data), file_digest(data), data, max_side, quality)
        if got:
            out.append(got)
    return out


# ════════════════════════════════════════════════════════════════
# 한글 폰트
# ════════════════════════════════════════════════════════════════
@functools.lru_cache(maxsize=1)
def _font_path() -> str:
    """assets/fonts(굵은 글꼴 우선) → 시스템 폰트. 못 찾으면 빈 문자열"""
    cands = []
    if ASSET_FONT_DIR.is_dir():
        files = sorted(p for p in ASSET_FONT_DIR.iterdir() if p.suffix.lower() in (".ttf", ".otf", ".ttc"))
        weight = lambda p: (0 if "extrabold" in p.name.lower() else 1 if "bold" in p.name.lower() else 2, p.name)
        cands += [str(p) for p in sorted(files, key=weight)]
    cands += SYSTEM_FONTS
    from PIL import ImageFont
    for path in cands:
        if Path(path).exists():
            try:
                ImageFont.truetype(path, 20)
                return path
            except OSError:
                continue
    return ""


def font_status() -> tuple:
    """(한글 폰트를 찾았는지, 폰트 경로) — 못 찾으면 카드 글자가 □□로 깨져요"""
    p = _font_path()
    return bool(p), p


@functools.lru_cache(maxsize=8)
def _role_path(role: str) -> str:
    """역할별 폰트: title=ExtraBold · body=Bold · pen=손글씨(나눔펜). 없으면 기본 한글 폰트"""
    want = {"title": ("extrabold",), "body": ("gothic-bold", "gothicbold"), "pen": ("penscript", "pen")}[role]
    if ASSET_FONT_DIR.is_dir():
        for p in sorted(ASSET_FONT_DIR.iterdir()):
            n = p.name.lower().replace("_", "-")
            if p.suffix.lower() in (".ttf", ".otf") and any(w in n for w in want):
                return str(p)
    if role == "body":
        for sp in SYSTEM_FONTS:
            if "Bold" in sp and "Extra" not in sp and Path(sp).exists():
                return sp
    return _font_path()


@functools.lru_cache(maxsize=64)
def _rfont(role: str, size: int):
    from PIL import ImageFont
    p = _role_path(role)
    if p:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return _font(size)


@functools.lru_cache(maxsize=48)
def _font(size: int):
    from PIL import ImageFont
    p = _font_path()
    if p:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


# ════════════════════════════════════════════════════════════════
# 요약 카드 · 매거진 썸네일
# ════════════════════════════════════════════════════════════════
def _wrap(draw, text: str, font, width: int) -> list:
    """띄어쓰기 단위로 줄바꿈 (한 단어가 너무 길면 글자 단위로)"""
    lines, cur = [], ""
    for word in text.split(" "):
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if draw.textlength(cur + ch, font=font) <= width:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines


def _png(img) -> bytes:
    import io
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def _hex(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _wrap_balanced(draw, text: str, font, width: int, max_rows: int = 2) -> list:
    """2줄로 넘어갈 때 아랫줄에 한 단어만 덩그러니 남지 않게 폭을 줄여 고르게 나눠요"""
    rows = _wrap(draw, text, font, width)
    if len(rows) == 2 and draw.textlength(rows[1], font=font) < width * 0.35:
        for ratio in (0.85, 0.75, 0.65):
            alt = _wrap(draw, text, font, int(width * ratio))
            if len(alt) == 2:
                rows = alt
            else:
                break
    return rows[:max_rows]


def _split_value(line: str) -> tuple:
    """'스타벅스 · 45,000원~' → ('스타벅스', '45,000원~') · 값이 없으면 (줄, '')"""
    if " · " in line:
        name, _, val = line.rpartition(" · ")
        if re.search(r"\d", val) and len(val) <= 16:
            return name.strip(), val.strip()
    return line, ""


@st.cache_data(show_spinner=False, max_entries=64)
def make_card(title: str, lines: list, footer: str, thumbnail: bool = False, photo: bytes = None,
              label: str = "") -> bytes:
    """블로거 노트 느낌 정리 카드 (가로 1080, 세로는 내용에 맞춤)
    모눈 종이 + 마스킹테이프 + 손글씨 라벨 + 형광펜 제목 · 가격/날짜는 메뉴판처럼 오른쪽 정렬, 체크리스트는 손그림 체크박스
    photo를 주면 종이 위쪽에 사진을 붙여요 (섹션 카드용)"""
    if thumbnail:
        return make_magazine_thumbnail(title, None, footer)
    from PIL import Image, ImageDraw, ImageOps
    W = 1080
    bg = _hex(C["bg"])
    paper = (255, 252, 246)
    ink, accent, quiet = _hex(C["ink"]), _hex(C["accent"]), _hex(C["muted"])
    f_title, f_body, f_val = _rfont("title", 62), _rfont("body", 42), _rfont("title", 42)
    f_pen, f_foot = _rfont("pen", 46), _rfont("pen", 38)
    is_check = "체크" in title or (lines and all(" · " not in l for l in lines))
    items = [_split_value(l) for l in lines[:6]]
    label = label or ("까먹지 말기!" if is_check else "한눈에 정리!")

    mx, pad = 56, 70                                  # 종이 바깥 여백, 종이 안쪽 여백
    x0, x1 = mx + pad, W - mx - pad
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    title_rows = _wrap_balanced(probe, title, f_title, x1 - x0)
    plan = []
    for name, val in items:
        if val:
            vw = probe.textlength(val, font=f_val)
            rows = _wrap_balanced(probe, name, f_body, int(x1 - x0 - vw - 60))
        else:
            rows = _wrap_balanced(probe, name, f_body, x1 - x0 - 70)
        plan.append((rows, val))
    photo_h = 360 if photo else 0
    h = 90 + photo_h + 64 + 84 * len(title_rows) + 46 + sum(58 * len(r) + 30 for r, _ in plan) + 110
    H = max(h + 2 * mx, 700)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    top, bottom = mx, H - mx
    # 종이 (살짝 들뜬 그림자) + 모눈 점
    d.rectangle([mx + 8, top + 10, W - mx + 8, bottom + 10], fill=(232, 222, 205))
    d.rectangle([mx, top, W - mx, bottom], fill=paper)
    for gy in range(top + 34, bottom - 10, 36):
        for gx in range(mx + 30, W - mx - 10, 36):
            d.point((gx, gy), fill=(232, 222, 206))
    y = top + 90
    if photo:
        try:
            ph = ImageOps.exif_transpose(Image.open(io.BytesIO(photo))).convert("RGB")
            ph = ImageOps.fit(ph, (x1 - x0 + 40, photo_h), method=Image.LANCZOS)
            img.paste(ph, (x0 - 20, top + 40))
            d.rectangle([x0 - 20, top + 40, x1 + 20, top + 40 + photo_h], outline=(255, 255, 255), width=8)
        except Exception:
            d.rectangle([x0 - 20, top + 40, x1 + 20, top + 40 + photo_h], fill=_hex(C["sand"]))
        y = top + 40 + photo_h + 50
    # 마스킹테이프 (반투명, 살짝 기울임)
    tape = Image.new("RGBA", (260, 64), (0, 0, 0, 0))
    ImageDraw.Draw(tape).rectangle([0, 0, 260, 64], fill=(*_hex(C["accent_soft"]), 215))
    tape = tape.rotate(-4, expand=True, resample=Image.BICUBIC)
    img.paste(tape, (W // 2 - tape.width // 2, top - 30), tape)
    d = ImageDraw.Draw(img)
    # 손글씨 라벨
    d.text((x0, y), label, font=f_pen, fill=accent)
    y += 64
    # 제목 + 형광펜
    for r in title_rows:
        tw = d.textlength(r, font=f_title)
        hl = Image.new("RGBA", (int(tw) + 24, 30), (*_hex("#F7C9A9"), 150))
        img.paste(hl, (x0 - 10, y + 44), hl)
        d = ImageDraw.Draw(img)
        d.text((x0, y), r, font=f_title, fill=ink)
        y += 84
    y += 46
    # 항목
    for rows, val in plan:
        if is_check and not val:
            bx, by = x0, y + 8
            d.rounded_rectangle([bx, by, bx + 36, by + 36], 6, outline=accent, width=4)
            d.line([(bx + 7, by + 18), (bx + 16, by + 29), (bx + 42, by - 4)], fill=accent, width=6, joint="curve")
            tx = x0 + 70
        elif not val:
            d.ellipse([x0 + 6, y + 22, x0 + 20, y + 36], fill=accent)
            tx = x0 + 40
        else:
            tx = x0
        for j, r in enumerate(rows):
            d.text((tx, y + j * 58), r, font=f_body, fill=ink)
        if val:
            vw = d.textlength(val, font=f_val)
            vy = y + (len(rows) - 1) * 58
            name_end = tx + d.textlength(rows[-1], font=f_body) + 18
            for dx in range(int(name_end), int(x1 - vw - 18), 16):       # 점선 리더 (메뉴판처럼)
                d.ellipse([dx, vy + 34, dx + 4, vy + 38], fill=(214, 198, 176))
            d.text((x1 - vw, vy), val, font=f_val, fill=accent)
        y += 58 * len(rows) + 30
    # 손글씨 서명
    d.text((x1, bottom - 46), footer.replace(" · ", "  |  "), font=f_foot, fill=quiet, anchor="rs")   # 손글씨 폰트엔 '·'가 없어요
    return _png(img)


def gradient_background(seed: str = ""):
    """사진이 없을 때 쓰는 감성 그라데이션 (테라코타 → 딥브라운 + 은은한 빛)"""
    from PIL import Image, ImageDraw, ImageFilter
    import hashlib as _h
    W = 1080
    palettes = [((214, 120, 74), (74, 48, 36)), ((196, 140, 96), (58, 44, 40)),
                ((176, 96, 70), (40, 34, 38)), ((222, 168, 120), (92, 58, 44))]
    a_, b_ = palettes[int(_h.md5(seed.encode()).hexdigest(), 16) % len(palettes)]
    img = Image.new("RGB", (W, W))
    px = img.load()
    for yy in range(W):
        for xx in range(0, W, 4):
            t = min(1, (xx * 0.35 + yy * 0.65) / W)
            c = tuple(int(a_[k] + (b_[k] - a_[k]) * t) for k in range(3))
            for dx in range(4):
                px[xx + dx, yy] = c
    glow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([W * 0.45, -W * 0.15, W * 1.25, W * 0.6], fill=(255, 236, 210, 90))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    img.paste(glow, (0, 0), glow)
    return img


def _square(bg_bytes: bytes):
    from PIL import Image, ImageOps
    import io
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(bg_bytes))).convert("RGB")
    s_ = min(im.size)
    im = im.crop(((im.width - s_) // 2, (im.height - s_) // 2, (im.width + s_) // 2, (im.height + s_) // 2))
    return im.resize((1080, 1080))


@st.cache_data(show_spinner=False, max_entries=32)
def make_magazine_thumbnail(title: str, bg_bytes: bytes = None, footer: str = "", badge: str = "",
                            watermark: str = "누리월드") -> bytes:
    """매거진형 대표 썸네일: 사진(없으면 그라데이션) + 하단 어두운 그라데이션 + 흰 제목 3줄 + 배지 + 워터마크"""
    from PIL import Image, ImageDraw
    W = 1080
    try:
        img = _square(bg_bytes) if bg_bytes else gradient_background(title)
    except Exception:
        img = gradient_background(title)
    img = img.convert("RGBA")

    scrim = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    start = int(W * 0.38)
    for yy in range(start, W):
        a = int(215 * ((yy - start) / (W - start)) ** 1.25)
        sd.line([(0, yy), (W, yy)], fill=(20, 14, 10, a))
    for yy in range(0, 160):                                   # 위쪽도 살짝 어둡게 (배지 가독성)
        sd.line([(0, yy), (W, yy)], fill=(20, 14, 10, int(70 * (1 - yy / 160))))
    img = Image.alpha_composite(img, scrim)
    d = ImageDraw.Draw(img)

    badge = badge or footer
    if badge:
        f_b = _font(30)
        tw = d.textlength(badge, font=f_b)
        d.rounded_rectangle([60, 60, 60 + tw + 44, 112], 26, fill=(255, 250, 242, 235))
        d.text((82, 86), badge, font=f_b, fill=_hex(C["ink"]), anchor="lm")

    f_t = _font(78)
    rows = _wrap(d, title, f_t, W - 150)[:3]
    y = W - 150 - len(rows) * 98
    d.rounded_rectangle([64, y - 34, 154, y - 24], 5, fill=_hex(C["accent"]))
    from PIL import ImageFilter
    shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    sdw = ImageDraw.Draw(shadow)
    yy0 = y
    for r in rows:
        sdw.text((64, yy0 + 4), r, font=f_t, fill=(0, 0, 0, 150))
        yy0 += 98
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(8)))   # 번지는 그림자
    d = ImageDraw.Draw(img)
    for r in rows:
        d.text((64, y), r, font=f_t, fill=(255, 255, 255))
        y += 98
    d.text((64, W - 78), watermark, font=_font(30), fill=(255, 255, 255, 190))
    return _png(img)


# ════════════════════════════════════════════════════════════════
# ZIP
# ════════════════════════════════════════════════════════════════
def safe_name(text: str, limit: int = 20) -> str:
    t = re.sub(r"[^\w가-힣 -]", "", text).strip().replace(" ", "_")
    return t[:limit] or "photo"


def is_heic(name: str) -> bool:
    return name.lower().rsplit(".", 1)[-1] in ("heic", "heif")


@st.cache_data(show_spinner=False, max_entries=512)
def _shot_time(name: str, digest: str, _data: bytes) -> str:
    """EXIF 촬영 시각 'YYYY:MM:DD HH:MM:SS' (없으면 빈 문자열)"""
    from PIL import Image
    try:
        ex = Image.open(io.BytesIO(_data)).getexif()
        t = ex.get_ifd(0x8769).get(36867) or ex.get(306) or ""     # DateTimeOriginal → DateTime
        return str(t).strip("\x00 ")
    except Exception:
        return ""


def shot_time(f) -> str:
    """사진 1장의 EXIF 촬영 시각 (없으면 빈 문자열)"""
    try:
        data = f.getvalue()
    except Exception:
        return ""
    return _shot_time(f.name, file_digest(data), data)


def sort_by_shot_time(files) -> tuple:
    """업로드 사진을 촬영 시각순으로 → (정렬된 목록, 시각을 못 읽은 장수). 시각 없는 사진은 맨 뒤에 원래 순서대로"""
    stamped = []
    missing = 0
    for i, f in enumerate(files or []):
        data = f.getvalue()
        t = _shot_time(f.name, file_digest(data), data)
        missing += 0 if t else 1
        stamped.append((t or "9999", i, f))
    return [f for _, _, f in sorted(stamped, key=lambda x: (x[0], x[1]))], missing


def process_photo(data: bytes, name: str, strip_gps: bool = True, width: int = 0, watermark: str = "",
                  tone_preset: str = "원본 유지", blur_bottom: bool = False) -> tuple:
    """발행용 사진 1장 → (bytes, 확장자). 옵션이 하나도 없고 HEIC가 아니면 원본 그대로.
    strip_gps: 위치(GPS) 정보 삭제 · width: 가로 폭 맞춤(작은 사진은 키우지 않음) · watermark: 우측 하단 반투명 글자
    tone_preset: 보정 프리셋(TONE_PRESETS) · blur_bottom: 아래 30% 흐리게(영수증 결제정보 가리기)"""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else "jpg"
    toned = tone_preset not in ("", None, "원본 유지")
    if not (strip_gps or width or watermark or is_heic(name) or toned or blur_bottom):
        return data, ext
    from PIL import Image, ImageDraw, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        exif = im.getexif()
        im = ImageOps.exif_transpose(im)
    except Exception:
        return data, ext                                # 못 여는 파일은 원본 그대로 (HEIC인데 pillow-heif 없음 등)
    if 0x0112 in exif:
        exif[0x0112] = 1                                # 이미 똑바로 돌렸으니 회전 정보는 '정방향'으로
    if strip_gps and 0x8825 in exif:
        del exif[0x8825]                                # GPS 정보 통째로 삭제
    keep_alpha = ext == "png" and im.mode in ("RGBA", "LA")
    im = im.convert("RGBA" if keep_alpha else "RGB")
    if width and im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    if toned:
        alpha = im.getchannel("A") if keep_alpha else None
        im = apply_tone(im.convert("RGB"), tone_preset)
        if alpha:
            im.putalpha(alpha)
    if blur_bottom:
        im = blur_bottom_area(im)
    if watermark:
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        f = _font(max(14, im.width // 38))
        tw = d.textlength(watermark, font=f)
        pad = max(10, im.width // 60)
        x, y = im.width - tw - pad, im.height - f.size - pad * 1.3
        d.text((x + 1, y + 1), watermark, font=f, fill=(0, 0, 0, 70))       # 밝은 사진에서도 보이게 옅은 그림자
        d.text((x, y), watermark, font=f, fill=(255, 255, 255, 165))
        im = Image.alpha_composite(im.convert("RGBA"), layer)
        im = im if keep_alpha else im.convert("RGB")
    buf = io.BytesIO()
    if keep_alpha:
        im.save(buf, format="PNG")
        return buf.getvalue(), "png"
    exif_bytes = exif.tobytes() if len(exif) else b""   # 촬영 시각 등은 남기고 (GPS는 위에서 지움)
    im.save(buf, format="JPEG", quality=90, exif=exif_bytes)
    return buf.getvalue(), "jpg"


@st.cache_data(show_spinner=False, max_entries=16)
def _zip_photos(blobs: tuple, order: tuple, strip_gps: bool = False, width: int = 0, watermark: str = "",
                tone_preset: str = "원본 유지", blur_names: tuple = (), extra_files: tuple = ()) -> tuple:
    by_name = dict(blobs)
    blur = set(blur_names)
    buf = io.BytesIO()
    mapping = {}
    used = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for fname, data in extra_files:                 # 00_대표썸네일.png 같은 덧붙일 파일
            z.writestr(fname, data)
        for n, orig, desc in order:
            if orig not in by_name or orig in used:
                continue
            data, ext = process_photo(by_name[orig], orig, strip_gps, width, watermark, tone_preset, orig in blur)
            new = f"{n:02d}_{safe_name(desc)}.{ext}"
            z.writestr(new, data)
            mapping[orig] = new
            used.add(orig)
        for name, raw in blobs:
            if name not in mapping:
                data, ext = process_photo(raw, name, strip_gps, width, watermark, tone_preset, name in blur)
                stem = name.rsplit(".", 1)[0]
                z.writestr(f"99_후보_{stem}.{ext}", data)
    return buf.getvalue(), mapping


def photos_zip(files, order: list, strip_gps: bool = False, width: int = 0, watermark: str = "",
               tone_preset: str = "원본 유지", blur_names=(), extra_files=()) -> tuple:
    """원고 순서대로 01_설명.jpg … 로 이름을 바꾼 ZIP. 본문에 안 쓴 사진은 99_후보_원래이름
    order = [(번호, 원래 파일명, 설명)] (domain.parser.photo_order 결과)
    옵션: strip_gps(GPS 삭제) · width(가로 폭, 0이면 그대로) · watermark(우측 하단 글자, 빈칸이면 없음)
          tone_preset(보정 프리셋, 모든 사진에) · blur_names(아래 30% 가릴 사진 이름) · extra_files([(파일명, bytes)])"""
    blobs = tuple((f.name, f.getvalue()) for f in files)
    return _zip_photos(blobs, tuple(tuple(o) for o in order), strip_gps, width, watermark, tone_preset,
                       tuple(sorted(blur_names)), tuple(tuple(x) for x in extra_files))


def cards_zip(cards: list) -> bytes:
    """[(라벨, PNG bytes)] → 01_라벨.png … ZIP"""
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w") as z:
        for i, (label, png) in enumerate(cards, 1):
            z.writestr(f"{i:02d}_{safe_name(label)}.png", png)
    return zb.getvalue()


# ════════════════════════════════════════════════════════════════
# v2.1 사진 반자동화 — 유사컷 묶기 · 선명한 컷 고르기 · 보정 · 가리기 · 콜라주
# (OpenCV 없이 Pillow만 · 같은 사진은 (이름, 크기, md5)로 캐시)
# ════════════════════════════════════════════════════════════════
class PhotoItem:
    """업로드 파일처럼 .name / .getvalue()를 가진 사진 (콜라주처럼 앱이 만든 사진에도 써요)"""

    def __init__(self, name: str, data: bytes):
        self.name = name
        self._data = data
        self.size = len(data)

    def getvalue(self) -> bytes:
        return self._data


SIMILAR_HAMMING = 6                     # dHash 해밍 거리 6 이하 = 같은 장면(연사·유사컷)
TONE_PRESETS = ["원본 유지", "실내 맛집 톤업", "밝은 카페·디저트"]


def dhash_bytes(data: bytes, hash_size: int = 8) -> int:
    """dHash: 9×8 흑백으로 줄인 뒤 옆 픽셀보다 밝은지로 64비트 지문 (자르기·밝기 변화에 강해요)"""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("L").resize(
        (hash_size + 1, hash_size), Image.LANCZOS)
    px = im.tobytes()                                   # 흑백(L) 1바이트 = 1픽셀
    bits = 0
    for row in range(hash_size):
        for col in range(hash_size):
            left = px[row * (hash_size + 1) + col]
            right = px[row * (hash_size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def sharpness_bytes(data: bytes) -> float:
    """선명도 점수: 긴 변 512px 흑백 → FIND_EDGES 표준편차 × 해상도 보정 (흔들린 사진일수록 낮아요)"""
    from PIL import Image, ImageFilter, ImageOps, ImageStat
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    w, h = im.size
    g = im.convert("L")
    g.thumbnail((512, 512))
    edge = ImageStat.Stat(g.filter(ImageFilter.FIND_EDGES)).stddev[0]
    return round(edge * min(1.5, ((w * h) / 1_000_000) ** 0.25), 3)


def color_signature(data: bytes) -> tuple:
    """(평균 R, G, B, 가로÷세로) — dHash는 밝기만 보니까, 색·방향이 다른 사진을 같은 묶음에 넣지 않게 함께 봐요"""
    from PIL import Image, ImageOps, ImageStat
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    w, h = im.size
    small = im.convert("RGB")
    small.thumbnail((64, 64))
    r, g, b = ImageStat.Stat(small).mean
    return round(r, 1), round(g, 1), round(b, 1), round(w / max(h, 1), 3)


@st.cache_data(show_spinner=False, max_entries=512)
def _photo_sig(name: str, size: int, digest: str, _data: bytes) -> tuple:
    try:
        return dhash_bytes(_data), sharpness_bytes(_data), color_signature(_data)
    except Exception:
        return None, 0.0, None


def _close_color(a, b, tol: float) -> bool:
    if a is None or b is None:
        return True
    dist = sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])) ** 0.5
    same_side = abs(a[3] - b[3]) <= 0.12 * max(a[3], b[3])          # 세로·가로 방향이 같아야
    return dist <= tol and same_side


def group_similar(hashes: dict, threshold: int = SIMILAR_HAMMING, colors: dict = None, color_tol: float = 28.0) -> list:
    """{이름: dHash} → [[이름, …], …]
    올린 순서대로 보면서, 각 묶음의 첫 사진(대표)과 해밍 거리 threshold 이하이고 색·방향도 비슷하면 그 묶음에 넣어요.
    (A~B, B~C처럼 줄줄이 이어 붙이지 않아서 다른 장면이 한 묶음으로 번지지 않아요)"""
    colors = colors or {}
    groups = []
    for n, h in hashes.items():
        if h is None:
            continue
        for g in groups:
            rep = g[0]
            if hamming(hashes[rep], h) <= threshold and _close_color(colors.get(rep), colors.get(n), color_tol):
                g.append(n)
                break
        else:
            groups.append([n])
    return groups


def analyze_photos(items: list) -> dict:
    """사진 목록 → {이름: {"group_id": 유사컷 번호(혼자면 None), "is_best": 추천 컷인지, "sharp": 선명도}}
    묶음마다 선명도(엣지 분산×해상도)가 가장 높은 1장이 is_best. 혼자인 사진은 그대로 is_best."""
    sig = {}
    for f in items:
        data = f.getvalue()
        sig[f.name] = _photo_sig(f.name, len(data), file_digest(data), data)
    hashes = {n: v[0] for n, v in sig.items()}
    colors = {n: v[2] for n, v in sig.items()}
    out = {n: {"group_id": None, "is_best": True, "sharp": v[1]} for n, v in sig.items()}
    gid = 0
    for g in group_similar(hashes, colors=colors):
        if len(g) < 2:
            continue
        gid += 1
        best = max(g, key=lambda n: sig[n][1])
        for n in g:
            out[n].update({"group_id": gid, "is_best": n == best})
    return out


def apply_tone(im, preset: str):
    """맛집 보정 프리셋 (PIL Image → PIL Image, RGB)
    실내 맛집 톤업: 밝기 1.07 · 대비 1.06 · 채도 1.09 · 살짝 따뜻하게 · 약한 언샵
    밝은 카페·디저트: 밝기 1.09 · 대비 1.03 · 채도 1.05 · 깔끔한 화이트밸런스 · 약한 언샵"""
    from PIL import ImageEnhance, ImageFilter
    if preset not in TONE_PRESETS[1:]:
        return im
    im = im.convert("RGB")
    if preset == "실내 맛집 톤업":
        b_, c_, s_ = 1.07, 1.06, 1.09
        r, g, b = im.split()
        r = r.point(lambda v: min(255, round(v * 1.035 + 2)))       # 은은하게 따뜻한 색
        b = b.point(lambda v: round(v * 0.965))
        from PIL import Image
        im = Image.merge("RGB", (r, g, b))
    else:
        b_, c_, s_ = 1.09, 1.03, 1.05
        from PIL import Image, ImageStat
        means = ImageStat.Stat(im).mean
        gray = sum(means) / 3
        gains = [1 + 0.5 * (gray / m - 1) if m else 1 for m in means]   # 회색 기준 화이트밸런스를 절반만
        im = Image.merge("RGB", [ch.point(lambda v, k=k: min(255, round(v * k))) for ch, k in zip(im.split(), gains)])
    im = ImageEnhance.Brightness(im).enhance(b_)
    im = ImageEnhance.Contrast(im).enhance(c_)
    im = ImageEnhance.Color(im).enhance(s_)
    return im.filter(ImageFilter.UnsharpMask(radius=1.2, percent=55, threshold=3))


def blur_bottom_area(im, ratio: float = 0.30):
    """아래 30%를 강하게 흐리게 (영수증 카드번호·결제정보 가리기)"""
    from PIL import ImageFilter
    w, h = im.size
    top = int(h * (1 - ratio))
    box = (0, top, w, h)
    region = im.crop(box).filter(ImageFilter.GaussianBlur(max(12, w // 40)))
    out = im.copy()
    out.paste(region, box)
    return out


def _to_image(img):
    from PIL import Image, ImageOps
    if isinstance(img, (bytes, bytearray)):
        img = Image.open(io.BytesIO(img))
    return ImageOps.exif_transpose(img).convert("RGB")


def make_collage_2up(img_a, img_b, width: int = 966, gap: int = 12, bg: str = "#FFFDF8") -> bytes:
    """사진 2장 → 같은 높이(3:4 세로)로 가운데를 잘라 가로로 나란히 붙인 JPG 1장
    전체 폭 = width, 사진 사이·바깥 여백 = gap. img_a/img_b는 bytes 또는 PIL Image."""
    from PIL import Image, ImageOps
    a, b = _to_image(img_a), _to_image(img_b)
    cell_w = (width - 3 * gap) // 2
    cell_h = round(cell_w * 4 / 3)
    canvas = Image.new("RGB", (width, cell_h + 2 * gap), _hex(bg))
    for i, im in enumerate((a, b)):
        cell = ImageOps.fit(im, (cell_w, cell_h), method=Image.LANCZOS, centering=(0.5, 0.5))
        canvas.paste(cell, (gap + i * (cell_w + gap), gap))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


@st.cache_data(show_spinner=False, max_entries=512)
def _thumb_jpeg(name: str, digest: str, _data: bytes, width: int, preset: str, blur: bool) -> bytes:
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(_data))).convert("RGB")
        im.thumbnail((width, width * 2))
        if preset and preset != "원본 유지":
            im = apply_tone(im, preset)
        if blur:
            im = blur_bottom_area(im)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=80)
        return buf.getvalue()
    except Exception:
        return b""


def thumb_jpeg(f, width: int = 360, preset: str = "원본 유지", blur: bool = False) -> bytes:
    """사진 보드·Before/After용 작은 JPEG (HEIC도 JPEG으로). 같은 사진·설정은 캐시"""
    data = f.getvalue()
    return _thumb_jpeg(f.name, file_digest(data), data, width, preset, blur)
