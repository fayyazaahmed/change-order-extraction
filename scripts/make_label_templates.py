"""Create empty labels/CO-0X.json templates (all null) to fill in by hand from the PDFs."""
import json
from pathlib import Path

KEYS = ["project_name", "contract_number", "change_order_number", "date", "requested_by",
        "description", "amount", "schedule_impact_days", "approval_status"]
Path("labels").mkdir(exist_ok=True)
for i in range(1, 7):
    p = Path(f"labels/CO-0{i}.json")
    if not p.exists():
        p.write_text(json.dumps({k: None for k in KEYS}, indent=2), encoding="utf-8")
        print("created", p)
