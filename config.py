"""
config.py — 앱 전체에서 쓰는 상수·설정값
- 디자인 팔레트(C)와 전역 CSS
- AI 모델 목록, 시즌 시드, 글 유형, 체험단 문구, 시즌 이벤트
- Settings: 사이드바에서 고른 키·모델·모드를 한 묶음으로 전달
"""
from dataclasses import dataclass
from datetime import date

import streamlit as st

APP_NAME = "블로그 오토파일럿"
APP_VERSION = "2.0"


C = {"bg": "#FAF5EC", "surface": "#FFFDF8", "sand": "#F3EADB", "line": "#E8DCC8", "ink": "#3B2F27",
     "muted": "#8A7765", "accent": "#C8693F", "accent_soft": "#F6E3D6", "olive": "#6B8E4E"}


GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash"]


GEMINI_FALLBACK = "gemini-3.5-flash-lite"


IMAGE_MODELS = ["gemini-3.1-flash-lite-image", "gemini-3.1-flash-image", "gemini-nano-banana-2.1"]


GROQ_MODELS = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]


CLAUDE_MODELS = ["claude-sonnet-5-5", "claude-haiku-5-5"]


# 월별 맛집·카페 시즌 시드 (지역명을 넣으면 '지역+시드'로 조합됩니다)
FOOD_SEASON_SEEDS = {
    1: ["방어회", "굴국밥", "신년 모임", "설날 선물", "딸기 디저트", "곰탕"],
    2: ["딸기뷔페", "발렌타인 디저트", "졸업식 외식", "샤브샤브", "꼬막비빔밥", "주꾸미"],
    3: ["주꾸미", "도다리쑥국", "봄 브런치", "벚꽃 카페", "입학 외식", "냉이"],
    4: ["벚꽃 맛집", "피크닉 도시락", "봄나들이 카페", "멍게", "루프탑 카페", "브런치"],
    5: ["어버이날 외식", "가정의달 한정식", "루프탑", "야장", "애플망고 빙수", "테라스 카페"],
    6: ["빙수", "냉면", "콩국수", "물회", "야장 맛집", "수박 주스"],
    7: ["삼계탕", "복날", "냉면", "물회", "빙수", "장어"],
    8: ["보양식", "장어", "냉모밀", "휴가 맛집", "빙수", "막국수"],
    9: ["전어", "대하", "추석 선물", "꽃게", "가을 카페", "송편"],
    10: ["대하구이", "꽃게찜", "단풍 카페", "할로윈 디저트", "새우", "가을 브런치"],
    11: ["방어", "굴보쌈", "과메기", "빼빼로", "수능 끝 맛집", "어묵탕"],
    12: ["방어회", "크리스마스 케이크", "연말 모임", "딸기 디저트", "굴찜", "송년회"],
}


CATEGORY_SEEDS = {
    "맛집·카페": None,  # 월별 시즌 시드 사용
    "여행·나들이": ["국내여행", "당일치기", "가볼만한곳", "축제", "캠핑", "호캉스"],
    "생활정보·꿀팁": ["연말정산", "대청소", "다이어트 식단", "살림템", "절약", "정부지원금"],
}


AI_TONE_PATTERNS = [
    "알아보겠습니다", "알아볼까요", "살펴보겠습니다", "살펴볼까요", "결론적으로", "요약하자면",
    "마무리하며", "도움이 되셨길", "도움이 되었으면", "것이 중요합니다", "다양한", "완벽한",
    "최고의 선택", "놓치지 마세요", "에 대해 이야기", "이번 포스팅에서는", "오늘은 .{1,20}에 대해",
    "만족스러운 경험", "잊지 못할", "특별한 경험", "강력 추천합니다",
    "이야기꽃", "온기가 채워", "묵직한 존재감", "중복으로 먹일", "포근한 성탄", "행복한 연말 만드",
    "코끝을 강타", "입안이 리셋", "감탄했답니다", "준비돼 있답니다", "보상해 주었답니다",
    "풍미가 폭발", "입안 가득 퍼지", "환상적인", "황홀한", "미각을 자극", "오감을 만족",
]


def secret(name: str, default: str = "") -> str:
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


