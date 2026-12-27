"""Konteyner araçları: kaynak kullanımı ve çalışma durumu okuma, bellek sınırı yükseltme, duran servisi başlatma
(Docker CLI üzerinden)."""
import datetime as dt
import json
import os
import re
import subprocess
import time
from pathlib import Path

import yaml

DEMO_DIR = Path(os.getenv("OTEL_DEMO_DIR", Path.home() / "Desktop" / "opentelemetry-demo"))
OVERRIDE_FILE = DEMO_DIR / "compose.opspilot.yaml"
COMPOSE_FILES = ["compose.yaml", "compose.observability.yaml", "compose.extras.yaml", OVERRIDE_FILE.name]
PROJECT = "opentelemetry-demo"
START_TIMEOUT_SECONDS = 60
MAX_MEMORY_MB = 256
MAX_INCREASE_FACTOR = 4
GO_MEMLIMIT_SHARE = 0.8  # Go'nun sınırı konteynerinkinin altında kalmalı, yoksa çöp toplayıcı devreye girmeden konteyner öldürülür


def _docker(*args: str) -> str:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=True, timeout=120).stdout


def _to_mib(text: str) -> float:
    number, unit = re.match(r"([\d.]+)\s*([KMG]i?B|B)", text).groups()
    return float(number) * {"B": 1 / 2**20, "KiB": 1 / 1024, "kB": 1 / 1024, "MiB": 1, "MB": 1,
                            "GiB": 1024, "GB": 1024}.get(unit, 1)


def _limit_mb(service: str) -> int:
    return int(_docker("inspect", service, "--format", "{{.HostConfig.Memory}}").strip()) // 2**20


def _env(service: str) -> list[str]:
    return _docker("inspect", service, "--format", "{{range .Config.Env}}{{println .}}{{end}}").splitlines()


def _go_memlimit(service: str) -> str | None:
    return next((e.split("=", 1)[1] for e in _env(service) if e.startswith("GOMEMLIMIT=")), None)


def container_stats(service: str | None = None) -> dict:
    """Konteynerlerin CPU ve bellek kullanımı. service boşsa belleği sınırına en yakın 8 konteyner döner."""
    rows = []
    for line in _docker("stats", "--no-stream", "--format", "{{json .}}").splitlines():
        r = json.loads(line)
        used, limit = (_to_mib(x.strip()) for x in r["MemUsage"].split("/"))
        rows.append({"service": r["Name"], "cpu_percent": float(r["CPUPerc"].rstrip("%")),
                     "memory_mib": round(used, 1), "memory_limit_mib": round(limit, 1),
                     "memory_percent_of_limit": round(100 * used / limit, 1)})

    if service:
        rows = [r for r in rows if r["service"] == service]
        if not rows:
            return {"error": f"'{service}' adında çalışan konteyner yok."}
        row = rows[0]
        row["runtime_memory_settings"] = [e for e in _env(service) if e.startswith(("GOMEMLIMIT", "GOGC",
                                                                                     "JAVA_OPTS", "NODE_OPTIONS"))]
        # Go, GOMEMLIMIT'e yaklaşınca çöp toplayıcıyı sık çalıştırır; konteyner sınırından önce bu sınır belirleyicidir.
        gomem = next((e.split("=", 1)[1] for e in row["runtime_memory_settings"] if e.startswith("GOMEMLIMIT=")), None)
        if gomem:
            row["runtime_memory_limit_mib"] = round(_to_mib(gomem), 1)
            row["memory_percent_of_runtime_limit"] = round(100 * row["memory_mib"] / row["runtime_memory_limit_mib"], 1)
        return row
    rows.sort(key=lambda r: -r["memory_percent_of_limit"])
    return {"containers": rows[:8]}


def _container_states() -> dict[str, dict]:
    ids = _docker("ps", "--all", "--quiet", "--filter", f"label=com.docker.compose.project={PROJECT}").split()
    containers = json.loads(_docker("inspect", *ids)) if ids else []
    return {c["Config"]["Labels"]["com.docker.compose.service"]: c for c in containers}


