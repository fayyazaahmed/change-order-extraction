from datetime import date
from co_extract.validate import validate

T = date(2026, 1, 1)
BASE = dict(change_order_number="1", contract_number="C-1", amount=100, date="2025-01-01",
            schedule_impact_days=0, approval_status="pending", description="long enough text here")

def codes(**kw):
    return [i.split(":")[0] for i in validate({**BASE, **kw}, kw.pop("text", "") if False else "", T)]

def test_clean():
    assert validate(BASE, "Amount: $100", T) == []

def test_ranges():
    assert "date_out_of_range" in codes(date="1950-01-01")
    assert "date_out_of_range" in codes(date="2030-01-01")
    assert "days_out_of_range" in codes(schedule_impact_days=5000)
    assert "amount_out_of_range" in codes(amount=5e9)

def test_sign_mismatch():
    txt = "Deductive change order. Credit to owner. Amount: $500"
    assert any(i.startswith("amount_sign_mismatch") for i in validate({**BASE, "amount": 500}, txt, T))
    assert not any(i.startswith("amount_sign_mismatch") for i in validate({**BASE, "amount": -500}, txt, T))

def test_cross_field():
    assert "no_op_change_order" in codes(amount=0)
    assert any(i.startswith("days_conflict") for i in validate({**BASE, "schedule_impact_days": 5}, "No change in contract time", T))
    assert "approved_without_date" in codes(approval_status="approved", date=None)
    assert "co_number_equals_contract_number" in codes(change_order_number="C-1")
    assert "missing_key_field" in codes(amount=None)

def test_contract_sum_arithmetic():
    txt = "Contract Sum prior to this Change Order $676,835.23\nNew Contract Sum including this Change Order $643,655.00"
    bad = validate({**BASE, "amount": -17180.23}, txt, T)
    assert any(i.startswith("arithmetic_mismatch") for i in bad)
    ok = validate({**BASE, "amount": -33180.23}, txt, T)
    assert not any(i.startswith("arithmetic_mismatch") for i in ok)

def test_missing_contract_number_alone_does_not_flag():
    assert validate({**BASE, "contract_number": None}, "Amount: $100", T) == []
