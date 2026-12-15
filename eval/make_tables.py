import json
from statistics import median

import pandas as pd

from config.config import ROOT

RESULTS = ROOT / "eval" / "results"
OUT = ROOT / "docs" / "results_tables_ua.md"


def md(df):
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join("" if pd.isna(x) else str(x) for x in row) + " |")
    return "\n".join(lines)


def classification_tables():
    parts = []
    p = RESULTS / "summary_classify.csv"
    if p.exists():
        df = pd.read_csv(p).rename(
            columns={
                "method": "Метод",
                "accuracy": "accuracy",
                "macro_f1": "macro-F1",
                "f1_mixed": "F1 mixed",
                "f1_thematic": "F1 thematic",
                "sec_per_item": "с/новину",
            }
        )
        parts.append("### Таблиця 1. Класифікація за категоріями (ручна вибірка)\n\n" + md(df))
    p = RESULTS / "compare.csv"
    if p.exists():
        df = pd.read_csv(p, keep_default_na=False)
        for subset, title in (("all", "уся вибірка"), ("mixed", "змішані фіди"), ("thematic", "тематичні фіди")):
            part = df[df["subset"] == subset].drop(columns=["subset"])
            if len(part):
                part = part.dropna(axis=1, how="all")
                parts.append(
                    f"### Таблиця 2 ({title}, n = {int(part['n'].iloc[0])}). 95% довірчі інтервали (bootstrap)\n\n"
                    + md(part.drop(columns=["n"]))
                )
        parts.append("`*` у стовпцях d_* означає, що інтервал різниці з baseline не містить 0.")
    return parts


THRESHOLDS = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9)


def confidence_tables():
    parts = []
    lab = pd.read_csv(ROOT / "eval" / "labelset.csv", dtype=str, keep_default_na=False).set_index("id")["label"]
    for path in sorted(RESULTS.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        conf = data.get("confidence")
        if not conf or "predictions" not in data:
            continue
        rows, n = [], len(conf)
        for th in THRESHOLDS:
            kept = [i for i, c in conf.items() if c is not None and c >= th]
            correct = sum(data["predictions"][i] == lab.get(i) for i in kept)
            rows.append(
                {
                    "поріг confidence": th,
                    "покриття": f"{len(kept)}/{n} ({len(kept) / n:.0%})",
                    "accuracy на покритих": f"{correct / len(kept):.3f}" if kept else "-",
                }
            )
        version = data.get("model_version") or "?"
        parts.append(
            f"### Таблиця 5. {data['method']} ({version}): точність залежно від впевненості\n\n"
            + md(pd.DataFrame(rows))
        )
    return parts


def agent_tables():
    parts = []
    p = RESULTS / "summary_agent.csv"
    if p.exists():
        df = pd.read_csv(p)
        medians = {}
        for path in RESULTS.glob("agent_*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            key = (data["summary"]["model"], data["summary"].get("variant", "improved"))
            medians[key] = round(median(r["agent"]["seconds"] for r in data["rows"]), 1)
        if "variant" in df:
            df["agent_sec_median"] = [medians.get((m, v)) for m, v in zip(df["model"], df["variant"], strict=False)]
        parts.append(
            "### Таблиця 3. Агент з інструментами проти тієї ж моделі без інструментів\n\n"
            + md(df.round(3))
            + "\n\nagent_sec_per_query - середнє, agent_sec_median - медіана (стійка до одиничних затримок)."
        )
    fails, fb = [], []
    for path in sorted(RESULTS.glob("agent_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for row in data["rows"]:
            a = row["agent"]
            if a.get("fallback"):
                fb.append(
                    {
                        "Модель": data["summary"]["model"],
                        "#": row["id"],
                        "Запит": row["question"],
                        "grounded": a["grounded"],
                        "Виклики": ", ".join(f"{c['tool']}({c['arg']})" for c in a["tool_calls"]),
                    }
                )
            if not a["success"]:
                fails.append(
                    {
                        "Модель": data["summary"]["model"],
                        "Варіант": data["summary"].get("variant", ""),
                        "#": row["id"],
                        "Запит": row["question"],
                        "tool_ok": a["tool_ok"],
                        "grounded": a["grounded"],
                        "finished": a["finished"],
                        "Відповідь (початок)": a["answer"][:120].replace("\n", " ").replace("|", "/"),
                    }
                )
    if fails:
        parts.append(
            "### Таблиця 4. Запити, які агент не пройшов (розбір причин - docs/agent_tools.md)\n\n"
            + md(pd.DataFrame(fails))
        )
    if fb:
        parts.append(
            "### Таблиця 4а. Запити, де спрацювало повернення результату інструмента (агент не дійшов до Final Answer)\n\n"
            + md(pd.DataFrame(fb))
        )
    return parts


def main():
    parts = (
        ["# Таблиці для Розділу 3 (згенеровано eval/make_tables.py)\n"]
        + classification_tables()
        + agent_tables()
        + confidence_tables()
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"Збережено: {OUT}")


if __name__ == "__main__":
    main()
