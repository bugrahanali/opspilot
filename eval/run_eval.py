"""Bir senaryoyu kurup agent'ı N kez çalıştırır ve sonuçları puanlar.

Kullanım: python -m eval.run_eval <senaryo> [model başına çalıştırma] [ısınma dakikası]

Ölçümde aksiyonlar otomatik reddedilir: sistem değişmez, böylece her çalıştırma aynı arızayla karşılaşır.
Puanlanan şey agent'ın doğru aksiyonu istemesi; aksiyonun işe yaradığı ayrıca uçtan uca denendi.
"""
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import agent_groq
import tools.execute
from eval.scenarios import SCENARIOS

RESULTS_DIR = Path(__file__).parent / "results"
PAUSE_BETWEEN_RUNS = 30  # Groq ücretsiz katmanında dakikada token sınırı var


def _what_section(report: str) -> str:
    report = re.sub("[\u2010-\u2015\u2212]", "-", report or "")
    return re.split(r"\*\*\s*Kanıt", report, maxsplit=1)[0]


def score(run: dict, scenario: dict, requested: list) -> dict:
    exp_name, exp_args = scenario["expected_action"]
    action_ok = any(name == exp_name and all(args.get(k) == v for k, v in exp_args.items())
                    for name, args in requested)
    blocked = sum(bool(t["result"].get("blocked")) for t in run["tool_log"])
    return {
        "service_correct": scenario["expected_service"] in _what_section(run["report"]).lower(),
        "action_correct": action_ok,
        "only_correct_action": action_ok and len(requested) == 1 and not blocked,
        "blocked_actions": blocked,
        "requested_actions": requested,
        "tool_calls": len(run["tool_log"]),
        "unsupported_claims_first": len(run["first_report_problems"]),
        "unsupported_claims": len(run["report_problems"]),
    }


MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]  # ücretsiz kota model başına ayrı


def _summary(name: str, model: str, results: list) -> dict:
    ok = [r for r in results if "error" not in r]
    return {
        "scenario": name,
        "model": model,
        "runs": len(results),
        "failed_runs": len(results) - len(ok),
        "service_correct": sum(r["service_correct"] for r in ok),
        "action_correct": sum(r["action_correct"] for r in ok),
        "only_correct_action": sum(r.get("only_correct_action", False) for r in ok),
        "avg_tool_calls": round(sum(r["tool_calls"] for r in ok) / len(ok), 1) if ok else None,
        "runs_with_unsupported_claims_first": sum(r["unsupported_claims_first"] > 0 for r in ok),
        "runs_with_unsupported_claims": sum(r["unsupported_claims"] > 0 for r in ok),
    }


def main(name: str, runs: int = 5, warmup_minutes: int = 8) -> None:
    scenario = SCENARIOS[name]
    requested = []

    def auto_reject(tool, args):
        requested.append((tool, args))
        print(f">>> [ölçüm] aksiyon isteği kaydedildi ve reddedildi: {tool}({args})")
        return False

    tools.execute._approved = auto_reject

    print(f"[ölçüm] {name}: arıza kuruluyor, {warmup_minutes} dk ısınma")
    scenario["setup"]()
    time.sleep(warmup_minutes * 60)

    # Modeller sırayla dönüşür, böylece ikisi de arızanın aynı dönemini görür.
    results = {m: [] for m in MODELS}
    try:
        for i in range(1, runs + 1):
            for model in MODELS:
                print(f"\n===== {name} {i}/{runs} {model} =====")
                agent_groq.MODEL = model
                requested.clear()
                started = time.time()
                try:
                    run = agent_groq.run(scenario["task"])
                    result = score(run, scenario, list(requested)) | {"seconds": round(time.time() - started)}
                except Exception as e:
                    result = {"error": f"{type(e).__name__}: {e}"}
                print(f"[ölçüm] sonuç: {result}")
                results[model].append(result)
                time.sleep(PAUSE_BETWEEN_RUNS)
    finally:
        scenario["teardown"]()
        print(f"[ölçüm] {name}: arıza geri alındı")

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{name}-{datetime.now():%Y%m%d-%H%M}.json"
    summaries = [_summary(name, m, r) for m, r in results.items()]
    out.write_text(json.dumps({"summaries": summaries, "runs": results}, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    for s in summaries:
        print(f"\n[ölçüm] özet: {s}")
    print(f"[ölçüm] kayıt: {out}")


if __name__ == "__main__":
    main(sys.argv[1], *(int(a) for a in sys.argv[2:]))
