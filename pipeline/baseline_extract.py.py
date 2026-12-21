import json
import re
import mlflow

def extract_record(line: str) -> dict:
    """Rule-based извлечение из синтетической строки протокола."""
    rec = {}
    m = re.search(r"(\d+)\s*место\s*[—-]\s*([А-ЯЁа-яё]+\s+[А-ЯЁа-яё]+)", line)
    if m:
        rec["place"] = int(m.group(1))
        rec["athlete_name"] = m.group(2).strip()
    m = re.search(r",\s*([А-ЯЁA-Z]{2,}[А-ЯЁа-яё]*)\s*,", line)
    if m:
        rec["organization"] = m.group(1).strip()
    m = re.search(r",\s*(КМС|МС|I|б/р)\s*,", line)
    if m:
        rec["rank"] = m.group(1).strip()
    m = re.search(r"сумма\s*(\d+)", line)
    if m:
        rec["total_points"] = int(m.group(1))
    # дисциплины — упрощённо, по ключевым словам
    disc = {}
    for key, pattern in {
        "swimming_100m": r"плавание\s*100\s*м:\s*([\d:.]+)",
        "run_60m": r"бег\s*60\s*м:\s*([\d.]+)",
        "run_1000m": r"бег\s*1000\s*м:\s*([\d:.]+)",
        "run_2000m": r"бег\s*2000\s*м:\s*([\d:.]+)",
        "shooting": r"стрельба:\s*(\d+)",
    }.items():
        mm = re.search(pattern, line)
        if mm:
            disc[key] = int(mm.group(1)) if key == "shooting" else mm.group(1)
    rec["discipline_results"] = disc
    rec["confidence"] = 1.0  # baseline: rule-based, без оценки уверенности
    return rec

def main():
    with open("eval/protocol_extraction/v0_1.jsonl", encoding="utf-8") as f:
        rows = [json.loads(l) for l in f]

    with mlflow.start_run(run_name="baseline_rule_based_v0.1"):
        mlflow.log_param("approach", "rule_based")
        mlflow.log_param("eval_dataset", "v0_1.jsonl")
        mlflow.log_param("n_examples", len(rows))

        total_fields = 0
        matched_fields = 0
        for row in rows:
            pred = extract_record(row["input"])
            exp = row["expected"]
            for key in exp:
                total_fields += 1
                if pred.get(key) == exp[key]:
                    matched_fields += 1

        acc = matched_fields / total_fields if total_fields else 0.0
        mlflow.log_metric("field_accuracy", acc)
        mlflow.log_metric("matched_fields", matched_fields)
        mlflow.log_metric("total_fields", total_fields)
        print(f"field_accuracy = {acc:.3f} ({matched_fields}/{total_fields})")

if __name__ == "__main__":
    main()