# 카드·썸네일용 한글 폰트

- `NanumGothic-Bold.ttf`(본문), `NanumGothic-ExtraBold.ttf`(제목) — 나눔고딕
- `NanumPenScript-Regular.ttf` — 나눔손글씨 펜 (카드의 손글씨 라벨·서명)
- 모두 네이버 제공, SIL Open Font License 1.1 (`OFL.txt` 참고)
- 앱은 이 폴더를 가장 먼저 찾고, 없으면 시스템 폰트(Streamlit Cloud는 `packages.txt`의 `fonts-nanum`)를 써요.
- 다른 폰트를 쓰고 싶으면 `.ttf` / `.otf` 파일을 이 폴더에 넣으세요. 파일 이름에 `ExtraBold` → `Bold` 순으로 우선 사용해요.
