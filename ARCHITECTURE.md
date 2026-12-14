# 블로그 오토파일럿 3.0 — 설계안

## 1. 폴더 구조

```
blog-autopilot/
├─ app.py                  현관: 화면 설정 → 테마 → 비밀번호 잠금 → 사이드바 → 탭 6개 연결
├─ config.py               상수·팔레트·CSS·모델 목록·시즌 시드·글 유형·Settings(사이드바 선택값 묶음)
├─ services/               바깥 세상과 통신 (Streamlit 화면 코드 없음)
│  ├─ naver_api.py         검색광고, 블로그·뉴스·지역 검색, 데이터랩, RSS, 순위, 문서수 병렬 조회
│  ├─ llm.py               call_llm() → (text, meta) 순수 함수, 재시도·폴백, 이미지 생성
│  ├─ storage.py           보관함 저장소 추상화 (GitHub / 서버 파일 / 세션) + 자동 임시저장
│  └─ media.py             사진 전처리(캐시), 한글 폰트, 요약 카드·매거진 썸네일, ZIP
├─ domain/                 블로그 로직
│  ├─ prompts.py           모든 프롬프트 템플릿
│  ├─ analyzer.py          키워드 점수, 품질검사, 유사 문장, 체험단 검사, 발행 준비도, 팩트체크 보조
│  ├─ parser.py            AI 답 → 원고 구조, 표·카드 내용 추출, 발행용 HTML
│  ├─ hunter.py            🏚 주제 하나 → 빈집 키워드 자동 탐색 (연관어 2단계 확장 + 상위 글 조사 + 기회 점수)
│  ├─ writer.py            AI 작업 흐름 (생성·사람처럼 다듬기·제목·시드·체험단·섹션 사진·자동 확인)
│  ├─ style.py             v3 문체 프로필 14항목 + 실측 숫자, 규칙 정리(예문·고유명사 제거), style_prompt
│  ├─ quality.py           v3 자연스러움 검사, 사실 보존 검사, 근거 없는 경험, 콘텐츠 품질 100점, 발행 전 경고
│  ├─ storyline.py         v3 사진 기록(P01…), 분석 정리, 기획 정규화·검증(사진 정확히 한 번), 사진 사용 추적
│  ├─ pipeline.py          v3 고품질 파이프라인(분석+기획 → 원고 → 편집), 단계 상태·이어 하기, 차별화 인터뷰
│  ├─ learning.py          v3 수정 이력(문장 diff) → 반복 수정만 규칙 후보
│  ├─ factcheck.py         v3 팩트 확인 (한 자료 = 가게 이름 + 값), 상태 5종, AI 판정 재검사
│  ├─ performance.py       v3 성과 분석 (입력값만, 중앙값·글 수, 리뉴얼 추천, CSV)
│  ├─ compare.py           v3 v2.1 vs v3.0 지표 비교
│  └─ demo.py              데모 데이터
├─ ui/
│  ├─ sidebar.py           키·모델 입력 → Settings 반환
│  ├─ photo_board.py       📸 사진 보드 (유사컷·추천 컷·메모·대표 썸네일·보정·콜라주·가리기)
│  ├─ components.py        지표 카드, 발행 준비도, 원고 결과 화면, 점수 올리기, 발행 도구, commit_post
│  ├─ tab_discover.py      🔥 주제 발굴
│  ├─ tab_review.py        ✍️ 방문 후기
│  ├─ tab_info.py          📚 정보성 글
│  ├─ tab_archive.py       🗂 보관함 (+ 자동 임시저장 복구, 📈 성과 분석)
│  ├─ tab_style.py         🧠 내 문체 (v3: 프로필 만들기·고치기·초기화)
│  ├─ learning_ui.py       🧠 수정 이력 기록·규칙 승인/거절/초기화
│  ├─ quality_ui.py        📊 품질 점수·발행 전 경고·한눈에 보기·자동 개선·되돌리기·전후 비교
│  ├─ performance_ui.py    📈 성과 입력·CSV·비교
│  ├─ tab_calendar.py      📅 시즌 캘린더
│  └─ tab_guide.py         📌 운영 가이드
├─ assets/fonts/           나눔고딕 Bold·ExtraBold + 나눔손글씨 펜 (OFL) — 카드 한글 폰트
├─ tests/                  pytest 단위 테스트 (외부 API 없음)
├─ .streamlit/config.toml  테마
├─ requirements.txt (버전 상한) / requirements-dev.txt (pytest) / packages.txt / secrets.toml.example / .gitignore
```

