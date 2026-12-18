"""
services/llm.py — AI 호출 (순수 함수)
- call_llm(...) → (text, meta)  · 전역 상태 없음. meta = {model, search_requested, search_used, sources}
- Gemini(무료·Google 검색·사진 이해) / Groq(무료·텍스트) / Claude(유료·사진 이해)
- 429 한도·5xx 서버 붐빔은 잠깐 쉬고 다시 시도, Gemini는 가벼운 모델로 자동 전환
- Gemini 이미지 생성 (실패해도 예외 없이 (None, 안내문))
"""
import base64
import json
import re
import time

import requests

from config import GEMINI_FALLBACK, IMAGE_NEG

RETRY_CODES = {429, 500, 502, 503, 504, 529}   # 한도 초과 + 서버 붐빔(일시적)


def _noop(_msg: str):
    pass


def strip_think(text: str) -> str:
    """일부 모델이 붙이는 <think>…</think> 추론 블록 제거"""
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def extract_json(text: str, kind: str = "object"):
    """AI 답에서 JSON 객체({…}) 또는 배열([…])만 꺼내기. 실패하면 None"""
    pat = r"\{.*\}" if kind == "object" else r"\[.*\]"
    m = re.search(pat, strip_think(text), flags=re.S)
    if not m:
        return None
    raw = m.group(0)
    for cand in (raw, re.sub(r",\s*([}\]])", r"\1", raw)):          # 끝에 쉼표가 남은 흔한 실수도 고쳐서 한 번 더
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            continue
    return None


class _TimedOut:
    """응답 시간 초과·연결 끊김을 '서버 붐빔(504)'처럼 다루기 위한 가짜 응답"""
    status_code = 504

    def __init__(self, why: str):
        self.text = why

    def json(self):
        return {}


def _post_with_retry(do_request, label: str, retries: int = 2, notify=_noop):
    """무료 한도(429)·서버 붐빔(503 등)이면 몇 초 쉬고 최대 2번 더 시도
    응답 시간 초과는 같은 요청을 다시 보내지 않아요(또 오래 걸릴 가능성이 커서 기다림만 길어짐).
    대신 Gemini는 가벼운 모델로 1번 바꿔 보고, 파이프라인은 사진을 더 작게 나눠서 다시 보내요."""
    r = None
    for attempt in range(retries + 1):
        try:
            r = do_request()
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            notify(f"⏳ {label} 응답이 너무 오래 걸려요")
            return _TimedOut(f"응답 시간 초과·연결 끊김: {type(e).__name__}")
        if r.status_code not in RETRY_CODES or attempt == retries:
            return r
        why = "무료 한도에 걸렸어요" if r.status_code == 429 else "서버가 붐벼요"
        wait = 4 + attempt * 2
        notify(f"⏳ {label} {why}. {wait}초 뒤 다시 시도할게요 ({attempt + 1}/{retries})")
        time.sleep(wait)
    return r


def _gemini_once(model, api_key, system, user, temperature, max_tokens, images, search, notify, timeout=180,
                 json_mode=False):
    parts = [{"text": user}]
    for name, b64 in images or []:
        parts.append({"text": f"[사진 파일명: {name}]"})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    if json_mode and not search:
        body["generationConfig"]["responseMimeType"] = "application/json"   # JSON만 → 빠르고 덜 깨져요
    if search:
        body["tools"] = [{"google_search": {}}]
    return _post_with_retry(lambda: requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=body, timeout=timeout), f"Gemini({model})", retries=0 if search else 2, notify=notify)


def _gemini(model, api_key, system, user, temperature, max_tokens, images, search, fallback, notify, timeout=180,
            json_mode=False) -> tuple:
    tries = [(model, search)]
    if search:
        tries.append((model, False))            # Google 검색 한도가 막히면 검색 없이
    if fallback and model != GEMINI_FALLBACK:
        tries.append((GEMINI_FALLBACK, False))  # 그래도 막히면 가벼운 모델로
    r, m, srch = None, model, search
    for m, srch in tries:
        r = _gemini_once(m, api_key, system, user, temperature, max_tokens, images, srch, notify, timeout, json_mode)
        if r.status_code in RETRY_CODES:
            continue
        break
    if isinstance(r, _TimedOut):
        raise TimeoutError(f"Gemini 응답 시간 초과({timeout}초) — 사진이 많거나 서버가 붐벼요")
    if r.status_code >= 400:
        raise RuntimeError(f"Gemini 오류 {r.status_code}: {r.text[:300]}")
    j = r.json()
    cands = j.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini가 답을 주지 않았어요: {json.dumps(j.get('promptFeedback', {}), ensure_ascii=False)[:200]}")
    cand = cands[0]
    text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []) if not p.get("thought"))
    chunks = cand.get("groundingMetadata", {}).get("groundingChunks", []) or []
    um = j.get("usageMetadata") or {}
    meta = {"model": m, "search_requested": search, "search_used": srch,
            "sources": [{"title": c["web"].get("title", ""), "uri": c["web"].get("uri", "")}
                        for c in chunks if "web" in c],
            "usage": {"in": um.get("promptTokenCount"), "out": um.get("candidatesTokenCount")}}
    return text, meta