POST_TYPES = {
    "맛집 방문 후기": "직접 방문한 식당 후기.",
    "카페 방문 후기": "직접 방문한 카페 후기. 분위기·좌석·디저트·음료 위주.",
    "수산시장·시장 방문 후기": ("수산시장·전통시장 후기. 메모에 있으면 고르기·흥정 → kg당 시세와 낸 금액 → 회 뜨는 비용 → "
                          "초장집 상차림비 → 맛 → 시장 이용 팁 순서로. '가게 외관/내부' 같은 소제목은 쓰지 말 것."),
}


REVIEW_TARGETS = {"짧게 1,000~1,400자": (1000, 1400), "기본 1,400~1,800자": (1400, 1800),
                  "길게 1,800~2,300자": (1800, 2300)}


# ── B. 시즌·정보 정리형 프롬프트: 애드포스트 체류시간용 ──
INFO_TYPES = {
    "시세·가격 정리": "제철 음식·메뉴의 가격/시세 정리. 품목·크기별 가격 비교, 가격이 달라지는 이유, 싸게 사는 팁, 고르는 법.",
    "예약·이벤트 총정리": "시즌 한정 메뉴·케이크·이벤트 예약 정리. 브랜드/매장별 가격·예약 기간·방법 비교, 예약 팁, 주의점.",
    "지역 맛집 모음": "한 지역의 맛집 3~7곳 모음. 곳마다 한 줄 특징·대표 메뉴·가격대·주차·좋은 상황.",
    "장소 BEST 리스트": "모임·데이트 장소 추천 3~7곳. 곳마다 특징·추천 메뉴·가격대·좋은 상황, 고르는 기준.",
    "제철·시즌 가이드": "제철 음식·시즌 먹거리 가이드. 언제가 제철인지, 고르는 법, 맛있게 먹는 법, 어디서 먹을지.",
}


IMAGE_NEG = ", no text, no letters, no watermark"


# ── 체험단 ──
DISCLOSURE = "본 포스팅은 업체로부터 제품(서비스)을 무상으로 제공받아 솔직하게 작성했습니다."


STATUSES = ["방문 예정", "초안", "사진 넣는 중", "발행 완료", "수정 필요"]


# 상단 화면 이동 메뉴 (순서 = 화면 순서)
PAGES = ["🔥 주제 발굴", "✍️ 방문 후기", "📚 정보성 글", "🗂 보관함", "🧠 내 문체", "📅 시즌 캘린더", "📌 운영 가이드"]
PAGE_DISCOVER, PAGE_REVIEW, PAGE_INFO, PAGE_ARCHIVE, PAGE_STYLE, PAGE_CALENDAR, PAGE_GUIDE = PAGES

SEASON_EVENTS = [  # (월, 일, 이름, 키워드) — 날짜가 매년 같은 날만
    (1, 1, "신정·새해", ["신년 모임 장소", "새해 브런치"]),
    (2, 14, "발렌타인데이", ["발렌타인 디저트", "데이트 맛집"]),
    (3, 14, "화이트데이", ["화이트데이 디저트", "데이트 코스"]),
    (4, 5, "벚꽃 시즌", ["벚꽃 카페", "피크닉 도시락"]),
    (5, 5, "어린이날", ["아이랑 가기 좋은 맛집", "키즈 카페"]),
    (5, 8, "어버이날", ["어버이날 외식", "부모님 모시고 가기 좋은 식당"]),
    (6, 15, "빙수·여름 시작", ["빙수 맛집", "냉면 맛집"]),
    (7, 15, "복날 시즌 (매년 날짜 확인)", ["삼계탕 맛집", "보양식"]),
    (8, 1, "여름 휴가철", ["휴가 맛집", "물회 맛집"]),
    (9, 10, "가을 제철", ["전어", "대하구이"]),
    (10, 31, "할로윈", ["할로윈 디저트", "할로윈 카페"]),
    (11, 11, "빼빼로데이", ["빼빼로데이 선물", "디저트 카페"]),
    (11, 20, "방어·굴 시즌", ["방어회", "굴보쌈"]),
    (12, 25, "크리스마스", ["크리스마스 케이크 예약", "크리스마스 데이트 맛집"]),
    (12, 31, "연말·송년회", ["송년회 장소", "연말 모임 맛집"]),
]


