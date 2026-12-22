import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest

class MockClient:
    """Returns scripted JSON; a list means one response per call (cycled)."""
    def __init__(self, responses):
        self.responses = responses if isinstance(responses, list) else [responses]
        self.i = 0
    def complete(self, system, user, temperature=0.0):
        r = self.responses[self.i % len(self.responses)]; self.i += 1
        return json.dumps({"fields": r}) if isinstance(r, dict) else r

def F(value, evidence=None, conf=0.9):
    return {"value": value, "evidence": evidence, "confidence": conf}

DOC1 = Path(__file__).resolve().parents[1] / "samples_demo" / "co_demo_01.txt"

@pytest.fixture
def doc1():
    return DOC1.read_text()

def good_fields():
    return {
        "project_name": F("Harborview Medical Center - Phase 2", "Project: Harborview Medical Center - Phase 2"),
        "contract_number": F("HMC-2024-117", "Contract No: HMC-2024-117"),
        "change_order_number": F("007", "CHANGE ORDER No. 007"),
        "date": F("March 14, 2025", "Date: March 14, 2025"),
        "requested_by": F("Maria Okafor, Project Manager, Delta Mechanical", "Requested by: Maria Okafor, Project Manager, Delta Mechanical"),
        "description": F("Furnish and install two additional fire dampers at the Level 3 east corridor", "Furnish and install two additional fire dampers at the Level 3 east corridor"),
        "amount": F(18450, "Change Order Amount: $18,450.00"),
        "schedule_impact_days": F(6, "Time Extension: 6 calendar days"),
        "approval_status": F("Approved", "Status: Approved"),
    }