**의존 방향**: `ui → domain → services → config` 한 방향만. 서비스 함수는 `cfg`(Settings)나 키를 인자로 받고 전역 변수를 읽지 않아요.

## 2. 핵심 흐름

```
사이드바 ─► Settings(cfg) ─► 각 탭 render(cfg)
                               │
  버튼 클릭 ─► domain.writer.write_post(cfg, …) ─► services.llm.call_llm() → (text, meta)
                               │
                 ui.components.commit_post(slot, post, kw)
                   ├─ st.session_state[slot] = post      (화면 표시)
                   └─ services.storage.autosave_draft()   (자동 임시저장 · 데모 제외)
```

## 3. Phase별 변경 명세

### Phase 1 — 아키텍처 리팩토링 & 병목·버그 (완료)
| 항목 | 변경 내용 | 파일 |
|---|---|---|
| 모듈 분리 | 3,288줄 단일 파일 → 22개 모듈. 탭은 `render(cfg)` 함수 | 전체 |
| 전역 `LLM_META` 제거 | `call_llm()`이 `(text, meta)` 반환. 재시도 안내는 `notify` 콜백 | services/llm.py, domain/writer.py |
| 사진 재처리 | `_prep_one(name, size, md5, _data)` `@st.cache_data` → 같은 사진은 리런해도 다시 줄이지 않음 | services/media.py |
| 카드·ZIP 재생성 | `make_card`·`make_magazine_thumbnail`·사진 ZIP 캐시 | services/media.py |
| 문서수 조회 | 최대 40개 → `ThreadPoolExecutor(5)` 병렬 + 진행률 + 429 재시도 + 1시간 캐시 | services/naver_api.py, ui/tab_discover.py |
| 키워드 입력 시 자동 검색 | 상위 노출 글은 버튼·인터뷰·원고 생성 때만 1회 조회, 키워드별 세션 캐시 | ui/tab_review.py |
| 한글 폰트 | `assets/fonts` → 시스템 폰트 → 실패 시 화면·사이드바 안내 | services/media.py, ui/components.py |
| 자동 임시저장 | 생성·다시 쓰기·검수·자동 수정·직접 수정 직후 저장(최근 15개), 보관함에서 복구 | services/storage.py, ui/components.py, ui/tab_archive.py |
| 저장소 추상화 | github / local(비밀번호 있을 때) / session. GitHub 409 충돌 시 최신 sha로 1회 재시도 | services/storage.py |
| 복사 버튼 보안 | 원고 HTML을 스크립트에 넣을 때 `< > &` 이스케이프, `st.iframe` 우선 사용 | ui/components.py |
| 디자인 정돈 | 제목 위계(h3/h4), 라벨 굵기, 비활성 버튼, 구역 제목 컴포넌트 `section_title` | config.py |

