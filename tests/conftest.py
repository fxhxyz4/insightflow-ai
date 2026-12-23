import pytest


@pytest.fixture(autouse=True)
def no_real_jev(monkeypatch):
    for var in (
        "TYPESAFE_API_KEY",
        "TYPESAFE_BASE_URL",
        "TYPESAFE_DEFAULT_MODEL",
        "JEV_MIN_CONFIDENCE",
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "MODEL",
        "CLASSIFIER",
    ):
        monkeypatch.delenv(var, raising=False)