def _local_time(docker_time: str) -> str:
    utc = dt.datetime.fromisoformat(docker_time[:19]).replace(tzinfo=dt.timezone.utc)
    return utc.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def list_stopped_services() -> dict:
    """Çalışmayan servisler. Duran servis trace ve metrik üretmediği için diğer araçlarda görünmez."""
    states = _container_states()
    stopped = [{"service": name, "status": c["State"]["Status"], "exit_code": c["State"]["ExitCode"],
                "stopped_at": _local_time(c["State"]["FinishedAt"])}
               for name, c in sorted(states.items()) if c["State"]["Status"] != "running"]
    return {"total_services": len(states), "stopped_services": stopped}


def start_service(service: str) -> dict:
    """Durmuş bir servisi başlatır ve sağlık kontrolünü bekler. Sadece demo projesindeki servislerde çalışır."""
    container = _container_states().get(service)
    if container is None:
        return {"error": f"'{service}' adında bir servis yok."}
    if container["State"]["Status"] != "exited":
        return {"error": f"'{service}' durmuş değil (durum: {container['State']['Status']})."}

    _docker("start", container["Id"])
    deadline = time.time() + START_TIMEOUT_SECONDS
    while True:
        state = _container_states()[service]["State"]
        health = state.get("Health", {}).get("Status")
        if health != "starting" or time.time() > deadline:
            return {"service": service, "status": state["Status"], "health": health}
        time.sleep(2)


def stop_service(service: str) -> None:
    """Deney kurulumu için; agent'a verilmez."""
    _docker("stop", "--time", "3", _container_states()[service]["Id"])


def set_memory_limit(service: str, memory_mb: int) -> dict:
    """Bir servisin bellek sınırını yükseltir ve servisi yeniden oluşturur. Sadece artırma, üst sınırlı.
    Go servislerinde GOMEMLIMIT de yeni sınıra göre yükseltilir."""
    current = _limit_mb(service)
    if memory_mb <= current:
        return {"error": f"Sadece artırma yapılabilir (şu an {current} MB)."}
    if memory_mb > min(MAX_MEMORY_MB, current * MAX_INCREASE_FACTOR):
        return {"error": f"En fazla {min(MAX_MEMORY_MB, current * MAX_INCREASE_FACTOR)} MB'a çıkarılabilir."}

    previous_go = _go_memlimit(service)
    apply_memory_limit(service, memory_mb)
    result = {"service": service, "previous_limit_mb": current, "new_limit_mb": _limit_mb(service)}
    if previous_go:
        result |= {"previous_gomemlimit": previous_go, "new_gomemlimit": _go_memlimit(service)}
    return result


def apply_memory_limit(service: str, memory_mb: int, go_memlimit_mib: int | None = None) -> None:
    """Sınırı kontrolsüz uygular; agent'a verilmez (deney kurulumu ve set_memory_limit kullanır).
    go_memlimit_mib verilmezse Go servislerinde konteyner sınırının %80'i kullanılır."""
    override = yaml.safe_load(OVERRIDE_FILE.read_text(encoding="utf-8")) if OVERRIDE_FILE.exists() else None
    override = override or {"services": {}}
    entry = override["services"].setdefault(service, {})
    entry["deploy"] = {"resources": {"limits": {"memory": f"{memory_mb}M"}}}
    if _go_memlimit(service):
        go_mib = go_memlimit_mib or int(memory_mb * GO_MEMLIMIT_SHARE)
        entry["environment"] = {"GOMEMLIMIT": f"{go_mib}MiB"}
    OVERRIDE_FILE.write_text("# OpsPilot tarafından yönetilir.\n" + yaml.safe_dump(override, sort_keys=False),
                             encoding="utf-8")

    cmd = ["compose", "--env-file", ".env", "--env-file", ".env.override"]
    for f in COMPOSE_FILES:
        cmd += ["-f", f]
    cmd += ["up", "--detach", "--no-deps", service]
    subprocess.run(["docker", *cmd], cwd=DEMO_DIR, capture_output=True, text=True, check=True, timeout=300)
