"""flagd araçları: açık feature flag'leri listeleme ve kapatma.

flagd, OpenTelemetry Demo içindeki flag dosyasını izler; dosya değişince yeni değer birkaç saniyede geçerli olur.
"""
import datetime as dt
import json
import os
from pathlib import Path

FLAG_FILE = Path(os.getenv("OTEL_DEMO_DIR", Path.home() / "Desktop" / "opentelemetry-demo")) / "src/flagd/demo.flagd.json"


def _load() -> dict:
    return json.loads(FLAG_FILE.read_text(encoding="utf-8"))


def _save(data: dict) -> None:
    FLAG_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _is_off(flag: dict) -> bool:
    value = flag["variants"][flag["defaultVariant"]]
    return value in (False, 0, "off") or flag["defaultVariant"] == "off"


def list_active_flags() -> dict:
    flags = _load()["flags"]
    active = [
        {"flag": name, "variant": f["defaultVariant"], "description": f.get("description", "")}
        for name, f in flags.items() if not _is_off(f)
    ]
    changed = dt.datetime.fromtimestamp(FLAG_FILE.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    return {"active_flags": active, "flag_file_last_changed": changed}


def disable_flag(flag_name: str) -> dict:
    data = _load()
    flag = data["flags"].get(flag_name)
    if flag is None:
        return {"error": f"'{flag_name}' diye bir flag yok."}
    if _is_off(flag):
        return {"flag": flag_name, "status": "zaten kapalı"}
    previous = flag["defaultVariant"]
    flag["defaultVariant"] = "off" if "off" in flag["variants"] else next(
        k for k, v in flag["variants"].items() if v in (False, 0))
    _save(data)
    return {"flag": flag_name, "previous": previous, "now": flag["defaultVariant"]}


def set_flag(flag_name: str, variant: str) -> dict:
    """Deney kurulumu için; agent'a verilmez."""
    data = _load()
    flag = data["flags"][flag_name]
    if variant not in flag["variants"]:
        raise ValueError(f"Geçerli varyantlar: {', '.join(flag['variants'])}")
    previous, flag["defaultVariant"] = flag["defaultVariant"], variant
    _save(data)
    return {"flag": flag_name, "previous": previous, "now": variant}