### Phase 2 — 맛집 파워블로거 킬러 기능 6종 (완료)
| 기능 | 변경 내용 | 파일 |
|---|---|---|
| 빈집 분석 · 시드 | 문서수 조회를 `display=10`으로 바꿔 **같은 호출 수로** 상위 10개 `postdate`까지 받음 → `vacancy_stats()` 평균 경과일·6개월+ 노후 비율·제목에 키워드가 없는 비율 40 + 평균 경과일(120일=35) + 3개월+ 비율 25 → 빈집 점수(50↑ 빈집·25↑ 보통), 키워드별 상위 10개 글 근거 표 → 표·TOP5 카드·배지·'빈집 점수' 정렬. 시드는 지역+상황 분리(`split_region`, 공릉배달→공릉+배달) 후 짧은 조합 + 이번 달 음식만(`build_seeds`), 🎄 시즌 표시 | services/naver_api.py `blog_stats_parallel`, domain/analyzer.py, ui/tab_discover.py |
| 사진 파이프라인 | HEIC/HEIF 업로드(pillow-heif 있으면 자동 등록, 없으면 안내), EXIF 촬영 시각순 정렬 토글, ZIP 옵션: GPS 삭제(기본 켬)·966px(기본 켬)·워터마크. HEIC는 ZIP에서 JPG로 변환 | services/media.py `process_photo` `sort_by_shot_time`, ui/tab_review.py, ui/components.py |
| 영수증·메뉴판 추출 | 비전 AI가 영수증·메뉴판·간판만 읽어 JSON → 가게 이름·먹은 메뉴(수량·가격)·총액·주소·전화·영업시간. 이미 적은 칸은 덮어쓰지 않음 | domain/prompts.py `RECEIPT_PROMPT`, domain/writer.py `extract_receipt` `receipt_to_fields` |
| 동적 말투 프로필 | 사이드바에서 블로그 ID 입력 → RSS 최근 10~20편 → 예문 없는 추상 규칙 저장(`data.profile`), 두 글쓰기 탭이 자동 사용. 유사 문장 검사는 보관함 발행 글 + 내 RSS 최근 글 + (누리 블로그일 때만) 예전 원문, 겹친 글 제목까지 표시 | ui/sidebar.py, domain/analyzer.py `reference_docs` `copy_matches`, services/storage.py `load_profile` |
| 내부 링크 추천 | 지역·메뉴 토큰(공릉역→공릉 포함) 매칭으로 내 과거 글 2~3개 추천(같은 키워드 글은 제외) → 본문 하단 `▶ 함께 보면 좋은 글` 삽입/교체, 복사 HTML에서 링크 클릭 가능 | domain/analyzer.py `related_posts` `insert_related_block`, ui/components.py `related_links_box`, domain/parser.py |
| 체험단 CRM | 레코드 필드 `agency·visit_due·post_due·benefit_value`, 상태 '방문 예정' 추가, 보관함 '체험단 일정 등록' 폼·D-Day 배너(7일 이내·지난 것)·월별 제공 가치 KPI·막대그래프, 방문 후기 탭에서 일정과 연결해 저장하면 그 레코드에 원고가 채워짐, 가이드 분석이 일정·제공가치까지 추출, 캘린더에 🎁 마감 표시 | services/storage.py `new_sponsor_record`, domain/analyzer.py `sponsor_deadlines` `sponsor_value_by_month`, ui/tab_archive.py, ui/tab_review.py |

### Phase 3 — 상용급 UX·에디터 (완료)
| 기능 | 변경 내용 | 파일 |
|---|---|---|
| 360px 모바일 미리보기 | 발행 도구의 토글 → 네이버 앱 폭 휴대폰 프레임(상태바·블로그 헤더·제목·본문·태그), 올린 사진을 실제 위치에 썸네일로 배치, 예상 스크롤 화면 수·문단 평균 줄 수·6줄 넘는 긴 문단 경고, 고른 제목의 모바일 잘림 안내 | ui/components.py `mobile_preview`, domain/analyzer.py `mobile_readability`, services/media.py `thumb_data_uri` |
| 제목 CTR 진단 | 제목 후보마다 24자 컷라인(뒤쪽 흐리게), 키워드 앞배치, 숫자 포함, 광고성 금칙어 배지 + 100점 점수 + 👑 추천. 제목 프롬프트도 '키워드로 시작·핵심은 앞 24자·20~30자'로 맞춤 | domain/analyzer.py `title_ctr`, ui/components.py `title_panel`, domain/prompts.py |
| 스마트에디터 ONE 복사 옵션 | ① 깔끔 서식(p·b·br·a만, 기본값) / 꾸민 서식 ② 사진 자리 표시 빼고 복사 ③ #️⃣ 해시태그 원클릭 복사. 복사 HTML의 링크는 클릭 가능 | domain/parser.py `body_to_html(clean=…)` `strip_photo_marks`, ui/components.py `copy_text_button` |
| 배포 패키지 | requirements.txt 최소 버전 지정(pillow-heif 포함), packages.txt(fonts-nanum), README.md 배포·키·문제 해결 안내, 운영 가이드 탭 갱신 | requirements.txt, packages.txt, README.md, ui/tab_guide.py |

### 추가 — 🏚 빈집 키워드 자동 찾기
| 단계 | 내용 |
|---|---|
| ① 상위 글 제목 | 주제 그대로 검색한 상위 10개 제목에서 자주 나오는 메뉴·상황 단어(2회 이상) → '지명 + 단어' 롱테일 후보 |
| ② 연관어 확장 | 검색광고: 주제·'지명+맛집/역/동'(지명 단독은 다른 뜻으로 읽혀 쓰지 않음) → 연관어 중 검색량 상위 5개 + 제목 단어 조합 5개로 한 번 더 (최대 3회 호출) |
| ③ 후보 | 지명 포함 + 최소 검색량 이상 + 다른 뜻 단어(휴가·보양식·부동산 등) 제외 + AI 관련성 검수(1회), 주제 자체 제외, 최대 40개 (키 없으면 제목 단어 + 상황 단어 20개 조합) |
| ④ 조사 | 후보마다 블로그 상위 10개 글 작성일·제목·문서수 (5개씩 병렬) |
| ⑤ 기회 점수 | 빈집 점수 55% + 경쟁 낮음(문서수÷검색량, 로그) 25% + 검색량(로그) 20%, 이유 문장·근거 표·CSV, 글쓰기 탭으로 바로 보내기 |
| 화면 | 주제 발굴 탭 기본 화면: 쓰기 좋은 키워드 5개 카드(쉬운 이유 + 바로 쓰기 버튼), 숫자·근거는 '자세히 보기', 시드 방식은 '고급' 토글 |