def _call(provider, model, api_key, system, user, temperature, max_tokens, images, search, fallback, notify,
          timeout=None, json_mode=False) -> tuple:
    meta = {"model": model, "search_requested": search, "search_used": False, "sources": [], "usage": {}}
    if provider == "Gemini":
        return _gemini(model, api_key, system, user, temperature, max_tokens, images, search, fallback, notify,
                       timeout or 180, json_mode)
    if provider == "Groq":
        body = {
            "model": model, "temperature": temperature, "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        if model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "medium"
        r = _post_with_retry(lambda: requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=body, timeout=timeout or 120), "Groq", notify=notify)
        if isinstance(r, _TimedOut):
            raise TimeoutError("Groq 응답 시간 초과")
        if r.status_code >= 400:
            raise RuntimeError(f"Groq 오류 {r.status_code}: {r.text[:300]}")
        j = r.json()
        u = j.get("usage") or {}
        meta["usage"] = {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens")}
        return j["choices"][0]["message"]["content"] or "", meta
    # Claude
    content = [{"type": "text", "text": user}]
    for name, b64 in images or []:
        content += [{"type": "text", "text": f"[사진 파일명: {name}]"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}}]
    r = _post_with_retry(lambda: requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": max_tokens, "temperature": temperature,
              "system": system, "messages": [{"role": "user", "content": content}]},
        timeout=timeout or 120), "Claude", notify=notify)
    if isinstance(r, _TimedOut):
        raise TimeoutError("Claude 응답 시간 초과")
    if r.status_code >= 400:
        raise RuntimeError(f"Claude 오류 {r.status_code}: {r.text[:300]}")
    j = r.json()
    u = j.get("usage") or {}
    meta["usage"] = {"in": u.get("input_tokens"), "out": u.get("output_tokens")}
    return "".join(b.get("text", "") for b in j.get("content", [])), meta


def supports_vision(provider: str) -> bool:
    """사진을 직접 볼 수 있는 모델인지 (Groq 텍스트 모델은 못 봐요)"""
    return provider in ("Gemini", "Claude")


def call_llm(provider: str, model: str, api_key: str, system: str, user: str,
             temperature: float = 0.5, max_tokens: int = 6000, images: list = None,
             search: bool = False, fallback: bool = True, notify=_noop, timeout: int = None,
             json_mode: bool = False) -> tuple:
    """AI 한 번 호출 → (답 텍스트, meta). notify(msg)는 재시도 안내용 콜백(화면 토스트 등).
    timeout: 초 (기본 Gemini 180·나머지 120) · json_mode: Gemini에 JSON 응답 요청
    meta = {model, search_requested, search_used, sources, usage{in,out}, seconds, images_sent}"""
    sent = len(images or []) if supports_vision(provider) else 0
    t0 = time.time()
    text, meta = _call(provider, model, api_key, system, user, temperature, max_tokens,
                       images if sent else None, search, fallback, notify, timeout, json_mode)
    meta["seconds"] = round(time.time() - t0, 1)
    meta["images_sent"] = sent
    return text, meta


# ════════════════════════════════════════════════════════════════
# 이미지 생성 (썸네일 배경 · 섹션 카드 · 무드 사진)
# ════════════════════════════════════════════════════════════════
def _find_image_b64(obj):
    """응답 JSON 어디에 있든 base64 이미지 찾기 (Interactions·generateContent 모두 대응)"""
    if isinstance(obj, dict):
        for k in ("inlineData", "inline_data"):
            if isinstance(obj.get(k), dict) and obj[k].get("data"):
                return obj[k]["data"]
        if obj.get("data") and isinstance(obj.get("data"), str) and len(obj["data"]) > 200 and (
                obj.get("type") == "image" or str(obj.get("mime_type", obj.get("mimeType", ""))).startswith("image")):
            return obj["data"]
        for v in obj.values():
            found = _find_image_b64(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_image_b64(v)
            if found:
                return found
    return None


def generate_ai_image(prompt: str, api_key: str, model_id: str) -> tuple:
    """Gemini 이미지 생성 → (PNG/JPEG bytes 또는 None, 안내 메시지). 실패해도 예외 없이 돌려줘요."""
    if not api_key:
        return None, "Gemini API 키가 없어서 그라데이션 배경으로 대신했어요."
    full = prompt.strip().rstrip(".") + IMAGE_NEG
    tries = [
        ("https://generativelanguage.googleapis.com/v1beta/interactions",
         {"x-goog-api-key": api_key, "Content-Type": "application/json", "Api-Revision": "2026-05-20"},
         {"model": model_id, "input": [{"type": "text", "text": full}],
          "response_format": {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "1:1"}}),
        (f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
         {"x-goog-api-key": api_key, "Content-Type": "application/json"},
         {"contents": [{"role": "user", "parts": [{"text": full}]}],
          "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}),
    ]
    last = ""
    for url, headers, body in tries:
        try:
            r = requests.post(url, headers=headers, json=body, timeout=120)
        except Exception as e:
            last = str(e)
            continue
        if r.status_code == 200:
            b64 = _find_image_b64(r.json())
            if b64:
                return base64.b64decode(b64), "AI 배경을 만들었어요."
            last = "응답에 이미지가 없었어요"
            continue
        last = f"{r.status_code}"
        if r.status_code == 429:
            return None, ("이미지 생성 무료 한도가 없거나 다 썼어요(429). 무료 키는 이미지 모델이 막혀 있는 경우가 많아요. "
                          "그라데이션 배경으로 대신했어요 — 영문 프롬프트를 Gemini 앱에 붙여넣어 만든 뒤 업로드해도 돼요.")
    return None, f"AI 배경을 만들지 못했어요({last}). 그라데이션 배경으로 대신했어요."
