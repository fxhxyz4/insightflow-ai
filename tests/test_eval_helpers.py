import json

from eval.eval_agent import is_grounded, saved_summaries, tool_ok


def test_is_grounded_accepts_paraphrase_and_rejects_invention():
    titles = [
        "VPS vs shared hosting: which one do you actually need?",
        "Binance CFO is leaving to 'pursue a new venture' after $6.3 billion hack",
        "Costco members can get $5 off the reimagined Ocarina of Time",
    ]
    paraphrase = (
        "1. A discussion on shared hosting versus VPS. 2. The CFO of Binance is leaving the company to "
        "pursue a new venture after a $6.3 billion hack. 3. Costco members can save $5 on Ocarina of Time."
    )
    assert is_grounded(paraphrase, titles)
    assert not is_grounded("Stocks rallied today as the Federal Reserve held interest rates steady.", titles)
    assert not is_grounded("Binance CFO is leaving.", titles)
    assert not is_grounded("anything", [])


def test_tool_ok_rules():
    q_digest = {"type": "digest", "category": "economics"}
    assert tool_ok(q_digest, [{"tool": "build_digest", "arg": "economics"}])
    assert tool_ok(q_digest, [{"tool": "get_articles", "arg": "economics, 2026-11-03"}])
    assert not tool_ok(q_digest, [{"tool": "get_articles", "arg": "design"}])
    q_search = {"type": "search", "keywords": "AI"}
    assert tool_ok(q_search, [{"tool": "search_news", "arg": "latest AI news"}])
    assert not tool_ok(q_search, [{"tool": "list_categories", "arg": ""}])


def test_saved_summaries_merges_models(tmp_path):
    for name, ok in (("phi", 0.8), ("qwen3", 0.6)):
        (tmp_path / f"agent_{name}.json").write_text(
            json.dumps({"summary": {"model": name, "agent_success": ok}, "rows": []})
        )
    table = saved_summaries(tmp_path)
    assert list(table["model"]) == ["phi", "qwen3"]


def test_confidence_table_for_jev(tmp_path, monkeypatch):
    import pandas as pd

    from eval import make_tables

    lab = pd.read_csv(make_tables.ROOT / "eval" / "labelset.csv", dtype=str, keep_default_na=False)
    lab = lab[lab.label != "other"].head(4)
    preds = dict(zip(lab.id, lab.label, strict=False))
    wrong = lab.id.iloc[0]
    preds[wrong] = "design" if lab.label.iloc[0] != "design" else "world"
    conf = dict.fromkeys(lab.id, 0.95) | {wrong: 0.4}
    (tmp_path / "jev.json").write_text(
        json.dumps({"method": "jev", "model_version": "jev-1.13.0", "predictions": preds, "confidence": conf})
    )
    (tmp_path / "llm_phi.json").write_text(json.dumps({"method": "llm_phi", "predictions": preds}))
    monkeypatch.setattr(make_tables, "RESULTS", tmp_path)
    [table] = make_tables.confidence_tables()
    assert "jev-1.13.0" in table and "| 0.0 | 4/4 (100%) | 0.750 |" in table and "| 0.5 | 3/4 (75%) | 1.000 |" in table


def test_agent_tables_list_fallbacks(tmp_path, monkeypatch):
    from eval import make_tables

    row = {
        "id": 4,
        "type": "digest",
        "question": "q",
        "n_expected_titles": 8,
        "agent": {
            "answer": "a",
            "finished": False,
            "fallback": True,
            "tool_calls": [{"tool": "build_digest", "arg": "marketing"}],
            "seconds": 1,
            "tool_ok": True,
            "grounded": True,
            "success": True,
        },
        "plain": {"answer": "", "grounded": False, "success": False},
    }
    s = {
        "model": "phi",
        "variant": "improved",
        "n": 1,
        "agent_tool_ok": 1,
        "agent_success": 1,
        "agent_finished": 0,
        "agent_fallback": 1,
        "plain_success": 0,
        "agent_sec_per_query": 1,
    }
    (tmp_path / "agent_phi.json").write_text(json.dumps({"summary": s, "rows": [row]}))
    monkeypatch.setattr(make_tables, "RESULTS", tmp_path)
    parts = make_tables.agent_tables()
    assert any("Таблиця 4а" in p and "build_digest(marketing)" in p for p in parts)


def test_compare_pair_counts_disagreements():
    import numpy as np

    from eval.compare import compare_pair

    y = np.array(["a", "a", "b", "b"])
    P = {"m1": np.array(["a", "b", "b", "a"]), "m2": np.array(["a", "a", "b", "a"])}
    row = compare_pair(y, P, "m1", "m2")
    assert (row["only_first_wrong"], row["only_second_wrong"], row["both_wrong"]) == (1, 0, 1)
    assert row["d_accuracy"].startswith("-0.250")
