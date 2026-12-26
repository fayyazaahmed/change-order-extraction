from co_extract.normalize import normalize_field as nf, parse_date, parse_money, parse_days

def test_money_variants():
    assert parse_money("($12,500.00)") == -12500
    assert parse_money("-$500") == -500
    assert parse_money("$1,234.50") == 1234.5
    assert parse_money("1.234,56") == 1234.56
    assert parse_money("decrease of $5,000") == -5000
    assert parse_money("abc") is None
    assert nf("amount", 18450.0).value == 18450

def test_dates():
    assert parse_date("March 14, 2025").isoformat() == "2025-03-14"
    assert parse_date("14/03/2025").isoformat() == "2025-03-14"   # month 14 is impossible
    assert parse_date("11/05/2025").isoformat() == "2025-11-05"   # US month-first
    assert nf("date", "11/05/2025").notes == []
    assert parse_date("March 5") is None             # no year -> no guess
    assert nf("date", "not a date").ok is False

def test_days():
    assert parse_days("6 calendar days") == 6
    assert parse_days("no change") == 0
    assert parse_days("(5) days") == -5
    assert parse_days("2 weeks") == 14
    assert parse_days(2.5) is None

def test_status_and_nulls():
    assert nf("approval_status", "Fully Executed").value == "approved"
    assert nf("approval_status", "Not approved").value == "rejected"
    assert nf("approval_status", "maybe later").ok is False
    assert nf("project_name", "N/A").value is None
    assert nf("contract_number", "No. HMC-1").value == "HMC-1"
