"""OpsPilot agent döngüsü (Groq, OpenAI uyumlu API)."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from tools.execute import call_tool
from tools.specs import REQUIRES_APPROVAL, SYSTEM, TOOL_SPECS
from verify import check_report, verify_fix

load_dotenv()
client = OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_STEPS = 10

TOOLS_SCHEMA = [{"type": "function", "function": spec} for spec in TOOL_SPECS]
RUNS_DIR = Path(__file__).parent / "runs"


def _save_transcript(run: dict) -> Path:
    RUNS_DIR.mkdir(exist_ok=True)
    path = RUNS_DIR / f"{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    run["messages"] = [m if isinstance(m, dict) else m.model_dump(exclude_none=True) for m in run["messages"]]
    path.write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def investigate(task: str, messages: list, tool_log: list) -> str:
    for step in range(1, MAX_STEPS + 1):
        resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS_SCHEMA)
        msg = resp.choices[0].message
        messages.append(msg)

        if not msg.tool_calls:
            return msg.content

        for call in msg.tool_calls:
            name = call.function.name
            args = json.loads(call.function.arguments or "{}")
            print(f"[adım {step}] {name}({json.dumps(args, ensure_ascii=False)})")
            result = call_tool(name, args)
            print(f"          -> {json.dumps(result, ensure_ascii=False)[:200]}")
            tool_log.append({"name": name, "args": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, ensure_ascii=False)})

    return "Adım sınırına ulaşıldı, rapor yazılamadı."


def _fix_target(tool_log: list) -> tuple[str, str, float | None] | None:
    """Doğrulanacak servis/span: agent'ın en son ölçtüğü error_rate."""
    for t in reversed(tool_log):
        if t["name"] == "error_rate":
            return t["args"]["service"], t["args"]["span_name"], t["result"].get("error_rate")
    return None


def run(task: str) -> dict:
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}]
    tool_log = []
    report = investigate(task, messages, tool_log)
    print("\n" + report + "\n")

    problems = check_report(report, tool_log)
    print("[rapor kontrolü] " + ("tüm iddialar araç sonuçlarıyla destekleniyor" if not problems
                                else "desteksiz iddialar:\n  - " + "\n  - ".join(problems)))

    verification = None
    applied = [t for t in tool_log if t["name"] in REQUIRES_APPROVAL and "now" in t["result"]]
    if applied:
        target = _fix_target(tool_log)
        if target:
            service, span, before = target
            print(f"[doğrulama] {service}/{span} aksiyon sonrası ölçülüyor (önce: {before})")
            verification = verify_fix(service, span, before)
            print(f"[doğrulama] {verification['verdict']}: {verification['reason']}")
        else:
            print("[doğrulama] yapılamadı: agent hiç hata oranı ölçmedi, karşılaştıracak değer yok")

    result = {"model": MODEL, "task": task, "report": report, "tool_log": tool_log,
              "report_problems": problems, "verification": verification, "messages": messages}
    print(f"[kayıt] {_save_transcript(result)}")
    return result


if __name__ == "__main__":
    run(" ".join(sys.argv[1:]) or "Kullanıcılar bugün sipariş verirken hata aldığını söylüyor. İncele.")
