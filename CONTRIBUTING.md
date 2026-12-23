# Contributing / Running the project

## 1. Setup

The project targets **Python 3.12**. Other versions may have no prebuilt `llama-cpp-python` wheels, and pip would then try to compile it.

```zsh
uv venv --seed --python 3.12 .venv

# or with plain venv, if python3.12 is installed
python3.12 -m venv .venv
```

### Activate the virtual environment

Do this in **every new terminal** before running anything.

```zsh
source .venv/bin/activate              # bash / zsh
source .venv/bin/activate.fish         # fish
.venv\Scripts\activate                 # Windows (cmd / PowerShell)

python --version                       # should print 3.12.x
deactivate                             # leave the environment
```

### Install dependencies

```zsh
pip install -r requirements.txt
python -c "import llama_cpp, sklearn, feedparser, pandas; print('ok', llama_cpp.__version__)"
```

`requirements.txt` starts with `--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu`,
so `llama-cpp-python` is installed from a prebuilt CPU wheel (no compilation).

In VS Code: `Ctrl+Shift+P` ▶ _Python: Select Interpreter_ ▶ `.venv`.

### Settings (`.env`, optional)

```zsh
cp .env.example .env      # then put TYPESAFE_API_KEY=... there for Jev
```

`.env` is in `.gitignore` and is read by every entry point (CLI, web, scheduler) and by `docker compose`.
Variables already set in the shell win over `.env`. Without a key everything works offline and Jev is skipped.
Check the key: `source .env && curl -s https://api.typesafe.ai/v1/models -H "Authorization: Bearer $TYPESAFE_API_KEY"`.

## 2. Typical workflow

```zsh
python -m src.ingest --check           # test the RSS feeds, saves nothing
python -m src.ingest                   # collect news into data/news.db
python -m src.ingest --restore         # fresh clone: rebuild data/news.db from the latest snapshot (adds, never overwrites)
python -m src.ingest --restore data/snapshot/2026-12-01.jsonl   # a specific snapshot (2026-12-01: classifiers, 2026-12-04: agent)
python -m src.ingest --snapshot        # freeze the data: data/snapshot/<last collection date>.jsonl
python -m src.run_daily --no-ingest    # classify the restored news (auto: jev with a key, else baseline) and build the digest
```

If you collected into an **empty** `data/news.db`, run `--restore` **before** `--snapshot`: a snapshot of only today's news
would not contain the items of `eval/labelset.csv`. `--restore` only adds items, so to reproduce a result exactly, delete
`data/news.db` first and restore the snapshot that result was made on.
Check that all labelled items are in the DB:

```zsh
python - <<'PY'
import sqlite3, pandas as pd
ids = set(pd.read_csv("eval/labelset.csv", dtype=str)["id"])
db = {r[0] for r in sqlite3.connect("data/news.db").execute("SELECT id FROM articles")}
print("in DB:", len(db), "| labelled found:", len(ids & db), "of", len(ids))
PY
```

```zsh
python -m eval.make_labelset           # build eval/labelset.csv (once; never overwritten)
python -m eval.label_cli               # label by hand: 1-6 categories, 0 other, b back, q quit

python -m eval.eval_classify --models phi --limit 20   # quick trial, saved to eval/results/trial/ (downloads the model on first run)
python -m eval.eval_classify --models jev --limit 10   # quick Jev trial (needs TYPESAFE_API_KEY), eval/results/trial/
python -m eval.eval_classify --models phi qwen3 jev    # full comparison with the TF-IDF baseline
python -m eval.eval_classify --models jev              # only Jev; summary_classify.csv still lists every saved method
python -m eval.eval_classify --models gemma4           # only the remote Gemma (needs LLM_BASE_URL and LLM_API_KEY)
python -m eval.compare                                 # confidence intervals of the differences (paired bootstrap)
python -m eval.eval_agent --models phi qwen3           # agent with tools vs the same model without tools (needs classified news)
python -m eval.eval_agent --models phi qwen3 --legacy  # the agent before the fixes (no tool-result fallback, no repeat guard, hard digest cut); run in the same session
python -m eval.make_tables                             # tables for the note: docs/results_tables_ua.md (+ Jev confidence table)

python -m src.chat --trace             # talk to the agent, show Thought/Action/Observation steps
python -m web                          # web interface: http://127.0.0.1:8000 (digest + agent with live steps)
python -m src.run_daily                # collect + classify (auto) + write reports/latest.md (no local LLM needed)
python -m src.run_daily --model baseline   # force the offline baseline
python -m src.run_daily --model phi --digest-model phi   # same, with LLM classification and summaries
```

