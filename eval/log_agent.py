"""Log okuyucu alt agent: logları kendi context'inde inceler, çağırana yalnız kısa bir özet döner."""
import json

from openai import BadRequestError

import agent_groq
from tools.logs import read_logs, search_logs

LOG_TOOLS = {"search_logs": search_logs, "read_logs": read_logs}
LOG_SPECS = [
    {
        "name": "search_logs",
        "description": "Son N dakikadaki uyarı ve hata loglarını benzer mesajlara göre gruplar: servis, sayı, ilk ve son "
                       "zaman, örnek mesaj. service boş bırakılırsa tüm uygulama servisleri.",
        "parameters": {
            "type": "object",
            "properties": {"service": {"type": ["string", "null"]}, "minutes": {"type": "integer"}},
        },
    },
    {
        "name": "read_logs",
        "description": "Bir servisin son 20 log satırını olduğu gibi döner (bilgi satırları dahil). contains verilirse "
                       "yalnız o ifadeyi içeren satırlar. Bir grubu yakından incelemek için.",
        "parameters": {
            "type": "object",
            "properties": {"service": {"type": "string"}, "contains": {"type": ["string", "null"]},
                           "minutes": {"type": "integer"}},
            "required": ["service"],
        },
    },
]
LOG_SCHEMA = [{"type": "function", "function": spec} for spec in LOG_SPECS]
MAX_LOG_STEPS = 6

LOG_SYSTEM = """Sen log inceleme uzmanısın. Sana sorulan soruyu yalnızca logları okuyarak cevapla.
- Hatayı yukarı taşıyan servis ile hatanın başladığı servisi ayır.
- Log bulamamak servisin sağlam olduğunu göstermez; bunu açıkça belirt.
Cevabın en fazla 5 cümle olsun: hangi servis, ne yazmış, kaç kez, hangi saatler arasında. Kısa bir örnek mesaj ekle."""


def run_loop(system: str, task: str, tools: dict, schema: list, max_steps: int) -> tuple[str, dict]:
    """Araçları çağırarak cevaba ulaşır; cevabı ve harcanan token bilgisini döner."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]
    usage = {"requests": 0, "total_tokens": 0, "peak_context_tokens": 0, "tools": []}
    for _ in range(max_steps):
        try:
            resp = agent_groq.client.chat.completions.create(model=agent_groq.MODEL, messages=messages, tools=schema)
        except BadRequestError as e:
            usage["requests"] += 1
            messages.append({"role": "user", "content": f"Son araç çağrın geçersizdi: {str(e)[:300]}. Düzeltip dene."})
            continue
        usage["requests"] += 1
        usage["total_tokens"] += resp.usage.total_tokens
        usage["peak_context_tokens"] = max(usage["peak_context_tokens"], resp.usage.prompt_tokens)
        msg = resp.choices[0].message
        messages.append(msg)
        if not msg.tool_calls:
            return msg.content or "", usage
        for call in msg.tool_calls:
            name = call.function.name
            try:
                result = tools[name](**json.loads(call.function.arguments or "{}"))
            except Exception as e:
                result = {"error": f"{type(e).__name__}: {e}"}
            usage["tools"].append(name)
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, ensure_ascii=False)})
    return "", usage


def analyze_logs(question: str, minutes: int = 15) -> tuple[str, dict]:
    return run_loop(LOG_SYSTEM, f"Son {minutes} dakika. Soru: {question}", LOG_TOOLS, LOG_SCHEMA, MAX_LOG_STEPS)
