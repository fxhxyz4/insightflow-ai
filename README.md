# insightflow-ai

![CI](https://github.com/fxhxyz4/insightflow-ai/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/github/license/fxhxyz4/insightflow-ai)
![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)
![Tests](https://img.shields.io/badge/tests-55%20passed-brightgreen)
![Last commit](https://img.shields.io/github/last-commit/fxhxyz4/insightflow-ai)
![Docker](https://img.shields.io/badge/docker-compose-2496ED?logo=docker&logoColor=white)
![CPU only](https://img.shields.io/badge/runs%20on-CPU%20only-lightgrey)

A scheduled news digest agent (topic: Agentic AI).

**Тема курсової роботи:** Розробка агента для автоматизованого формування періодичного дайджесту новин за розкладом

RSS feeds ▶ category classification ▶ ReAct agent with tools ▶ periodic report.

- **Classification baseline:** TF-IDF + logistic regression (trained on weak labels from topic-specific feeds).
- **AI method:** local LLMs (Phi-4-mini and Qwen3-4B, Q4_K_M, CPU): zero-shot classification with output constrained by a grammar, and the agent (Qwen3-4B by default).
- **Decision model:** [Jev](https://docs.typesafe.ai) (TypeSafe AI, a "System One" model, cloud API). It does not generate text: for a `choice` question it returns the category, probabilities for every category and a confidence value.
- **Remote LLM:** Gemma 4 26B on the department's server (OpenAI-compatible API), same prompt as the local LLMs; used only in the classifier comparison.
- **Agent:** ReAct from scratch (a text loop of Thought/Action/Observation, no frameworks).
- **Agent baseline:** the same model without tools (it cannot see the database, so it makes things up).
- **Five classifiers** are compared under the same protocol on the same data: baseline, Phi-4-mini, Qwen3-4B, Gemma 4 26B, Jev.
- **Daily classifier** (`--model auto`, the default): Jev if `TYPESAFE_API_KEY` is set (it also has an `other` class for sport/celebrity news), otherwise the offline baseline. If Jev is unreachable, the run falls back to the baseline so the report is still produced.

## Installation (Python 3.12)

```zsh
uv venv --seed --python 3.12 .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # optional: TYPESAFE_API_KEY for Jev, schedule, ports
```

`.env` is read by every entry point (CLI, web, scheduler) and by `docker compose`; it is in `.gitignore`. Without a key everything works offline, Jev is simply skipped.
The line `--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu` in `requirements.txt` provides prebuilt `llama-cpp-python` wheels (no compilation).

## Usage

| What                                                                  | Command                                                                         |
| --------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| Check the feeds                                                       | `python -m src.ingest --check`                                                  |
| Collect news                                                          | `python -m src.ingest`                                                          |
| Data snapshot (for reproducibility)                                   | `python -m src.ingest --snapshot`                                               |
| Restore the DB from a snapshot (clean clone)                          | `python -m src.ingest --restore`                                                |
| Classify news (auto) and build the digest, no collection              | `python -m src.run_daily --no-ingest`                                           |
| Prepare a sample for manual labelling                                 | `python -m eval.make_labelset`                                                  |
| Label                                                                 | `python -m eval.label_cli`                                                      |
| Classification evaluation                                             | `python -m eval.eval_classify --models phi qwen3 jev`                           |
| Jev only (needs `TYPESAFE_API_KEY`, ~137 requests, well under a cent) | `python -m eval.eval_classify --models jev`                                     |
| Confidence intervals of differences (bootstrap)                       | `python -m eval.compare`                                                        |
| Agent evaluation                                                      | `python -m eval.eval_agent --models phi qwen3`                                  |
| Tables for the report                                                 | `python -m eval.make_tables` (writes `docs/results_tables_ua.md`)               |
| Chat with the agent (terminal)                                        | `python -m src.chat --trace`                                                    |
| Web interface                                                         | `python -m web` ▶ http://127.0.0.1:8000                                         |
| Daily report                                                          | `python -m src.run_daily [--model auto\|baseline\|jev\|phi --digest-model phi]` |
| Tests (no model needed)                                               | `python -m pytest -q`                                                           |

The same commands are available in the `Makefile` (`make restore`, `make classify`, `make eval-classify`, `make web`, etc.).

**Clean clone, full reproducible run:**

```zsh
python -m src.ingest --restore data/snapshot/2026-12-01.jsonl   # data the classifiers were compared on
python -m src.run_daily --no-ingest                             # categories for items that have none + digest
python -m eval.eval_classify --models phi qwen3 jev gemma4 && python -m eval.compare   # jev and gemma4 need API keys in .env

rm data/news.db
python -m src.ingest --restore data/snapshot/2026-12-04.jsonl   # data the agent was evaluated on (already classified)
python -m eval.eval_agent --models phi qwen3
python -m eval.eval_agent --models phi qwen3 --legacy           # the agent before the fixes, same session
python -m eval.make_tables
```

The notebook `notebooks/insightflow.ipynb` only runs these modules and shows the results.

## Web interface

A single page with no extra dependencies: the ready digest by category, a question box for the agent with the Thought/Action/Observation steps shown live, and buttons to rebuild the digest and to collect fresh news. Long actions run in the background, one at a time.

```zsh
python -m web                           # http://127.0.0.1:8000
docker compose up -d --build web        # http://localhost:8000
WEB_PORT=8081 docker compose up -d web  # if port 8000 is taken
```

The database must be classified before asking the agent (`python -m src.run_daily --no-ingest`).

## Scheduling

- **systemd (Linux):** `deploy/systemd/README.md`.
- **Docker:** `docker compose up -d --build scheduler`. The database (a SQLite file), reports and models live in `./data`, `./reports`, `./models`.
  Web: `docker compose up -d --build web`. Chat: `docker compose run --rm chat`. Browse the DB in a browser: `docker compose --profile tools up db-browser` (then open http://localhost:8080).

## Reproducibility

- `SEED` in `config/config.py`, `temperature=0`, pinned versions in `requirements.txt`.
- Jev is a hosted model: the API only offers the `jev-latest` / `jev-preview` aliases, but every response names the exact build (`jev-1.14.0`). It is saved in `eval/results/jev.json` (`model_version`) together with the confidence and probabilities for every item.
- Gemma 4 26B runs on a server that is not public: without access, use its saved predictions in `eval/results/llm_gemma4.json`.
- Data: RSS feeds change daily, so the source of truth is the snapshots in `data/snapshot/` and `eval/labelset.csv`.
  `2026-12-01.jsonl` (1423 items from 27 feeds, including all of `2026-11-07.jsonl` on which the labelling was done) is the
  data of the classifier comparison; `2026-12-04.jsonl` (1951 items, classified by Jev) is the data of the agent evaluation.
  `--restore FILE` loads a given snapshot, `--restore` alone loads the newest one; it only adds items, so start from an
  empty `data/news.db` to reproduce a result exactly. `--snapshot` names the file after the last collection date.
- The agent's answers depend on the date in its prompt and on which news fall into the "last 24 hours" window, so its
  variants are compared only within one session (see `docs/agent_tools.md`, section 4).
- The test set was pre-labelled with Gemini, then every item was checked and corrected by hand (rules: `docs/labeling.md`). It has 137 news items (another 47 are labelled `other` and are not part of the comparison).

## Results

Full tables: `docs/results_tables_ua.md` (generated by `python -m eval.make_tables`; for Jev it also adds accuracy vs confidence threshold).

| Method                           | accuracy  | macro-F1  | F1 mixed  | F1 thematic | s/item |
| -------------------------------- | --------- | --------- | --------- | ----------- | ------ |
| TF-IDF + LogReg (baseline)       | 0.745     | 0.767     | 0.367     | 0.887       | 0.01   |
| Phi-4-mini (Q4_K_M, local CPU)   | 0.752     | 0.738     | 0.714     | 0.734       | 2.2    |
| Qwen3-4B (Q4_K_M, local CPU)     | 0.701     | 0.669     | 0.278     | 0.763       | 3.5    |
| **Gemma 4 26B (remote server)**  | **0.912** | **0.915** | 0.726     | **0.960**   | 0.16   |
| **Jev 1.14.0 (TypeSafe, cloud)** | **0.905** | **0.910** | **0.821** | 0.933       | 0.42   |

137 hand-checked items, run of 2026-12-01 (Gemma: 2026-12-23); the baseline is trained on 1092 weakly labelled items.
Two methods beat the baseline overall beyond sampling noise (paired bootstrap, 95% CI): Gemma 4 26B, accuracy +0.168
[+0.095; +0.241], and Jev, +0.161 [+0.080; +0.241]. They do not differ from each other: +0.007 [-0.029; +0.044], and 9 of
their errors (12 and 13) are the same. Jev stays the daily default because it returns a confidence value.
On mixed feeds Jev (+0.333 accuracy), Gemma (+0.315) and Phi (+0.259) are all clearly better than the baseline; on topic-specific feeds the baseline is already strong, and the local LLMs are worse than it there.
The most frequent Jev error is world ▶ economics (sanctions, trade, oil). The whole Jev evaluation used
71 321 input tokens (about $0.003). Speeds are not directly comparable: Jev and Gemma run on servers, the local LLMs on a
laptop CPU.

Agent (30 queries, both variants run in one session on 2026-12-15): the right tool was called in 30/30 queries by both
models. With tools Qwen3-4B answered 30/30 and Phi-4-mini 28/30 with real news from the database; the same models without
tools answered 0/30. The fixes (whole-item digest, no repeated calls, tool-result fallback) removed unfinished answers
(Phi 28 ▶ 30, Qwen3 29 ▶ 30 of 30 finished) and changed accuracy by at most one query. Turning off Qwen3's thinking mode
mattered more: before it, answers were cut off by the token limit and a query took 195 s on average, now 81 s.
Details and failure analysis: `docs/agent_tools.md`.

## Structure

```
insightflow-ai/
├── config/              settings: feeds, categories, models, prompts, Jev, .env loader
├── src/                 application: ingest, classifiers, ReAct agent and tools, digest, scheduler, chat
├── web/                 web UI: HTTP server (python -m web) and static page (static/)
├── eval/                evaluation: hand-checked test set, agent queries, comparison scripts
│   └── results/         raw predictions and summaries of every run
├── data/
│   └── snapshot/        frozen news data (JSONL), the source of truth; news.db is rebuilt from it
├── reports/             generated daily digests (not in git)
├── docs/                labelling rules, agent tool analysis, result tables
├── notebooks/           notebook that runs the evaluation and plots results
├── tests/               pytest with a fake LLM and a fake Jev API (no network, no models)
├── deploy/systemd/      service and timer for daily runs
└── .github/workflows/   CI: lint, import check, tests
```