### v2.1 — 사진 반자동화 · 화면 이동 · 시즌 데이터 · 테스트
| 항목 | 변경 내용 | 파일 |
|---|---|---|
| 유사컷 묶기 | dHash(9×8 흑백, 64비트) 해밍 거리 ≤ 6 **+ 평균 색 거리 ≤ 28 + 같은 방향**, 묶음 대표와만 비교(줄줄이 연결 없음). 묶음마다 FIND_EDGES 표준편차 × 해상도 보정이 가장 높은 1장 = `is_best` | services/media.py `dhash_bytes` `group_similar` `analyze_photos` |
| 사진 보드 | `(이름, 크기, md5)` 캐시, 사진 지문별 세션 상태(사용·메모·가리기·대표), 처음엔 추천 컷만 선택, 다른 버튼의 변경은 `queue_board_changes`로 다음 실행에 반영 | ui/photo_board.py |
| 보정 프리셋 | `원본 유지` / `실내 맛집 톤업`(1.07·1.06·1.09·따뜻하게·언샵) / `밝은 카페·디저트`(1.09·1.03·1.05·회색 기준 화이트밸런스 50%·언샵), Before/After, ZIP 전체·대표 썸네일에 적용 | services/media.py `apply_tone` `process_photo(tone_preset=…)` |
| 콜라주 | `make_collage_2up(a, b, width=966, gap=12)` 3:4 가운데 자르기 → `collage_01.jpg`로 보드 편입, 원본 2장은 자동 해제 | services/media.py, ui/photo_board.py |
| 메모 바인딩 | 프롬프트에 `[파일명 - 1줄 메모]` 목록 + 파일명 정확히 쓰기·메모 외 맛 평가 금지 | domain/prompts.py `build_user_prompt(photo_notes=…)` |
| 대표 썸네일 | ⭐ 사진(보정 적용) + 1순위 제목 → `make_magazine_thumbnail`, ZIP `00_대표썸네일.png` | ui/tab_review.py `review_thumbnail`, services/media.py `photos_zip(extra_files=…)` |
| 가리기 | 아래 30% GaussianBlur, 영수증 읽기의 근거 사진은 자동으로 켬 | services/media.py `blur_bottom_area` |
| 화면 이동 | `st.session_state["active_page"]` + `st.segmented_control`(없으면 radio) 알약 메뉴, `ui.components.go_to(화면, 키워드)`. 모든 화면을 그리고 안 보이는 화면은 CSS로 숨김 → 입력·업로드 유지, flex-wrap·sticky | app.py, config.py `PAGES`, ui/components.py |
| 보안·설정 | hero `html.escape`, 블로그 ID·이름 기본값은 `default_blog_id()`/`default_blog_name()`(Secrets → 사이드바). `set_cfg`/`get_cfg`는 공용 컴포넌트·유사 문장 검사가 쓰고 있어 유지 | app.py, config.py, ui/sidebar.py |
| 음력·절기 | `LUNAR_SEASON_EVENTS` 2026~2028 설날·추석·초복·중복·말복(우주항공청 월력요항·한국천문연구원 기준), 표가 있는 해는 대략 복날 항목 제외 | config.py, domain/analyzer.py `upcoming_events` |
| 발행 편의 | 📍 상호명+주소 복사, 🔄 RSS 일괄 매칭(제목 같음 > 키워드 포함 > 제목 단어 50%↑, 1:1) → URL·발행 완료 | ui/components.py, domain/analyzer.py `match_published`, ui/tab_archive.py |
| 테스트 | `tests/test_core.py` 20개 (parser·analyzer·media) | tests/ |


### v3.0 — 개인화 AI 블로거 (방문 후기 품질)

