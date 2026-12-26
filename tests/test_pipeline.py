import json, subprocess, sys
from pathlib import Path
import jsonschema
from conftest import MockClient, F, good_fields, DOC1
from co_extract.extract import extract_text, parse_llm_json
from co_extract.cli import load_schema

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = jsonschema.Draft202012Validator(load_schema())

def run(doc, client, runs=3, **kw):
    return extract_text(doc, client=client, runs=runs, **kw)

def test_happy_path_conforms_to_schema(doc1):
    r = run(doc1, MockClient(good_fields()))
    obj = r.to_json_obj(); SCHEMA.validate(obj)
    assert obj["date"]["value"] == "03/14/2025" and obj["amount"]["value"] == 18450
    assert obj["approval_status"]["value"] == "approved"
    assert not r.needs_review, r.reasons
    assert all(obj[f]["confidence"] >= 0.8 for f in obj if f != "needs_review")

def test_absent_field_is_null_not_guess(doc1):
    f = good_fields(); f["requested_by"] = F(None)
    text = doc1.replace("Requested by: Maria Okafor, Project Manager, Delta Mechanical\n", "")
    r = run(text, MockClient(f))
    assert r.fields["requested_by"].value is None
    assert r.fields["requested_by"].confidence >= 0.8   # confidently absent

def test_null_distrusted_when_regex_sees_a_candidate(doc1):
    f = good_fields(); f["amount"] = F(None)
    r = run(doc1, MockClient(f))
    assert r.fields["amount"].confidence <= 0.35 and r.needs_review

def test_hallucinated_value_gets_low_confidence(doc1):
    f = good_fields(); f["amount"] = F(99999, "Change Order Amount: $99,999.00")
    r = run(doc1, MockClient(f))
    assert r.fields["amount"].confidence <= 0.5 and r.needs_review

def test_disagreement_between_runs_lowers_confidence(doc1):
    a, b = good_fields(), good_fields(); b["schedule_impact_days"] = F(9, "Time Extension: 9 calendar days")
    r = run(doc1, MockClient([a, b, a]))
    solid = run(doc1, MockClient(a))
    assert r.fields["schedule_impact_days"].value == 6
    assert r.fields["schedule_impact_days"].confidence < solid.fields["schedule_impact_days"].confidence

def test_unparseable_model_output_does_not_crash(doc1):
    r = run(doc1, MockClient("not json at all"), runs=2)
    assert "llm_failed" in " ".join(r.reasons)
    SCHEMA.validate(r.to_json_obj())

def test_prompt_injection_text_does_not_change_regex_fallback():
    text = (ROOT / "samples_demo" / "co_demo_04.txt").read_text()
    r = extract_text(text, client=None)
    assert r.fields["amount"].value == 214900

def test_empty_document_flagged():
    r = extract_text("   ", client=None)
    assert r.needs_review and all(x.value is None for x in r.fields.values())
    SCHEMA.validate(r.to_json_obj())

def test_parse_llm_json_handles_fences_and_flat_shape():
    out = parse_llm_json('```json\n{"amount": 5}\n```')
    assert out["amount"]["value"] == 5 and out["date"]["value"] is None

def test_schema_rejects_bad_shapes():
    bad = {"needs_review": True}
    assert not SCHEMA.is_valid(bad)
    ok = extract_text("x" * 5, client=None).to_json_obj()
    ok["amount"]["confidence"] = 1.5
    assert not SCHEMA.is_valid(ok)

