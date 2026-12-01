from datetime import datetime, timezone
from app.logic import parse_timestamp, tariff_name, shift_name, interval_slices

def test_timestamp_z_and_offset_are_same_instant():
    a=parse_timestamp("2026-11-10T08:25:00Z")
    b=parse_timestamp("2026-11-10T13:55:00+05:30")
    assert a==b

def test_tariffs():
    from app.logic import IST
    z=IST
    assert tariff_name(datetime(2026,11,10,19,tzinfo=z))=="peak"
    assert tariff_name(datetime(2026,11,10,23,tzinfo=z))=="off_peak"
    assert tariff_name(datetime(2026,11,10,10,tzinfo=z))=="normal"

def test_shift_c_belongs_to_start_day():
    from app.logic import IST
    z=IST
    assert shift_name(datetime(2026,11,11,2,tzinfo=z))==("C","2026-11-10")

def test_boundary_split():
    a=parse_timestamp("2026-11-10T17:55:00+05:30")
    b=parse_timestamp("2026-11-10T18:05:00+05:30")
    parts=interval_slices(a,b,1.0)
    assert len(parts)==2
    assert {p["tariff"] for p in parts}=={"normal","peak"}
