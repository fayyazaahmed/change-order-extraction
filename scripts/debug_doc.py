import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dotenv import load_dotenv

load_dotenv()
from co_extract.extract import SYSTEM_PROMPT, build_user_prompt, parse_llm_json
from co_extract.ingest import load_text
from co_extract.llm import OpenAICompatClient

doc = load_text(sys.argv[1])
t = doc.text
print("chars:", len(t))
for needle in sys.argv[2:]:
    print(f"{needle!r} in text:", needle in t)

client = OpenAICompatClient()
for temp in (0.0, 0.4, 0.4):
    raw = client.complete(SYSTEM_PROMPT, build_user_prompt(t), temp)
    print(f"\n--- temperature {temp}, raw length {len(raw)}")
    try:
        f = parse_llm_json(raw)
        for k in ("amount", "schedule_impact_days", "approval_status", "requested_by"):
            print(k, "=>", f[k])
    except Exception as e:  # noqa: BLE001
        print("PARSE ERROR:", e, raw[:300])