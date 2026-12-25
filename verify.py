"""Kodla doğrulama: aksiyon sorunu çözdü mü, rapor kanıta dayanıyor mu?

Bu kararlar modele bırakılmaz; model "düzeldi" ya da "baktım" diyebilir ama sayı ve kayıt tutmayabilir.
"""
import json
import re
import time

import requests

from tools.jaeger import JAEGER
from tools.prometheus import error_rate

ERROR_RATE_THRESHOLD = 0.05
# Arıza sürüyorsa %50 hata oranında 10 çağrının hepsinin başarılı olma ihtimali ~0,001.
MIN_CALLS = 10
MAX_WAIT_MINUTES = 10
FLAG_PROPAGATION_SECONDS = 15


def verify_fix(service: str, span_name: str, baseline_rate: float | None) -> dict:
    """Aksiyondan sonra yeterli çağrı birikene kadar bekler, oranı yalnızca aksiyon sonrası pencerede ölçer."""
    time.sleep(FLAG_PROPAGATION_SECONDS)
    after = None
    for minute in range(1, MAX_WAIT_MINUTES + 1):
        time.sleep(60)
        after = error_rate(service, span_name, minutes=minute, step_minutes=1)
        print(f"[doğrulama] {minute}. dk: {after['calls']} çağrı, {after['errors']} hata")
        if after["calls"] >= MIN_CALLS:
            break

    if after["calls"] < MIN_CALLS:
        verdict, reason = "belirsiz", f"{MAX_WAIT_MINUTES} dk'da yetersiz trafik ({after['calls']} çağrı < {MIN_CALLS})"
    elif after["error_rate"] <= ERROR_RATE_THRESHOLD:
        verdict, reason = "düzeldi", f"{after['calls']} çağrıda hata oranı {after['error_rate']} <= {ERROR_RATE_THRESHOLD}"
    else:
        verdict, reason = "düzelmedi", f"{after['calls']} çağrıda hata oranı {after['error_rate']} > {ERROR_RATE_THRESHOLD}"
    return {"verdict": verdict, "reason": reason, "before": baseline_rate,
            "after": after["error_rate"], "calls_after": after["calls"], "errors_after": after["errors"]}


def check_report(report: str, tool_log: list[dict]) -> list[str]:
    """Rapordaki kaynak ve servis iddialarını araç kaydıyla karşılaştırır, desteksiz olanları döner."""
    called = {t["name"] for t in tool_log}
    report = re.sub("[\u2010-\u2015\u2212]", "-", report)  # modeller "product‑catalog" gibi Unicode tire kullanabiliyor
    # "note" alanı geçerli ad listesi taşır; orada adı geçen bir servis incelenmiş sayılmaz.
    evidence = " ".join(json.dumps(t["args"]) + json.dumps({k: v for k, v in t["result"].items() if k != "note"})
                        for t in tool_log)
    problems = []

    sources = {
        "Prometheus": "error_rate",
        "Jaeger": "find_error_traces",
        "trace": "find_error_traces",
        "flag": "list_active_flags",
    }
    for word, tool in sources.items():
        if re.search(word, report, re.IGNORECASE) and tool not in called and not (
                word == "flag" and "disable_flag" in called):
            problems.append(f"Raporda '{word}' geçiyor ama {tool} hiç çağrılmadı.")

    services = requests.get(f"{JAEGER}/services", timeout=10).json()["services"]
    for svc in services:
        if re.search(rf"(?<![\w-]){re.escape(svc)}(?![\w-])", report, re.IGNORECASE) and svc not in evidence:
            problems.append(f"Raporda '{svc}' servisinden bahsediliyor ama hiçbir araç sonucunda yok.")
    return problems
