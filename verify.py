"""Kodla doğrulama: aksiyon sorunu çözdü mü, rapor kanıta dayanıyor mu?

Bu kararlar modele bırakılmaz; model "düzeldi" ya da "baktım" diyebilir ama sayı ve kayıt tutmayabilir.
"""
import json
import re
import time

import requests

from tools.jaeger import JAEGER
from tools.prometheus import error_rate, latency

ERROR_RATE_THRESHOLD = 0.05
LATENCY_IMPROVEMENT = 0.5  # p50 en az yarıya inmeli
# Arıza sürüyorsa %50 hata oranında 10 çağrının hepsinin başarılı olma ihtimali ~0,001.
MIN_CALLS = 10
MAX_WAIT_MINUTES = 10
SETTLE_SECONDS = 30  # flag'in yayılması / konteynerin yeniden başlaması için


def _wait_for_calls(measure) -> dict:
    """Aksiyon sonrası pencerede yeterli çağrı birikene kadar dakikada bir ölçer."""
    time.sleep(SETTLE_SECONDS)
    result = None
    for minute in range(1, MAX_WAIT_MINUTES + 1):
        time.sleep(60)
        result = measure(minute)
        print(f"[doğrulama] {minute}. dk: {result}")
        if result["calls"] >= MIN_CALLS:
            break
    return result


def verify_error_fix(service: str, span_name: str, baseline_rate: float | None) -> dict:
    after = _wait_for_calls(lambda m: error_rate(service, span_name, minutes=m, step_minutes=1) | {"timeline": "..."})
    if after["calls"] < MIN_CALLS:
        verdict, reason = "belirsiz", f"{MAX_WAIT_MINUTES} dk'da yetersiz trafik ({after['calls']} çağrı < {MIN_CALLS})"
    elif after["error_rate"] <= ERROR_RATE_THRESHOLD:
        verdict, reason = "düzeldi", f"{after['calls']} çağrıda hata oranı {after['error_rate']} <= {ERROR_RATE_THRESHOLD}"
    else:
        verdict, reason = "düzelmedi", f"{after['calls']} çağrıda hata oranı {after['error_rate']} > {ERROR_RATE_THRESHOLD}"
    return {"metric": "error_rate", "verdict": verdict, "reason": reason, "before": baseline_rate,
            "after": after["error_rate"], "calls_after": after["calls"]}


def verify_latency_fix(service: str, span_name: str, baseline_p50: float | None) -> dict:
    after = _wait_for_calls(lambda m: latency(service, span_name, minutes=m))
    if after["calls"] < MIN_CALLS or after["p50_ms"] is None:
        verdict, reason = "belirsiz", f"{MAX_WAIT_MINUTES} dk'da yetersiz trafik ({after['calls']} çağrı < {MIN_CALLS})"
    elif baseline_p50 and after["p50_ms"] <= baseline_p50 * LATENCY_IMPROVEMENT:
        verdict, reason = "düzeldi", f"p50 {baseline_p50} ms -> {after['p50_ms']} ms (en az %50 iyileşme)"
    else:
        verdict, reason = "düzelmedi", f"p50 {baseline_p50} ms -> {after['p50_ms']} ms (yeterli iyileşme yok)"
    return {"metric": "latency_p50_ms", "verdict": verdict, "reason": reason, "before": baseline_p50,
            "after": after["p50_ms"], "p95_after": after["p95_ms"], "calls_after": after["calls"]}


def check_report(report: str, tool_log: list[dict]) -> list[str]:
    """Rapordaki kaynak ve servis iddialarını araç kaydıyla karşılaştırır, desteksiz olanları döner."""
    called = {t["name"] for t in tool_log}
    report = re.sub("[\u2010-\u2015\u2212]", "-", report)  # modeller "product‑catalog" gibi Unicode tire kullanabiliyor
    # "note" alanı geçerli ad listesi taşır; orada adı geçen bir servis incelenmiş sayılmaz.
    evidence = " ".join(json.dumps(t["args"]) + json.dumps({k: v for k, v in t["result"].items() if k != "note"})
                        for t in tool_log)
    problems = []

    sources = {
        "Prometheus": {"error_rate", "latency"},
        "Jaeger": {"find_error_traces", "time_breakdown"},
        "trace": {"find_error_traces", "time_breakdown"},
        r"\blog(?!in)": {"search_logs"},
        "flag": {"list_active_flags", "disable_flag"},
    }
    for word, tools in sources.items():
        if re.search(word, report, re.IGNORECASE) and not tools & called:
            problems.append(f"Raporda '{word}' geçiyor ama {' / '.join(sorted(tools))} hiç çağrılmadı.")

    services = requests.get(f"{JAEGER}/services", timeout=10).json()["services"]
    for svc in services:
        if re.search(rf"(?<![\w-]){re.escape(svc)}(?![\w-])", report, re.IGNORECASE) and svc not in evidence:
            problems.append(f"Raporda '{svc}' servisinden bahsediliyor ama hiçbir araç sonucunda yok.")
    return problems