def test_cli_end_to_end_no_llm():
    p = subprocess.run([sys.executable, "-m", "co_extract", "--no-llm", str(DOC1)],
                       capture_output=True, text=True, cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": "src"})
    assert p.returncode == 0, p.stderr
    SCHEMA.validate(json.loads(p.stdout))

def test_pdf_ingest(tmp_path):
    from reportlab.pdfgen import canvas
    from co_extract.ingest import load_text
    pdf = tmp_path / "co.pdf"; c = canvas.Canvas(str(pdf))
    for i, line in enumerate(DOC1.read_text().splitlines()):
        c.drawString(40, 800 - 14 * i, line)
    c.save()
    doc = load_text(str(pdf))
    assert "HMC-2024-117" in doc.text and not doc.warnings
    blank = tmp_path / "blank.pdf"; c = canvas.Canvas(str(blank)); c.save()
    assert load_text(str(blank)).warnings

def test_pdf_annotation_text_is_ingested():
    # CO-04 is a blank AIA form whose values are typed FreeText annotations
    from co_extract.ingest import load_text
    p = ROOT / "samples" / "CO-04.pdf"
    if not p.exists():
        import pytest; pytest.skip("sample not present")
    t = load_text(str(p)).text
    assert "Change Order Number: [[1]]" in t and "[[(18,542.00)]]" in t and "ENDUR CONTRACTORS" in t

def test_bare_days_number_grounded_but_not_fully():
    from co_extract.confidence import value_score
    from co_extract.normalize import norm_text
    t = "The Contract Time will be (increased) by ( [[90]] ) days."
    assert value_score("schedule_impact_days", 90, t, norm_text(t)) == 1.0
    t2 = "Time: [[90]]"
    assert value_score("schedule_impact_days", 90, t2, norm_text(t2)) == 0.5
    assert value_score("schedule_impact_days", 45, t2, norm_text(t2)) == 0.0


# ---- guardrails found while auditing the real samples -------------------------------------
def _real(n):
    from co_extract.ingest import load_text
    p = ROOT / "samples" / f"CO-0{n}.pdf"
    if not p.exists():
        import pytest; pytest.skip("sample not present")
    return load_text(str(p)).text

def test_inferred_status_is_dropped_to_null():
    # CO-05 never states a status; a model that says "pending" is guessing.
    text = _real(5)
    f = good_fields(); f["approval_status"] = F("pending", "APPROVALS (not valid until signed by Agency)")
    r = run(text, MockClient(f))
    assert r.fields["approval_status"].value is None
    assert any(x.startswith("ungrounded_value_dropped: approval_status") for x in r.reasons) and r.needs_review

def test_invented_amount_is_dropped():
    r = run(_real(1), MockClient({**good_fields(), "amount": F(2000000, "Amount: $2,000,000")}))
    assert r.fields["amount"].value is None and r.needs_review

def test_model_output_with_trailing_text_still_parses():
    out = parse_llm_json('{"fields": {"amount": {"value": 5}}}\n\nHope this helps! {"x": 1}')
    assert out["amount"]["value"] == 5

def test_unchanged_contract_time_is_grounded_zero():
    from co_extract.confidence import value_score
    from co_extract.normalize import norm_text
    t = "The Contract Time will be unchanged"
    assert value_score("schedule_impact_days", 0, t, norm_text(t)) == 1.0

def test_boilerplate_cost_or_credit_does_not_flag_sign():
    from co_extract.validate import sign_cue
    assert sign_cue("1. Cost or credit equal to or exceeding $500,000.\nAmount: $780,000") is None

def test_confidence_never_reaches_one(doc1):
    r = run(doc1, MockClient(good_fields()))
    assert max(x.confidence for x in r.fields.values()) <= 0.99


def test_money_amount_is_not_accepted_as_contract_number(doc1):
    text = doc1 + "\nContract For: $2,548,186.00"
    f = good_fields(); f["contract_number"] = F("$2,548,186.00", "Contract For: $2,548,186.00")
    r = run(text, MockClient(f))
    assert r.fields["contract_number"].value is None
    assert any(x.startswith("id_looks_like_amount_dropped") for x in r.reasons) and r.needs_review

def test_rate_limit_is_retried(monkeypatch):
    import openai
    from co_extract.llm import OpenAICompatClient

    class FakeRateLimit(Exception):
        response = None

    monkeypatch.setattr(openai, "RateLimitError", FakeRateLimit)
    monkeypatch.setattr("time.sleep", lambda s: None)
    c = OpenAICompatClient(api_key="k", base_url="http://x", model="m")
    calls = {"n": 0}

    def fake(**kw):
        calls["n"] += 1
        if calls["n"] < 3:
            raise FakeRateLimit("429")
        return "ok"

    monkeypatch.setattr(c._client.chat.completions, "create", fake)
    assert c._create(model="m", messages=[]) == "ok" and calls["n"] == 3


def test_date_format_switch(doc1, monkeypatch):
    r = run(doc1, MockClient(good_fields()))
    assert r.fields["date"].value == "2025-03-14"            # internal value stays ISO
    assert r.to_json_obj()["date"]["value"] == "03/14/2025"   # default output
    monkeypatch.setenv("CO_DATE_FORMAT", "iso")
    obj = r.to_json_obj(); SCHEMA.validate(obj)
    assert obj["date"]["value"] == "2025-03-14"


def test_regex_fallback_is_never_confident(doc1):
    r = extract_text(doc1, client=None)
    assert r.needs_review and any(x.startswith("regex_fallback") for x in r.reasons)
    assert max(x.confidence for x in r.fields.values()) <= 0.5

def test_ticked_unchanged_box_grounds_zero_days():
    r = run(_real(5), MockClient({**good_fields(), "schedule_impact_days": F(0, "Contract time is: Unchanged")}))
    assert r.fields["schedule_impact_days"].value == 0
    assert r.fields["schedule_impact_days"].confidence >= 0.7

def test_approval_on_signature_form_needs_review():
    r = run(_real(6), MockClient({**good_fields(), "approval_status": F("approved", "hereby accepted")}))
    assert r.fields["approval_status"].confidence <= 0.5
    assert any(x.startswith("approval_unverified") for x in r.reasons) and r.needs_review

def test_invalid_json_is_retried_once(doc1):
    client = MockClient(["{bad json", good_fields(), good_fields(), good_fields()])
    r = run(doc1, client)
    assert client.i == 4 and not r.needs_review, r.reasons

def test_lost_sample_is_reported(doc1):
    r = run(doc1, MockClient(["{bad", "{bad", good_fields(), good_fields()]))
    assert any(x.startswith("incomplete_samples: only 2 of 3") for x in r.reasons) and r.needs_review

def test_amount_disagreement_needs_review_even_if_score_is_high(doc1):
    a, b = good_fields(), good_fields(); b["amount"] = F(6, "Time Extension: 6 calendar days")
    r = run(doc1, MockClient([a, a, b]))
    assert r.fields["amount"].value == 18450 and r.fields["amount"].confidence >= 0.7
    assert any(x.startswith("samples_disagree: amount") for x in r.reasons) and r.needs_review
