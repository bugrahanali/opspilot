"""OpsPilot agent döngüsü (Gemini)."""
import json
import os
import sys

from dotenv import load_dotenv
from google import genai
from google.genai import types

from tools.specs import SYSTEM, TOOL_SPECS, TOOLS

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
MAX_STEPS = 8

DECLARATIONS = [
    types.FunctionDeclaration(name=t["name"], description=t["description"],
                              parameters_json_schema=t["parameters"])
    for t in TOOL_SPECS
]


def run(task: str) -> str:
    history = [types.Content(role="user", parts=[types.Part.from_text(text=task)])]
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        tools=[types.Tool(function_declarations=DECLARATIONS)],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    called = []

    for step in range(1, MAX_STEPS + 1):
        resp = client.models.generate_content(model=MODEL, contents=history, config=config)
        history.append(resp.candidates[0].content)

        if not resp.function_calls:
            print(f"[çağrılan araçlar: {', '.join(called) or 'hiçbiri'}]")
            return resp.text

        parts = []
        for call in resp.function_calls:
            print(f"[adım {step}] {call.name}({json.dumps(call.args, ensure_ascii=False)})")
            try:
                result = TOOLS[call.name](**call.args)
            except Exception as e:
                result = {"error": f"{type(e).__name__}: {e}"}
            print(f"          -> {json.dumps(result, ensure_ascii=False)[:200]}")
            called.append(call.name)
            parts.append(types.Part.from_function_response(name=call.name, response={"result": result}))
        history.append(types.Content(role="user", parts=parts))

    return "Adım sınırına ulaşıldı, rapor yazılamadı."


if __name__ == "__main__":
    task = " ".join(sys.argv[1:]) or "Kullanıcılar bugün sipariş verirken hata aldığını söylüyor. İncele."
    print(run(task))
