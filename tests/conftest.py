"""pytest 공통 설정 — 프로젝트 폴더를 import 경로에 넣고, 외부 저장소·RSS를 건드리지 않게 막아요."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def no_external_refs(monkeypatch):
    """유사 문장 검사의 '내 예전 글'(보관함·RSS)을 빈 목록으로 → 네트워크·세션 없이 테스트"""
    import domain.analyzer as analyzer
    monkeypatch.setattr(analyzer, "reference_docs", lambda blog_id=None: ())
    yield
