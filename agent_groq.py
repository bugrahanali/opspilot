"""OpsPilot agent döngüsü (Groq, OpenAI uyumlu API)."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import BadRequestError, OpenAI

from tools.execute import call_tool
from tools.specs import REQUIRES_APPROVAL, SYSTEM, TOOL_SPECS
from verify import check_report, verify_error_fix, verify_latency_fix

load_dotenv()
client = OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1",
                max_retries=6)  # dakikalık token sınırına takılınca bekleyip tekrar dener
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_STEPS = 15

TOOLS_SCHEMA = [{"type": "function", "function": spec} for spec in TOOL_SPECS]
RUNS_DIR = Path(__file__).parent / "runs"
ACTION_PROMPT = ("Rapor tamam. Şimdi aksiyon kararı: bulduğun soruna uyan bir aksiyon aracı varsa şimdi çağır "
                 "(onayı kod insandan ister). Uygun aksiyon yoksa çağırma, tek cümleyle nedenini yaz.")


def _save_transcript(run: dict) -> Path:
    RUNS_DIR.mkdir(exist_ok=True)
    path = RUNS_DIR / f"{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    run["messages"] = [m if isinstance(m, dict) else m.model_dump(exclude_none=True) for m in run["messages"]]
    path.write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def investigate(task: str, messages: list, tool_log: list) -> str:
    report = None
    for step in range(1, MAX_STEPS + 1):
        try:
            resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS_SCHEMA)
        except BadRequestError as e:
            # Groq şemaya uymayan araç çağrısını sunucuda reddediyor; modele hatayı söyleyip bir kez daha dene.
            print(f"[adım {step}] geçersiz araç çağrısı, tekrar deneniyor: {str(e)[:150]}")
            messages.append({"role": "user", "content": f"Son araç çağrın şemaya uymadı: {e}. Düzeltip tekrar dene."})
            resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS_SCHEMA)
        msg = resp.choices[0].message
        messages.append(msg)

        if not msg.tool_calls:
            if report is None:
                report = msg.content
                if not {t["name"] for t in tool_log} & REQUIRES_APPROVAL:
                    # Modeller düzeltmeyi metinde önerip aracı çağırmamaya eğilimli; kararı ayrı bir adımda soruyoruz.
                    print(f"[adım {step}] rapor yazıldı; aksiyon kararı soruluyor")
                    messages.append({"role": "user", "content": ACTION_PROMPT})
                    continue
                return report
            return f"{report}\n\n**Aksiyon kararı**\n{msg.content}"

        for call in msg.tool_calls:
            name = call.function.name
            args = json.loads(call.function.arguments or "{}")
            print(f"[adım {step}] {name}({json.dumps(args, ensure_ascii=False)})")
            result = call_tool(name, args)
            print(f"          -> {json.dumps(result, ensure_ascii=False)[:200]}")
            tool_log.append({"name": name, "args": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, ensure_ascii=False)})

    return report or "Adım sınırına ulaşıldı, rapor yazılamadı."


def _last_call(tool_log: list, name: str) -> dict | None:
    return next((t for t in reversed(tool_log) if t["name"] == name and "error" not in t["result"]), None)


def _verify(action: str, tool_log: list) -> dict | None:
    """Aksiyonu, agent'ın aksiyondan önce ölçtüğü değerle karşılaştırarak doğrular."""
    if action in ("disable_flag", "start_service"):
        before = _last_call(tool_log, "error_rate")
        if before:
            return verify_error_fix(before["args"]["service"], before["args"]["span_name"],
                                    before["result"].get("error_rate"))
    if action == "set_memory_limit":
        before = _last_call(tool_log, "latency")
        if before:
            return verify_latency_fix(before["args"]["service"], before["args"]["span_name"],
                                      before["result"].get("p50_ms"))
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
    applied = [t for t in tool_log if t["name"] in REQUIRES_APPROVAL
               and not t["result"].get("rejected") and "error" not in t["result"]]
    if applied:
        action = applied[-1]["name"]
        print(f"[doğrulama] {action} sonrası ölçülüyor...")
        verification = _verify(action, tool_log)
        print(f"[doğrulama] {verification['verdict']}: {verification['reason']}" if verification else
              "[doğrulama] yapılamadı: agent aksiyondan önce karşılaştırılacak bir ölçüm yapmadı")

    result = {"model": MODEL, "task": task, "report": report, "tool_log": tool_log,
              "report_problems": problems, "verification": verification, "messages": messages}
    print(f"[kayıt] {_save_transcript(result)}")
    return result


if __name__ == "__main__":
    run(" ".join(sys.argv[1:]) or "Kullanıcılar bugün sipariş verirken hata aldığını söylüyor. İncele.")
