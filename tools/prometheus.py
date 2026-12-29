"""Prometheus aracı: bir servis+span için çağrı/hata sayıları ve zaman çizelgesi."""
import datetime as dt

import requests

PROM = "http://localhost:9090/api/v1"

# OpenTelemetry Collector'ın span'lerden ürettiği sayaç (service_name, span_name, status_code).
METRIC = "traces_span_metrics_calls_total"
BASELINE_LOOKBACK = "7d"


def _query(promql: str, **extra) -> list:
    path = "query_range" if "step" in extra else "query"
    resp = requests.get(f"{PROM}/{path}", params={"query": promql, **extra}, timeout=30)
    resp.raise_for_status()
    return resp.json()["data"]["result"]


def _series_key(row: dict) -> frozenset:
    return frozenset((k, v) for k, v in row["metric"].items() if k != "__name__")


def _per_slice(selector: str, minutes: int, step_minutes: int) -> dict:
    """Her dilimde sayacın kaç arttığını döner: {"19:40": 3, ...}

    increase() kullanılmıyor: az olayda kenar tahmini sayıyı şişiriyor.
    Dilim sınırına yakın olaylar komşu dilime kayabilir; toplam doğrudur.
    """
    now = dt.datetime.now(dt.timezone.utc)
    start_ts = (now - dt.timedelta(minutes=minutes + step_minutes)).timestamp()
    # Pencere bir veri boşluğuna denk gelirse sayacın boşluktan önceki değeri gerekir; yoksa eski toplam yeni sanılır.
    # Seriler ayrı izlenir: toplam alınırsa silinmiş konteynerlerin eski sayaçları da karışır.
    before = {_series_key(r): float(r["value"][1])
              for r in _query(f"last_over_time({selector}[{BASELINE_LOOKBACK}])", time=start_ts)}
    slices = [round(start_ts + i * step_minutes * 60) for i in range(minutes // step_minutes + 2)]
    out = {}
    for row in _query(selector, start=start_ts, end=now.timestamp(), step=f"{step_minutes}m"):
        values = {round(ts): float(v) for ts, v in row["values"]}
        prev = before.get(_series_key(row), 0.0)  # sayaç ilk olayda oluşur, öncesi 0
        for ts in slices:
            if ts not in values:
                continue
            v = values[ts]
            if ts != slices[0]:
                out[ts] = out.get(ts, 0) + round(v - prev if v >= prev else v)  # servis yeniden başlarsa sayaç sıfırlanır
            prev = v
    return {dt.datetime.fromtimestamp(ts).strftime("%H:%M"): n for ts, n in sorted(out.items())}


def error_rate(service: str, span_name: str, minutes: int = 60, step_minutes: int = 5) -> dict:
    labels = f'service_name="{service}", span_name="{span_name}"'
    sel = f"{METRIC}{{{labels}}}"
    sel_err = f'{METRIC}{{{labels}, status_code="STATUS_CODE_ERROR"}}'

    totals = {"ok": 0, "error": 0}
    for r in _query(f"sum by (status_code) (increase({sel}[{minutes}m]))"):
        key = "error" if r["metric"]["status_code"] == "STATUS_CODE_ERROR" else "ok"
        totals[key] += round(float(r["value"][1]))

    # Çağrı sayısı da veriliyor: "hata yok" ile "trafik yok" ayrı şeyler.
    calls_by_slice = _per_slice(sel, minutes, step_minutes)
    errors_by_slice = _per_slice(sel_err, minutes, step_minutes)
    timeline = [{"until": t, "calls": n, "errors": errors_by_slice.get(t, 0)}
                for t, n in calls_by_slice.items() if n]

    total = totals["ok"] + totals["error"]
    return {
        "service": service,
        "span": span_name,
        "window_minutes": minutes,
        "calls": total,
        "errors": totals["error"],
        "error_rate": round(totals["error"] / total, 2) if total else None,
        "timeline": timeline,
    }


def latency(service: str, span_name: str, minutes: int = 10) -> dict:
    """Bir span'in süre yüzdelikleri (p50, p95) ve çağrı sayısı, milisaniye cinsinden."""
    bucket = (f'traces_span_metrics_duration_milliseconds_bucket'
              f'{{service_name="{service}", span_name="{span_name}"}}')
    out = {"service": service, "span": span_name, "window_minutes": minutes}
    for q in (0.5, 0.95):
        rows = _query(f"histogram_quantile({q}, sum by (le) (rate({bucket}[{minutes}m])))")
        value = float(rows[0]["value"][1]) if rows else float("nan")
        out[f"p{int(q * 100)}_ms"] = None if value != value else round(value)  # NaN: hiç çağrı yok
    count = _query(f"sum(increase({bucket.replace('_bucket', '_count')}[{minutes}m]))")
    out["calls"] = round(float(count[0]["value"][1])) if count else 0
    if not out["calls"]:
        from tools.jaeger import _empty_result_note  # ad doğrulaması Jaeger'daki servis/span listesine dayanıyor
        out["note"] = _empty_result_note(service, span_name, minutes)
    return out


if __name__ == "__main__":
    import json
    print(json.dumps(error_rate("payment", "charge", minutes=60), indent=2, ensure_ascii=False))
