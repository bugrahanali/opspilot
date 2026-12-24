"""OpsPilot agent döngüsü (Groq, OpenAI uyumlu API)."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from tools.specs import SYSTEM, TOOL_SPECS, TOOLS

load_dotenv()
client = OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_STEPS = 8

TOOLS_SCHEMA = [{"type": "function", "function": spec} for spec in TOOL_SPECS]
RUNS_DIR = Path(__file__).parent / "runs"


def _save_transcript(messages: list) -> Path:
    RUNS_DIR.mkdir(exist_ok=True)
    path = RUNS_DIR / f"{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    plain = [m if isinstance(m, dict) else m.model_dump(exclude_none=True) for m in messages]
    path.write_text(json.dumps({"model": MODEL, "messages": plain}, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def run(task: str) -> str:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": task},
    ]
    called = []

    for step in range(1, MAX_STEPS + 1):
        resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS_SCHEMA)
        msg = resp.choices[0].message
        messages.append(msg)

        if not msg.tool_calls:
            print(f"[çağrılan araçlar: {', '.join(called) or 'hiçbiri'}]")
            print(f"[konuşma kaydı: {_save_transcript(messages)}]")
            return msg.content

        for call in msg.tool_calls:
            name = call.function.name
            args = json.loads(call.function.arguments)
            print(f"[adım {step}] {name}({json.dumps(args, ensure_ascii=False)})")
            try:
                result = TOOLS[name](**args)
            except Exception as e:
                result = {"error": f"{type(e).__name__}: {e}"}
            print(f"          -> {json.dumps(result, ensure_ascii=False)[:200]}")
            called.append(name)
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, ensure_ascii=False)})

    print(f"[konuşma kaydı: {_save_transcript(messages)}]")
    return "Adım sınırına ulaşıldı, rapor yazılamadı."


if __name__ == "__main__":
    task = " ".join(sys.argv[1:]) or "Kullanıcılar bugün sipariş verirken hata aldığını söylüyor. İncele."
    print(run(task))
