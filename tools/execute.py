"""Araç çalıştırma: tek giriş noktası. Sistemi değiştiren araçlar burada insan onayına takılır."""
import json

from tools.specs import REQUIRES_APPROVAL, TOOLS


def _approved(name: str, args: dict) -> bool:
    answer = input(f"\n>>> Agent sistemi değiştirmek istiyor: {name}({json.dumps(args, ensure_ascii=False)})\n"
                   f">>> Onaylıyor musun? (e/h) ")
    return answer.strip().lower() in ("e", "evet", "y", "yes")


def call_tool(name: str, args: dict) -> dict:
    if name not in TOOLS:
        return {"error": f"'{name}' diye bir araç yok."}
    if name in REQUIRES_APPROVAL and not _approved(name, args):
        return {"rejected": True, "message": "İnsan bu aksiyonu reddetti."}
    try:
        return TOOLS[name](**args)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