**원칙**: 기능 수보다 결과물 품질. 기존 데이터·출력 형식·정보성 글은 그대로, 같은 기능은 새로 만들지 않고 고도화.

#### 고품질 파이프라인 (`domain/pipeline.py`)
```
입력(키워드·가게 정보·메모·인터뷰·사진 기록·말투·상위 글·체험단)
  └ input_hash → session["pipe_state"] (같은 입력이면 끝난 단계 재사용)
① plan   : 사진 ≤8장 & 사진 보는 모델 → ANALYZE_PLAN_PROMPT 1번 (분석+기획 JSON)
           사진 9장+ → PHOTO_ANALYSIS_PROMPT 8장씩 → PLAN_PROMPT(글자만)
           사진 못 보는 모델 → 분석 '미분석' + PLAN_PROMPT
           JSON 실패 → 'JSON만 다시' 1번 → 그래도 실패면 사진 순서대로 기본 기획(fallback)
           validate_storyline: 없는 id 삭제 · 중복 1번만 · 빠진 사진은 같은 유사컷/가까운 촬영시각 섹션으로 · 4장+ 섹션 분할
② write  : REVIEW_V3_PROMPT (글 기획 + 사진 분석 글자, 사진은 다시 안 보냄) → ===확인후보=== 분리
③ edit   : writer.polish_post(mode="review") — naturalness_report로 찾은 문장부터 고침 → preservation_check
           (사진 파일명·숫자·출처·체험단 필수 조건) → 빠지면 RESTORE_PROMPT 1번 → 그래도 빠지면 원래 본문 유지
실패 → StageError(stage) · state["failed"], 끝난 단계는 유지
```
사진 분석 캐시: `session["_photo_ai_cache"]["{md5}|{model}"]` — 인터뷰 때 분석한 결과를 원고 때 재사용.
원고 메타: `_pipeline`(단계별 calls·seconds·tokens), `_photo_plan`(plan·report·analyses·files), `_ai_original`, `_versions`(최근 5개), `_draft_before_edit`.

#### 문체 프로필 v3 (`domain/style.py`, `data["profile"]`)
`{"version": 3, "fields": {14개 항목}, "stats": {실측}, "learned_rules": [{signal, rule, evidence, status}], "source", "updated", "blog_id", "blog_name"}`
예전 `style_guide` 문자열은 `fields["legacy"]`로 읽어서 그대로 써요. 과거 글 원문은 AI에 보내지 않아요(유사 문서 검사에만).

#### 수정 이력 학습 (`domain/learning.py`, `data["edit_history"]` 최대 30건)
기록: AI 원고·최종본·문장 단위 변경·지운/넣은 표현·구조(문장·문단 길이·이모티콘)·제목.
신호(signal) → 서로 다른 글 2편 이상(표현 추가·단어 삭제는 3편)에서 반복될 때만 후보. 키워드·숫자 들어간 단어 제외.
문장 길이는 '고쳐 쓴 문장 쌍'끼리만, 문단 판단은 분량이 80% 이상 남았을 때만 (지운 문장에 휘둘리지 않게).
승인(approved)만 `style_prompt`에 들어가요. 거절한 규칙은 다시 후보로 안 올라와요.

#### 콘텐츠 품질 (`domain/quality.py`)
항목 점수 = (규칙 + min(AI, 규칙+0.2)) / 2. AI 감점 지적은 원고에 실제로 있는 문장만 채택. 발행 준비도(형식)와 별개.
발행 전 경고: 근거 없는 직원·대기·동행인·냄새·붐빔 서술, [✍️] 빈칸, 확인 안 된 가격·날짜, 확인 후보.

#### 팩트 확인 (`domain/factcheck.py`)
v2.1 버그: 여러 자료의 숫자를 합집합으로 모아 '확인' → v3: 자료 1개 안에서 가게 이름(다른 지점이면 제외) + 값·단위가 모두 있어야 '확인됨'.
AI 판정 '확인됨'도 인용 자료로 다시 검사해 낮출 수 있어요. 예전 상태(확인/다름/못찾음)는 새 상태로 읽어요.

#### 테스트
`tests/test_v3_style.py`, `test_v3_pipeline.py`, `test_v3_performance.py`, `test_v3_compare.py` — 가짜 AI(FakeAI)로 시나리오 실행.
실제 Gemini·Claude·Groq 호출 품질은 API 키가 필요해서 이 테스트로는 확인하지 못해요.
