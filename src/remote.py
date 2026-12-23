import os
import time

import requests

from config.config import SEED
from config.runtime import REMOTE_DEFAULTS, REMOTE_MODELS

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class RemoteError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class RemoteLLM:
    def __init__(self, name, api_key=None, base_url=None, session=None, retries=None):
        if name not in REMOTE_MODELS:
            raise ValueError(f"Невідома модель '{name}'. Доступні: {list(REMOTE_MODELS)}")
        self.name = name
        self.model = REMOTE_MODELS[name]
        key = (api_key or os.environ.get("LLM_API_KEY", "")).strip()
        base = (base_url or os.environ.get("LLM_BASE_URL", "")).strip()
        if not key or not base:
            raise RemoteError("Не задано LLM_BASE_URL або LLM_API_KEY (додайте їх у .env, див. .env.example)")
        self.url = base.rstrip("/") + "/chat/completions"
        self.headers = {"Authorization": f"Bearer {key}"}
        self.retries = REMOTE_DEFAULTS["retries"] if retries is None else retries
        self.session = session or requests.Session()
        self.constrained = True
        self.model_version = None
        self.input_tokens = 0

    def _post(self, payload):
        for attempt in range(self.retries + 1):
            try:
                resp = self.session.post(
                    self.url, json=payload, headers=self.headers, timeout=REMOTE_DEFAULTS["timeout"]
                )
            except requests.RequestException as e:
                if attempt == self.retries:
                    raise RemoteError(f"мережа: {type(e).__name__}: {e}") from e
            else:
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code not in RETRY_STATUS or attempt == self.retries:
                    raise RemoteError(f"HTTP {resp.status_code}: {resp.text[:300]}", resp.status_code)
            time.sleep(min(2**attempt, 20))

    def _complete(self, messages, max_tokens, **extra):
        data = self._post(
            {
                "model": self.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0,
                "seed": SEED,
                **extra,
            }
        )
        self.model_version = data.get("model") or self.model_version
        self.input_tokens += (data.get("usage") or {}).get("prompt_tokens", 0)
        return data["choices"][0]["message"]["content"] or ""

    def chat(self, messages, max_tokens=256, stop=None):
        return self._complete(messages, max_tokens, **({"stop": stop} if stop else {}))

    def choose(self, messages, choices):
        if self.constrained:
            try:
                text = self._complete(messages, 12, structured_outputs={"choice": list(choices)})
                return text.strip().lower()
            except RemoteError as e:
                if e.status not in (400, 422):
                    raise
                self.constrained = False
        return self._complete(messages, 12).strip().strip(".*\"'`").lower()
