import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from config.config import CATEGORIES
from config.runtime import CATEGORY_HINTS, CLASSIFY_MAX_CHARS, JEV_DEFAULTS, JEV_QUESTION
from src.classify import OTHER_HINT

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class JevError(RuntimeError):
    pass


def has_key():
    return bool(os.environ.get("TYPESAFE_API_KEY", "").strip())


class JevClient:
    def __init__(self, api_key=None, base_url=None, model=None, timeout=None, retries=None, session=None):
        self.api_key = (api_key or os.environ.get("TYPESAFE_API_KEY", "")).strip()
        if not self.api_key:
            raise JevError("Не задано TYPESAFE_API_KEY (додайте його в .env, див. .env.example)")
        base = base_url or os.environ.get("TYPESAFE_BASE_URL") or JEV_DEFAULTS["base_url"]
        self.url = base.rstrip("/") + "/v1/systemone"
        self.model = model or os.environ.get("TYPESAFE_DEFAULT_MODEL") or JEV_DEFAULTS["model"]
        self.timeout = timeout or JEV_DEFAULTS["timeout"]
        self.retries = JEV_DEFAULTS["retries"] if retries is None else retries
        self.session = session or requests.Session()

    def evaluate(self, state, questions):
        payload = {"model": self.model, "state": state, "questions": questions}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        for attempt in range(self.retries + 1):
            try:
                resp = self.session.post(self.url, json=payload, headers=headers, timeout=self.timeout)
            except requests.RequestException as e:
                if attempt == self.retries:
                    raise JevError(f"мережа: {type(e).__name__}: {e}") from e
            else:
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code not in RETRY_STATUS or attempt == self.retries:
                    try:
                        detail = resp.json().get("detail", resp.text)
                    except ValueError:
                        detail = resp.text
                    raise JevError(f"HTTP {resp.status_code}: {str(detail)[:300]}")
            time.sleep(min(2**attempt, 20))
        raise JevError("вичерпано спроби")


def build_question(allow_other=False):
    criteria = {c: CATEGORY_HINTS[c] for c in CATEGORIES}
    if allow_other:
        criteria["other"] = OTHER_HINT.split(": ", 1)[1]
    return {"type": "choice", "instructions": JEV_QUESTION, "criteria": criteria}


class JevClassifier:
    def __init__(self, client=None, allow_other=False, min_confidence=None, workers=1):
        self.client = client or JevClient()
        self.name = "jev"
        self.allow_other = allow_other
        self.choices = CATEGORIES + (["other"] if allow_other else [])
        self.question = {"category": build_question(allow_other)}
        if min_confidence is None and os.environ.get("JEV_MIN_CONFIDENCE"):
            min_confidence = float(os.environ["JEV_MIN_CONFIDENCE"])
        self.min_confidence = min_confidence
        self.workers = max(1, int(workers))
        self.details = []
        self.model_version = None
        self.input_tokens = 0

    def _ask(self, text):
        t0 = time.time()
        data = self.client.evaluate(text[:CLASSIFY_MAX_CHARS], self.question)
        latency = time.time() - t0
        ans = (data.get("answers") or {}).get("category") or {}
        choice = str(ans.get("choice", "")).lower()
        label = choice if choice in self.choices else "invalid"
        conf = ans.get("confidence")
        if (
            self.allow_other
            and self.min_confidence is not None
            and conf is not None
            and conf < self.min_confidence
            and label != "invalid"
        ):
            label = "other"
        return label, {
            "choice": choice,
            "confidence": conf,
            "probabilities": ans.get("probabilities") or {},
            "latency": round(latency, 3),
            "model": data.get("model"),
            "input_tokens": (data.get("usage") or {}).get("input_tokens", 0),
        }

    def _record(self, detail):
        self.details.append(detail)
        self.model_version = detail["model"] or self.model_version
        self.input_tokens += detail["input_tokens"] or 0

    def predict_one(self, text):
        label, detail = self._ask(text)
        self._record(detail)
        return label

    def predict(self, texts, progress=False):
        texts = list(texts)
        bar = None
        if progress:
            from tqdm import tqdm

            bar = tqdm(total=len(texts), desc=self.name)
        out = []
        if self.workers == 1:
            for t in texts:
                out.append(self._ask(t))
                bar and bar.update()
        else:
            with ThreadPoolExecutor(self.workers) as pool:
                for res in pool.map(self._ask, texts):
                    out.append(res)
                    bar and bar.update()
        if bar:
            bar.close()
        for _, detail in out:
            self._record(detail)
        return [label for label, _ in out]