def default_blog_id() -> str:
    """내 블로그 ID 기본값 — Secrets의 BLOG_ID (없으면 빈칸: 사이드바에서 입력)"""
    return secret("BLOG_ID", "")


def default_blog_name() -> str:
    """카드·워터마크에 보일 이름 기본값 — Secrets의 BLOG_NAME (없으면 '내 블로그')"""
    return secret("BLOG_NAME", "") or "내 블로그"
SECRET_KEYS_HINT = ("APP_PASSWORD", "SEARCHAD_CUSTOMER_ID", "NAVER_CLIENT_ID", "GEMINI_API_KEY",
                    "BLOG_ID", "DATA_REPO", "GITHUB_TOKEN")


# 음력·절기 행사 (해마다 양력 날짜가 바뀌어요) — 우주항공청 월력요항·한국천문연구원 달력자료 기준
# (날짜, 이름, 키워드)  ※ 2029년 이후는 표에 추가해 주세요
LUNAR_SEASON_EVENTS = [
    (date(2026, 2, 17), "설날", ["설 연휴 문 여는 식당", "설 선물세트", "명절 음식 포장"]),
    (date(2026, 7, 15), "초복", ["삼계탕 맛집", "초복 보양식"]),
    (date(2026, 7, 25), "중복", ["장어 맛집", "중복 보양식"]),
    (date(2026, 8, 14), "말복", ["말복 보양식", "민어 맛집"]),
    (date(2026, 9, 25), "추석", ["추석 연휴 문 여는 식당", "추석 선물세트", "송편 맛집"]),
    (date(2027, 2, 7), "설날", ["설 연휴 문 여는 식당", "설 선물세트", "명절 음식 포장"]),
    (date(2027, 7, 20), "초복", ["삼계탕 맛집", "초복 보양식"]),
    (date(2027, 7, 30), "중복", ["장어 맛집", "중복 보양식"]),
    (date(2027, 8, 9), "말복", ["말복 보양식", "민어 맛집"]),
    (date(2027, 9, 15), "추석", ["추석 연휴 문 여는 식당", "추석 선물세트", "송편 맛집"]),
    (date(2028, 1, 27), "설날", ["설 연휴 문 여는 식당", "설 선물세트", "명절 음식 포장"]),
    (date(2028, 7, 14), "초복", ["삼계탕 맛집", "초복 보양식"]),
    (date(2028, 7, 24), "중복", ["장어 맛집", "중복 보양식"]),
    (date(2028, 8, 13), "말복", ["말복 보양식", "민어 맛집"]),
    (date(2028, 10, 3), "추석", ["추석 연휴 문 여는 식당", "추석 선물세트", "송편 맛집"]),
]
LUNAR_YEARS = {d.year for d, _, _ in LUNAR_SEASON_EVENTS}


# ════════════════════════════════════════════════════════════════
# Settings — 사이드바 선택값 묶음 (탭·서비스 함수에 그대로 넘겨요)
# ════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class Settings:
    sa_cid: str = ""
    sa_acc: str = ""
    sa_sec: str = ""
    nv_kind: str = "hub"
    nv_id: str = ""
    nv_sec: str = ""
    provider: str = "Gemini"
    model: str = GEMINI_MODELS[0]
    ai_key: str = ""
    gemini_fallback: bool = True
    img_key: str = ""
    img_model: str = IMAGE_MODELS[0]
    demo: bool = True
    blog_id: str = ""                    # 네이버 블로그 ID (사이드바 → Secrets BLOG_ID 순)
    blog_name: str = "내 블로그"          # 카드·썸네일·워터마크에 보이는 블로그 이름

    @property
    def has_searchad(self) -> bool:
        return all([self.sa_cid, self.sa_acc, self.sa_sec])

    @property
    def has_naver(self) -> bool:
        return all([self.nv_id, self.nv_sec])

    @property
    def has_ai(self) -> bool:
        return bool(self.ai_key)

    @property
    def ai_ready(self) -> bool:
        """실제 AI를 불러도 되는 상태 (데모가 아니고 키가 있음)"""
        return self.has_ai and not self.demo

    @property
    def can_see_photos(self) -> bool:
        return self.provider != "Groq"


