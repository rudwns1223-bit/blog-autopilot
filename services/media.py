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


def prepare_images(files) -> list:
    """업로드 사진 → 긴 변 1600px·품질 85 JPEG(base64) 목록. 같은 사진은 다시 처리하지 않아요."""
    out = []
    for f in files or []:
        try:
            data = f.getvalue()
        except Exception:
            continue
        got = _prep_one(f.name, len(data), file_digest(data), data)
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


@st.cache_data(show_spinner=False, max_entries=64)
def make_card(title: str, lines: list, footer: str, thumbnail: bool = False, photo: bytes = None) -> bytes:
    """에디토리얼 인포그래픽 카드 1080×1080: 크림 바탕 + 둥근 흰 카드 + 그림자 + 포인트 바 + 번호 배지
    photo를 주면 카드 위쪽에 사진을 넣어요 (섹션 카드용)"""
    if thumbnail:
        return make_magazine_thumbnail(title, None, footer)
    from PIL import Image, ImageDraw, ImageFilter
    W = 1080
    bg, card, line_c = _hex(C["bg"]), (255, 253, 248), _hex(C["line"])
    ink, accent, quiet = _hex(C["ink"]), _hex(C["accent"]), _hex(C["muted"])
    img = Image.new("RGB", (W, W), bg)

    # 내용 높이를 먼저 재서 카드 크기를 맞추고 가운데 배치 (아래가 휑하지 않게)
    m = 64
    probe = ImageDraw.Draw(img)
    t_rows = len(_wrap(probe, title, _font(60), W - 2 * m - 112)[:2])
    l_rows = [len(_wrap(probe, ln, _font(42), W - 2 * m - 112 - 76)[:2]) for ln in lines[:5]]
    content_h = 70 + 44 + 76 * t_rows + 18 + 44 + sum(54 * r + 34 for r in l_rows) + 40
    photo_h = 0
    if photo:
        photo_h = max(220, min(380, (W - 160) - content_h))     # 남는 공간만큼 사진 높이
        content_h += photo_h
    card_h = max(min(content_h, W - 160), 560)
    top = (W - 70 - card_h) // 2
    bottom = top + card_h
    shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([m + 4, top + 14, W - m + 4, bottom + 14], 36, fill=(59, 47, 39, 55))
    img.paste(shadow.filter(ImageFilter.GaussianBlur(18)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(18)))
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle([m, top, W - m, bottom], 36, fill=255)
    layer = Image.new("RGB", (W, W), card)
    if photo:
        try:
            from PIL import ImageOps
            import io as _io
            ph = ImageOps.exif_transpose(Image.open(_io.BytesIO(photo))).convert("RGB")
            ph = ImageOps.fit(ph, (W - 2 * m, photo_h), method=Image.LANCZOS)
            layer.paste(ph, (m, top))
        except Exception:
            ImageDraw.Draw(layer).rectangle([m, top, W - m, top + photo_h], fill=_hex(C["sand"]))
        ImageDraw.Draw(layer).rectangle([m, top + photo_h, W - m, top + photo_h + 10], fill=accent)
    else:
        ImageDraw.Draw(layer).rectangle([m, top, W - m, top + 16], fill=accent)   # 상단 포인트 바 (모서리 안쪽)
    img.paste(layer, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([m, top, W - m, bottom], 36, outline=line_c, width=2)

    x0, y = m + 56, top + 70 + photo_h - (20 if photo else 0)
    d.text((x0, y), "SUMMARY", font=_font(26), fill=accent)
    y += 44
    for r in _wrap(d, title, _font(60), W - 2 * m - 112)[:2]:
        d.text((x0, y), r, font=_font(60), fill=ink)
        y += 76
    y += 18
    d.line([(x0, y), (W - m - 56, y)], fill=line_c, width=3)
    y += 44
    f_line, f_num = _font(42), _font(30)
    for i, ln in enumerate(lines[:5], 1):
        d.ellipse([x0, y + 2, x0 + 52, y + 54], fill=accent)
        d.text((x0 + 26, y + 28), str(i), font=f_num, fill=(255, 255, 255), anchor="mm")
        rows = _wrap(d, ln, f_line, W - 2 * m - 112 - 76)[:2]
        for j, r in enumerate(rows):
            d.text((x0 + 76, y + 6 + j * 54), r, font=f_line, fill=ink)
        y += 54 * len(rows) + 34
        if i < min(len(lines), 5):
            d.line([(x0 + 76, y - 18), (W - m - 56, y - 18)], fill=(240, 232, 218), width=2)
    d.text((W // 2, min(bottom + 56, W - 40)), footer, font=_font(30), fill=quiet, anchor="mm")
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
                            watermark: str = "noori_world") -> bytes:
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


def process_photo(data: bytes, name: str, strip_gps: bool = True, width: int = 0, watermark: str = "") -> tuple:
    """발행용 사진 1장 → (bytes, 확장자). 옵션이 하나도 없고 HEIC가 아니면 원본 그대로.
    strip_gps: 위치(GPS) 정보 삭제 · width: 가로 폭 맞춤(작은 사진은 키우지 않음) · watermark: 우측 하단 반투명 글자"""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else "jpg"
    if not (strip_gps or width or watermark or is_heic(name)):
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
def _zip_photos(blobs: tuple, order: tuple, strip_gps: bool = False, width: int = 0, watermark: str = "") -> tuple:
    by_name = dict(blobs)
    buf = io.BytesIO()
    mapping = {}
    used = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, orig, desc in order:
            if orig not in by_name or orig in used:
                continue
            data, ext = process_photo(by_name[orig], orig, strip_gps, width, watermark)
            new = f"{n:02d}_{safe_name(desc)}.{ext}"
            z.writestr(new, data)
            mapping[orig] = new
            used.add(orig)
        for name, raw in blobs:
            if name not in mapping:
                data, ext = process_photo(raw, name, strip_gps, width, watermark)
                stem = name.rsplit(".", 1)[0]
                z.writestr(f"99_후보_{stem}.{ext}", data)
    return buf.getvalue(), mapping


def photos_zip(files, order: list, strip_gps: bool = False, width: int = 0, watermark: str = "") -> tuple:
    """원고 순서대로 01_설명.jpg … 로 이름을 바꾼 ZIP. 본문에 안 쓴 사진은 99_후보_원래이름
    order = [(번호, 원래 파일명, 설명)] (domain.parser.photo_order 결과)
    옵션: strip_gps(GPS 삭제) · width(가로 폭, 0이면 그대로) · watermark(우측 하단 글자, 빈칸이면 없음)"""
    blobs = tuple((f.name, f.getvalue()) for f in files)
    return _zip_photos(blobs, tuple(tuple(o) for o in order), strip_gps, width, watermark)


def cards_zip(cards: list) -> bytes:
    """[(라벨, PNG bytes)] → 01_라벨.png … ZIP"""
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w") as z:
        for i, (label, png) in enumerate(cards, 1):
            z.writestr(f"{i:02d}_{safe_name(label)}.png", png)
    return zb.getvalue()
