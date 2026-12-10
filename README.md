# 📝 블로그 오토파일럿 2.1

네이버 맛집·라이프스타일 블로거용 도우미 — 키워드 발굴(빈집 분석) → 방문 후기·정보성 원고 → 팩트 자동 확인 → 제목 CTR·모바일 미리보기 → 스마트에디터 복사 → 보관함(순위 추적·체험단 CRM).
키가 하나도 없어도 **데모 모드**로 모든 화면을 볼 수 있어요. 발행은 항상 직접 해요 (자동 발행 없음).

## v2.1에서 바뀐 것
- **📸 사진 보드**: 연사·유사컷 자동 묶기(dHash + 색·방향) → 가장 선명한 '✨ 추천 컷' 자동 선택, 사진별 1줄 메모가 원고에 반영,
  ⭐ 대표 썸네일(ZIP `00_대표썸네일.png`), 보정 프리셋 2종 + Before/After, 2장 가로 콜라주, 영수증 아래 30% 가리기
- **화면 이동**: 상단 알약 메뉴 + 버튼을 누르면 해당 화면으로 바로 이동 (입력한 글·사진 유지)
- **시즌 캘린더**: 2026~2028 설날·추석·초복·중복·말복 실제 날짜
- **발행 편의**: 📍 상호명+주소 복사(지도 첨부), 🔄 최근 발행 글 RSS 일괄 매칭
- **기본값 정리**: 블로그 ID·이름은 Secrets `BLOG_ID`·`BLOG_NAME` → 없으면 사이드바에서 입력
- **위생**: 패키지 버전 상한, `.gitignore`, 단위 테스트(`tests/`)

## Streamlit Community Cloud 배포

1. **GitHub 저장소에 올리기** — 이 폴더 *안의* 파일·폴더를 전부 저장소 맨 위에 올려요 (Add file → Upload files 화면에 폴더째 끌어다 놓기).
   맨 위에 `app.py`, `config.py`, `requirements.txt`, `packages.txt`, `services/`, `domain/`, `ui/`, `assets/`, `.streamlit/`가 보이면 정상이에요.
2. **앱 만들기** — share.streamlit.io → Create app → 저장소 선택 → Main file path: `app.py` → Deploy
3. **Secrets 넣기** — 앱 ⋮ → Settings → Secrets에 `secrets.toml.example` 내용을 붙여넣고 값만 바꾸기
4. 코드를 바꾼 뒤에는 앱 ⋮ → **Reboot app**

| 파일 | 역할 |
|---|---|
| `requirements.txt` | 파이썬 패키지 (streamlit, requests, pandas, pillow, shadcn UI, pillow-heif) |
| `packages.txt` | 서버 리눅스 패키지 — `fonts-nanum` (카드 한글 폰트 2순위) |
| `assets/fonts/` | 나눔고딕 Bold·ExtraBold (카드 한글 폰트 1순위, OFL) |
| `.streamlit/config.toml` | 크림·테라코타 테마 |
| `secrets.toml.example` | Secrets 예시 (실제 키는 GitHub에 올리지 말고 Streamlit Secrets에만) |

## 필요한 키 (없어도 그 기능만 꺼져요)

| Secrets | 쓰는 곳 |
|---|---|
| `APP_PASSWORD` | 앱 잠금 + 보관함 서버 임시 저장 허용 |
| `SEARCHAD_*` | 월간 검색량·연관 키워드 |
| `NAVER_API_TYPE`, `NAVER_CLIENT_ID/SECRET` | 블로그·뉴스·지역 검색, 데이터랩 (HUB Application에 블로그·뉴스·지역 검색·검색어 트렌드 추가) |
| `GEMINI_API_KEY` (또는 `GROQ_API_KEY`, `ANTHROPIC_API_KEY`) | 원고·검수·팩트 확인·영수증 읽기·말투 프로필 |
| `BLOG_ID` | 내 블로그 RSS·순위·내부 링크·발행 글 매칭 (사이드바에서 바꿀 수도 있어요) |
| `BLOG_NAME` | 카드·썸네일·워터마크에 보이는 이름 (없으면 '내 블로그') |
| `DATA_REPO`, `GITHUB_TOKEN` | 보관함 영구 저장 (비공개 저장소 + Contents 읽기/쓰기 토큰) |

## 테스트 (내 PC에서)
```bash
pip install -r requirements-dev.txt
pytest -q          # 외부 API 없이 20개 테스트: 원고 파싱·HTML 변환·점수·빈집·CTR·음력 캘린더·유사컷·사진 처리·콜라주
```

## 폴더 구조
자세한 설계와 Phase별 변경 내용은 `ARCHITECTURE.md`를 보세요.

## 문제 해결
- **카드 글자가 □□로 깨짐** → `assets/fonts/`가 올라갔는지 확인 후 Reboot
- **HEIC 사진이 안 열림** → `requirements.txt`에 `pillow-heif`가 있는지 확인 후 Reboot
- **401 "API가 활성화되어 있지 않음"** → NAVER API HUB Application에 해당 검색 API 추가
- **ModuleNotFoundError: services / domain / ui** → 폴더가 저장소 맨 위가 아니라 한 단계 안쪽에 올라간 경우예요. `app.py`와 같은 위치에 폴더가 있어야 해요.