Results are written to `eval/results/` (JSON per method and `summary_*.csv`).
The notebook `notebooks/insightflow.ipynb` only calls these modules and displays the results:

```zsh
python -m ipykernel install --user --name insightflow
jupyter lab
```

## 3. Models

Local LLMs are defined in `config/runtime.py` (`MODELS`). Default model of the agent: `qwen3` (30/30 in the agent evaluation, Phi-4-mini 28/30, at the same speed).
Default classifier of the daily run: `auto` (Jev with a key, otherwise the TF-IDF baseline).

| Name    | Model                       | Note                                |
| ------- | --------------------------- | ----------------------------------- |
| `phi`   | Phi-4-mini-instruct, Q4_K_M | second model for the comparison     |
| `qwen3` | Qwen3-4B, Q4_K_M            | agent default; thinking mode is off |

GGUF files are downloaded from Hugging Face on first use and cached (`~/.cache/huggingface`, or `./models` in Docker).
The project runs on CPU only.

**Jev** (`src/jev.py`) is not a local LLM: it is TypeSafe AI's hosted decision model, called over HTTP
(`POST {TYPESAFE_BASE_URL}/v1/systemone`). It is used only for classification (`--models jev`, `--model jev|auto`),
not for the agent or summaries, because it does not generate text. It returns the category together with
probabilities and a confidence value, which `eval/results/jev.json` keeps for every item.
`/v1/models` only lists the aliases `jev-latest` / `jev-preview`, but every response names the exact build
(`jev-1.14.0` on 2026-12-01); it is saved as `model_version` in `eval/results/jev.json`. Put it and the run date into the report.

**Remote Gemma** (`src/remote.py`, `REMOTE_MODELS` in `config/runtime.py`) runs on a server with an OpenAI-compatible API.
It is used only in the classification comparison (`--models gemma4`), with the same prompt as the local LLMs.

## 4. Run on a schedule

### systemd (Linux, no Docker)

See `deploy/systemd/README.md`. In short:

```zsh
mkdir -p ~/.config/systemd/user
cp deploy/systemd/insightflow.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now insightflow.timer
systemctl --user list-timers | grep insightflow
```

### Docker

SQLite is just a file, so there is no separate database container: `data/news.db` lives in `./data`
and is mounted into the container together with `./reports` and `./models`.

```zsh
docker compose up -d --build scheduler        # scheduler: runs at RUN_AT (07:00 and 19:00 by default)
docker compose up -d --build web              # web interface at http://localhost:8000
WEB_PORT=8081 docker compose up -d web        # another host port, if 8000 is taken
docker compose logs -f scheduler              # follow the logs
docker compose run --rm chat                  # interactive agent in a container
docker compose run --rm eval python -m eval.eval_classify --models phi
docker compose --profile tools up db-browser  # optional: browse news.db at http://localhost:8080
docker compose down                           # stop
```

Settings (classification model, summary model, run times, timezone) are environment variables in `docker-compose.yml`,
filled from `.env`: `MODEL` (`auto` by default), `DIGEST_MODEL`, `RUN_AT`, `TZ`, `TYPESAFE_*`. The web service also reads
`WEB_MODEL` (default model of the agent), `CLASSIFIER`, `HOST` and `PORT`.

## 5. Tests

```zsh
python -m pytest -q
ruff check . && ruff format --check .   # lint, settings in pyproject.toml
```

The tests use a fake LLM (`tests/fakes.py`) and a fake Jev HTTP session (`tests/test_jev.py`), so they need neither a model,
a key nor network access; `tests/conftest.py` removes `TYPESAFE_API_KEY` from the environment for every test.
The same tests run in CI (`.github/workflows/ci.yml`).
