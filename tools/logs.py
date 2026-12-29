"""OpenSearch aracı: uyarı ve hata loglarını benzer mesajlara göre gruplar.

Ham log satırları model context'ini doldurur; aynı mesajın yüzlerce kopyası yerine sayısı ve zaman aralığı döner.
"""
import datetime as dt
import re
import subprocess

import requests

WARN_SEVERITY = 13  # OpenTelemetry: 13-16 uyarı, 17-20 hata, 21-24 ölümcül
# Kafka bu kurulumda yok; toplayıcının sürekli bağlantı uyarıları gerçek hataları listeden itiyor.
NOISY_SERVICE = "otelcol-contrib"
MAX_LOGS = 2000
MAX_GROUPS = 8
MAX_MESSAGE_LENGTH = 250
MAX_LINES = 20


def _base_url() -> str:
    # Demo, OpenSearch'ü her başlangıçta rastgele bir porta bağlıyor.
    out = subprocess.run(["docker", "port", "opensearch", "9200"], capture_output=True, text=True,
                         check=True, timeout=30).stdout
    return f"http://localhost:{out.splitlines()[0].rsplit(':', 1)[1]}"


def _message(source: dict) -> str:
    attributes = source.get("attributes", {})
    detail = next((attributes[k] for k in ("exception.message", "err", "error") if attributes.get(k)), "")
    body = str(source.get("body", ""))
    return body if not detail or str(detail) in body else f"{body}: {detail}"


def _template(message: str) -> str:
    """Kimlik ve sayıları maskeler, böylece yalnız bunlarda ayrılan mesajlar aynı gruba düşer."""
    message = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27}\b|\b[0-9a-f]{16,}\b", "<id>", message, flags=re.IGNORECASE)
    return re.sub(r"\d+", "<n>", message)


def _local_time(timestamp: str) -> str:
    utc = dt.datetime.fromisoformat(timestamp[:19]).replace(tzinfo=dt.timezone.utc)
    return utc.astimezone().strftime("%H:%M:%S")


def _search(service: str | None, start: dt.datetime, end: dt.datetime) -> dict:
    window = {"filter": [{"range": {"@timestamp": {"gte": start.isoformat(), "lt": end.isoformat()}}}]}
    if service:
        window["filter"].append({"term": {"resource.service.name.keyword": service}})
    else:
        window["must_not"] = [{"term": {"resource.service.name.keyword": NOISY_SERVICE}}]
    is_problem = {"range": {"severity.number": {"gte": WARN_SEVERITY}}}
    query = {
        "size": MAX_LOGS,
        "track_total_hits": True,
        "query": {"bool": window},
        "post_filter": is_problem,
        "aggs": {"all": {"filter": {"match_all": {}}}},  # post_filter toplamı etkilemesin diye
        "sort": [{"@timestamp": "desc"}],
        "_source": ["@timestamp", "body", "severity", "resource.service.name", "attributes.exception.message",
                    "attributes.err", "attributes.error"],
    }
    resp = requests.post(f"{_base_url()}/otel-logs-*/_search", json=query, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    groups = {}
    for hit in data["hits"]["hits"]:
        source = hit["_source"]
        name, message = source["resource"]["service.name"], _message(source)
        time = source["@timestamp"]
        group = groups.setdefault((name, _template(message)), {
            "service": name, "severity": source["severity"]["text"].lower(), "count": 0,
            "first": time, "last": time, "example": message[:MAX_MESSAGE_LENGTH]})
        group["count"] += 1
        group["first"] = min(group["first"], time)
        group["last"] = max(group["last"], time)

    ranked = sorted(groups.values(), key=lambda g: -g["count"])
    shown = [g | {"first": _local_time(g["first"]), "last": _local_time(g["last"])} for g in ranked[:MAX_GROUPS]]
    result = {"total_logs": data["aggregations"]["all"]["doc_count"],
              "warning_or_error_logs": data["hits"]["total"]["value"], "groups": shown}
    if not service:
        result["excluded_services"] = [NOISY_SERVICE]
    if len(ranked) > MAX_GROUPS:
        result["groups_not_shown"] = len(ranked) - MAX_GROUPS
    if not result["total_logs"]:
        result["note"] = "Bu aralıkta hiç log yok; bu, servisin sorunsuz olduğunu göstermez."
    return result


def _window(minutes: int) -> tuple[dt.datetime, dt.datetime]:
    now = dt.datetime.now(dt.timezone.utc)
    return now - dt.timedelta(minutes=minutes), now


def search_logs(service: str | None = None, minutes: int = 15) -> dict:
    return _search(service, *_window(minutes))


def read_logs(service: str, contains: str | None = None, minutes: int = 15) -> dict:
    """Bir servisin son log satırları, seviye ayrımı olmadan. contains verilirse yalnız o ifadeyi içerenler."""
    start, end = _window(minutes)
    filters = [{"range": {"@timestamp": {"gte": start.isoformat(), "lt": end.isoformat()}}},
               {"term": {"resource.service.name.keyword": service}}]
    if contains:
        filters.append({"multi_match": {"query": contains, "type": "phrase",
                                        "fields": ["body", "attributes.exception.message", "attributes.err"]}})
    query = {"size": MAX_LINES, "track_total_hits": True, "query": {"bool": {"filter": filters}},
             "sort": [{"@timestamp": "desc"}]}
    resp = requests.post(f"{_base_url()}/otel-logs-*/_search", json=query, timeout=30)
    resp.raise_for_status()
    hits = resp.json()["hits"]
    lines = [f'{_local_time(h["_source"]["@timestamp"])} {h["_source"].get("severity", {}).get("text", "-").lower()} '
             f'{_message(h["_source"])[:MAX_MESSAGE_LENGTH]}' for h in hits["hits"]]
    return {"service": service, "matching_logs": hits["total"]["value"], "latest_lines": lines}
