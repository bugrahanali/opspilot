"""Logları ana agent'ın okuması ile alt agent'a okutmayı, kaydedilmiş arıza aralıklarında karşılaştırır.

Kullanım: python -m eval.compare_log_agent <model> [tekrar] [senaryo,senaryo]
Aralıklar OpenSearch'teki loglara dayanır; loglar silinirse yeni aralık eklenmelidir.
"""
import datetime as dt
import json
import re
import sys
import time

import agent_groq
from eval import log_agent
import tools.logs
from eval.run_eval import RESULTS_DIR

CASES = {
    "payment_failure": ("2026-12-29 01:58", "2026-12-29 02:11", "payment"),
    "catalog_lock": ("2026-12-29 02:12", "2026-12-29 02:30", "product-catalog"),
    "service_down": ("2026-12-29 02:31", "2026-12-29 02:39", "shipping"),
    "healthy": ("2026-12-28 01:40", "2026-12-28 01:55", "yok"),
}
TASK = "Kullanıcılar sipariş verirken sorun yaşadığını söylüyor. Son 15 dakikayı loglardan incele."
MAIN_SYSTEM = """Sen bir IT olay inceleme asistanısın. Araçlarla kanıt topla, tahmin yürütme.
Hatayı yukarı taşıyan servisi değil, sorunun başladığı servisi bul. Loglarda sorun görünmüyorsa bunu söyle.
Bitince iki satır yaz:
SERVİS: <sorunun kaynağı olan servisin adı, sorun yoksa yok>
SEBEP: <tek cümle>"""
ANALYZE_SCHEMA = [{"type": "function", "function": {
    "name": "analyze_logs",
    "description": "Log inceleme uzmanına soru sorar; uzman logları okuyup kısa bir özet döner.",
    "parameters": {"type": "object", "properties": {"question": {"type": "string"}, "minutes": {"type": "integer"}},
                   "required": ["question"]},
}}]
PAUSE_SECONDS = 20  # Groq ücretsiz katmanında dakikada token sınırı var


def _replay(start: str, end: str) -> None:
    """Log araçlarının 'son N dakika'sını kayıtlı aralığa sabitler."""
    lo, hi = (dt.datetime.strptime(t, "%Y-%m-%d %H:%M").astimezone() for t in (start, end))
    tools.logs._window = lambda minutes: (max(hi - dt.timedelta(minutes=minutes), lo), hi)


def run_case(mode: str, case: str) -> dict:
    start, end, expected = CASES[case]
    _replay(start, end)
    sub = []

    def analyze(question: str, minutes: int = 15) -> dict:
        summary, usage = log_agent.analyze_logs(question, minutes)
        sub.append(usage)
        return {"summary": summary}

    started = time.time()
    if mode == "single":
        answer, main_usage = log_agent.run_loop(MAIN_SYSTEM, TASK, log_agent.LOG_TOOLS, log_agent.LOG_SCHEMA, 8)
    else:
        answer, main_usage = log_agent.run_loop(MAIN_SYSTEM, TASK, {"analyze_logs": analyze}, ANALYZE_SCHEMA, 8)
    found = re.search(r"SERV[İI]S:\W*([\w-]+)", re.sub("[\u2010-\u2015\u2212]", "-", answer))
    service = found.group(1).lower() if found else None
    return {"mode": mode, "case": case, "expected": expected, "found": service, "correct": service == expected,
            "main_peak_context": main_usage["peak_context_tokens"],
            "total_tokens": main_usage["total_tokens"] + sum(u["total_tokens"] for u in sub),
            "requests": main_usage["requests"] + sum(u["requests"] for u in sub),
            "tools": main_usage["tools"], "sub_tools": [u["tools"] for u in sub],
            "seconds": round(time.time() - started), "answer": answer}


def main(model: str, repeats: int = 2, cases: list | None = None) -> None:
    agent_groq.MODEL = model
    rows = []
    for _ in range(repeats):
        for case in cases or CASES:
            for mode in ("single", "sub_agent"):
                try:
                    row = run_case(mode, case)
                except Exception as e:
                    row = {"mode": mode, "case": case, "error": f"{type(e).__name__}: {str(e)[:300]}"}
                rows.append(row)
                print({k: v for k, v in row.items() if k != "answer"}, flush=True)
                time.sleep(PAUSE_SECONDS)
    out = RESULTS_DIR / f"log_agent-{model.split('-')[-1]}-{dt.datetime.now():%Y%m%d-%H%M}.json"
    out.write_text(json.dumps({"model": model, "rows": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[kayıt] {out}")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2, sys.argv[3].split(",") if len(sys.argv) > 3 else None)
