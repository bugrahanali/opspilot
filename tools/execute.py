"""Araç çalıştırma: tek giriş noktası. Sistemi değiştiren araçlar burada insan onayına takılır."""
import json

from tools.specs import REQUIRES_APPROVAL, TOOLS


def _approved(name: str, args: dict) -> bool:
    answer = input(f"\n>>> Agent sistemi değiştirmek istiyor: {name}({json.dumps(args, ensure_ascii=False)})\n"
                   f">>> Onaylıyor musun? (e/h) ")
    return answer.strip().lower() in ("e", "evet", "y", "yes")


def _decided_action(history: list[dict]) -> str | None:
    return next((t["name"] for t in history if t["name"] in REQUIRES_APPROVAL and "error" not in t["result"]), None)


def call_tool(name: str, args: dict, history: list[dict]) -> dict:
    """history: bu olayda daha önce çağrılan araçlar ({"name", "args", "result"})."""
    if name not in TOOLS:
        return {"error": f"'{name}' diye bir araç yok."}
    # Talimattaki "tek aksiyon" kuralına model her zaman uymuyor; reddedilince başka bir aksiyon deneyebiliyor.
    if name in REQUIRES_APPROVAL and (decided := _decided_action(history)):
        return {"error": f"Bu olayda aksiyon hakkı kullanıldı ({decided}). Yeni aksiyon isteme, raporu yaz.",
                "blocked": True}
    if name in REQUIRES_APPROVAL and not _approved(name, args):
        return {"rejected": True, "message": "İnsan bu aksiyonu reddetti."}
    try:
        return TOOLS[name](**args)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
