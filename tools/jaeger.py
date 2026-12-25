"""Jaeger aracı: son N dakikadaki trace'lerde hatanın başladığı span'leri bulur."""
import datetime as dt

import requests

JAEGER = "http://localhost:8080/jaeger/ui/api/v3"


def _iso(t: dt.datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def _empty_result_note(service: str, operation: str, minutes: int) -> str:
    # Boş sonuç açıklanmazsa model servis/span adını yanlış yazdığını sanıp ad uyduruyor.
    note = f"Son {minutes} dakikada bu servis+span için hiç trace yok."
    services = requests.get(f"{JAEGER}/services", timeout=10).json()["services"]
    if service not in services:
        return note + f" '{service}' diye bir servis yok. Geçerli servisler: {', '.join(sorted(services))}."
    ops = requests.get(f"{JAEGER}/operations", params={"service": service}, timeout=10).json()["operations"]
    names = sorted({o["name"] for o in ops if "health" not in o["name"].lower()})
    if operation not in names:
        return note + f" '{operation}' bu serviste yok. Geçerli span adları: {', '.join(names)}."
    return note + " Servis ve span adı doğru; bu aralıkta trafik olmamış. Daha geniş bir aralık dene."


def find_error_traces(service: str, operation: str, minutes: int = 15) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    params = {
        "query.service_name": service,
        "query.operation_name": operation,
        "query.start_time_min": _iso(now - dt.timedelta(minutes=minutes)),
        "query.start_time_max": _iso(now),
        "query.search_depth": 50,
    }
    resp = requests.get(f"{JAEGER}/traces", params=params, timeout=30)
    if resp.status_code == 404:
        return {"total_traces": 0, "error_traces": 0, "errors": [],
                "note": _empty_result_note(service, operation, minutes)}
    resp.raise_for_status()

    spans = []
    for rs in resp.json()["result"]["resourceSpans"]:
        svc = next(a["value"]["stringValue"] for a in rs["resource"]["attributes"]
                   if a["key"] == "service.name")
        for ss in rs["scopeSpans"]:
            for s in ss["spans"]:
                s["service"] = svc
                spans.append(s)

    errors = [s for s in spans if s.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR")]

    # Hatanın başladığı span: alt ağacında başka hatalı span olmayan hatalı span.
    # Sadece doğrudan çocuğa bakmak yetmiyor; zincirde hatasız ara span'ler olabiliyor.
    children = {}
    for s in spans:
        children.setdefault(s.get("parentSpanId"), []).append(s)
    error_ids = {s["spanId"] for s in errors}

    def has_error_below(span_id):
        return any(c["spanId"] in error_ids or has_error_below(c["spanId"])
                   for c in children.get(span_id, []))

    result = []
    for s in errors:
        if has_error_below(s["spanId"]):
            continue
        messages = [a["value"].get("stringValue", "")
                    for e in s.get("events", []) for a in e.get("attributes", [])
                    if a["key"] == "exception.message"]
        result.append({
            "time": dt.datetime.fromtimestamp(int(s["startTimeUnixNano"]) / 1e9).strftime("%H:%M:%S"),
            "trace_id": s["traceId"],
            "service": s["service"],
            "span": s["name"],
            "message": (messages[0] if messages else s.get("status", {}).get("message", ""))[:200],
        })

    return {
        "total_traces": len({s["traceId"] for s in spans}),
        "error_traces": len({s["traceId"] for s in errors}),
        "errors": sorted(result, key=lambda r: r["time"]),
    }


def _fetch_spans(service: str, operation: str, minutes: int, depth: int) -> list:
    now = dt.datetime.now(dt.timezone.utc)
    params = {
        "query.service_name": service,
        "query.operation_name": operation,
        "query.start_time_min": _iso(now - dt.timedelta(minutes=minutes)),
        "query.start_time_max": _iso(now),
        "query.search_depth": depth,
    }
    resp = requests.get(f"{JAEGER}/traces", params=params, timeout=30)
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    spans = []
    for rs in resp.json()["result"]["resourceSpans"]:
        svc = next(a["value"]["stringValue"] for a in rs["resource"]["attributes"]
                   if a["key"] == "service.name")
        for ss in rs["scopeSpans"]:
            for s in ss["spans"]:
                s["service"] = svc
                s["start"], s["end"] = int(s["startTimeUnixNano"]), int(s["endTimeUnixNano"])
                spans.append(s)
    return spans


def time_breakdown(service: str, operation: str, minutes: int = 10) -> dict:
    """Bir isteğin süresinin hangi serviste geçtiğini bulur.

    Her span için "kendi süresi" = toplam süre - çocuk span'lerin kapladığı süre.
    Bir servisin kendi süresi yüksekse zaman o servisin içinde (CPU, GC, kilit) harcanıyor demektir;
    çağırdığı servisleri beklemekle geçmiyor.
    """
    spans = _fetch_spans(service, operation, minutes, depth=20)
    if not spans:
        return {"traces": 0, "note": _empty_result_note(service, operation, minutes)}
    # Tarayıcı ve proxy span'leri ağ ve istemci süresini de içerir; sunucu tarafına odaklanıyoruz.
    spans = [s for s in spans if s["service"] not in ("frontend-web", "frontend-proxy", "load-generator")]

    children = {}
    for s in spans:
        children.setdefault(s.get("parentSpanId"), []).append(s)

    def self_time(s):
        covered, cursor = 0, s["start"]
        for c in sorted(children.get(s["spanId"], []), key=lambda c: c["start"]):
            start, end = max(c["start"], cursor), min(c["end"], s["end"])
            if end > start:
                covered += end - start
                cursor = end
        return max(s["end"] - s["start"] - covered, 0)

    traces = {s["traceId"] for s in spans}
    by_service = {}
    for s in spans:
        by_service[s["service"]] = by_service.get(s["service"], 0) + self_time(s)
    roots = [s for s in spans if s["service"] == service and s["name"] == operation]
    avg_total = sum(r["end"] - r["start"] for r in roots) / len(roots) / 1e6 if roots else None
    ranking = sorted(by_service.items(), key=lambda kv: -kv[1])[:6]
    return {
        "traces": len(traces),
        "avg_request_ms": round(avg_total) if avg_total else None,
        "avg_self_time_ms_by_service": {svc: round(ns / len(traces) / 1e6) for svc, ns in ranking},
    }


if __name__ == "__main__":
    import json
    out = find_error_traces("checkout", "oteldemo.CheckoutService/PlaceOrder", minutes=60)
    print(json.dumps(out, indent=2, ensure_ascii=False))