def set_cfg(cfg: Settings):
    st.session_state["_cfg"] = cfg


def get_cfg() -> Settings:
    return st.session_state.get("_cfg") or Settings()


# ════════════════════════════════════════════════════════════════
# 전역 CSS — 따뜻한 크림 + 테라코타 + Pretendard
# ════════════════════════════════════════════════════════════════
def build_css() -> str:
    return f"""
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css');
html, body, [class*="st-"], .stApp, button, input, textarea, select {{
  font-family: 'Pretendard Variable', Pretendard, -apple-system, sans-serif !important;
}}
[data-testid="stIconMaterial"], .material-symbols-rounded, [class*="material-symbols"] {{
  font-family: 'Material Symbols Rounded' !important;
}}
.stApp {{ background: {C['bg']}; color: {C['ink']}; }}
.block-container {{ padding-top: 2rem; padding-bottom: 4rem; max-width: 1280px; }}
header[data-testid="stHeader"] {{ background: transparent; }}

/* shadcn 컴포넌트 색을 블로그 톤으로 */
.stBidiComponentIsolated {{
  --background:{C['bg']}; --foreground:{C['ink']}; --card:{C['surface']}; --card-foreground:{C['ink']};
  --popover:{C['surface']}; --popover-foreground:{C['ink']};
  --primary:{C['accent']}; --primary-foreground:#fff; --secondary:{C['sand']}; --secondary-foreground:#5A4636;
  --muted:{C['sand']}; --muted-foreground:{C['muted']}; --accent:{C['accent_soft']}; --accent-foreground:{C['ink']};
  --border:{C['line']}; --input:{C['line']}; --ring:{C['accent']}; --radius:14px;
  --font-sans:'Pretendard Variable', Pretendard, sans-serif;
}}

/* 사이드바 */
section[data-testid="stSidebar"] {{ background: {C['sand']}; border-right: 1px solid {C['line']}; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] details {{ background: {C['surface']}; }}

/* 탭: 알약 모양 */
.stTabs [role="tablist"] {{ gap: 6px; background: {C['sand']}; padding: 6px; border-radius: 999px;
  width: fit-content; border: none; margin-bottom: .6rem; }}
.stTabs [role="tab"] {{ border-radius: 999px; padding: 8px 18px; color: {C['muted']}; font-weight: 600;
  border: none; border-bottom: none !important; box-shadow: none; }}
.stTabs [role="tab"][aria-selected="true"] {{ background: {C['surface']}; box-shadow: 0 1px 3px rgba(59,47,39,.10) !important; }}
.stTabs [role="tab"][aria-selected="true"] p {{ color: {C['accent']}; font-weight: 700; }}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{ display: none; }}
.stTabs [role="tab"]::after, .stTabs [role="tab"]::before {{ display: none !important; }}

/* 버튼 */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button, .stLinkButton > a {{
  border-radius: 12px; border: 1px solid {C['line']}; background: {C['surface']}; color: {C['ink']};
  font-weight: 600; transition: all .15s ease;
}}
.stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover {{ border-color: {C['accent']}; color: {C['accent']}; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{
  background: {C['accent']}; border-color: {C['accent']}; color: #fff; box-shadow: 0 2px 8px rgba(200,105,63,.25);
}}
.stButton > button[kind="primary"]:hover {{ background: #B45B34; color: #fff; }}
.stButton > button:disabled {{ opacity: .55; box-shadow: none; }}

/* 입력칸 */
.stTextInput input, .stTextArea textarea, .stNumberInput input, [data-baseweb="select"] > div {{
  background: {C['surface']} !important; border-radius: 10px !important;
}}
[data-testid="stFileUploaderDropzone"] {{ background: {C['surface']}; border: 1.5px dashed {C['line']}; border-radius: 14px; }}
[data-testid="stWidgetLabel"] p {{ font-weight: 600; color: #5A4636; }}

/* 카드형 묶음: 펼치기, 테두리 컨테이너, 폼 */
[data-testid="stExpander"] details, [data-testid="stForm"] {{
  background: {C['surface']}; border: 1px solid {C['line']} !important; border-radius: 14px;
}}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 14px; }}

/* 원고 복사 박스 */
[data-testid="stCode"] pre, .stCode pre {{
  background: {C['surface']} !important; border: 1px solid {C['line']}; border-radius: 12px;
  font-family: 'Pretendard Variable', Pretendard, sans-serif !important; line-height: 1.8;
}}
[data-testid="stCode"] code {{ font-family: inherit !important; color: {C['ink']}; }}

/* 알림 상자 */
[data-testid="stAlert"] {{ border-radius: 12px; }}

/* 제목 위계: h3 = 구역, h4 = 소구역 */
h1, h2, h3, h4 {{ color: {C['ink']}; letter-spacing: -0.02em; }}
h3 {{ font-weight: 800; margin-top: .4rem; }}
h4 {{ font-weight: 700; margin-top: 1.4rem; margin-bottom: .2rem; }}

/* 헤더 */
.np-hero {{ display:flex; align-items:center; justify-content:space-between; gap:16px;
  background: linear-gradient(135deg, {C['surface']} 0%, {C['accent_soft']} 100%);
  border:1px solid {C['line']}; border-radius:20px; padding:22px 28px; margin-bottom:14px; }}
.np-hero h1 {{ font-size:1.85rem; font-weight:800; margin:0; padding:0; }}
.np-hero p {{ margin:6px 0 0; color:{C['muted']}; font-size:.95rem; }}
.np-chip {{ display:inline-block; background:{C['surface']}; border:1px solid {C['line']}; color:{C['accent']};
  border-radius:999px; padding:4px 12px; font-size:.8rem; font-weight:700; white-space:nowrap; margin:0 4px 4px 0; }}
.np-card {{ background:{C['surface']}; border:1px solid {C['line']}; border-radius:14px; padding:14px 16px; height:100%; }}
.np-card .l {{ color:{C['muted']}; font-size:.8rem; }}
.np-card .v {{ font-size:1.15rem; font-weight:800; margin:4px 0; color:{C['ink']}; }}
.np-card .d {{ color:{C['muted']}; font-size:.8rem; }}
.np-status {{ display:flex; flex-direction:column; gap:6px; font-size:.88rem; }}
.np-dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:8px; }}

/* 상단 화면 이동 메뉴: 알약 모양 · 좁은 화면에서는 줄바꿈 · 스크롤해도 위에 붙어 있음 */
.st-key-navbar {{ position: sticky; top: 3.1rem; z-index: 50; background: {C['bg']}; padding: 6px 0 8px; }}
.st-key-navbar [data-testid="stButtonGroup"], .st-key-navbar [data-baseweb="button-group"],
.st-key-navbar div[role="radiogroup"] {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.st-key-navbar [data-testid="stButtonGroup"] button, .st-key-navbar [data-baseweb="button-group"] button {{
  border-radius: 999px !important; border: 1px solid {C['line']} !important; background: {C['sand']};
  color: {C['muted']}; font-weight: 700; padding: 6px 16px; }}
.st-key-navbar [data-testid="stButtonGroup"] button[aria-checked="true"],
.st-key-navbar [data-testid="stButtonGroup"] button[kind*="Active"],
.st-key-navbar [data-baseweb="button-group"] button[aria-checked="true"] {{
  background: {C['surface']}; color: {C['accent']}; border-color: {C['accent']} !important;
  box-shadow: 0 1px 3px rgba(59,47,39,.12); }}

/* 구역 제목 (번호 + 제목 + 설명) */
.np-sec {{ display:flex; align-items:baseline; gap:10px; margin:1.2rem 0 .5rem; padding-bottom:6px;
  border-bottom:1px solid {C['line']}; }}
.np-sec .n {{ background:{C['accent']}; color:#fff; border-radius:999px; font-size:.72rem; font-weight:800;
  padding:2px 9px; }}
.np-sec .t {{ font-size:1.05rem; font-weight:800; color:{C['ink']}; }}
.np-sec .s {{ font-size:.82rem; color:{C['muted']}; }}
.np-saved {{ font-size:.78rem; color:{C['olive']}; }}
</style>
"""
