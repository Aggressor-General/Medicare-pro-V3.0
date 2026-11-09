from app.ai import assess


def base(**overrides):
    data = {
        "age": 35,
        "temperature": 36.8,
        "pulse_rate": 72,
        "respiratory_rate": 16,
        "oxygen_saturation": 98,
        "blood_pressure": "120/80",
        "symptoms": "",
    }
    data.update(overrides)
    return data


def test_normal_vitals_are_routine():
    r = assess(base())
    assert r["risk_level"] == "routine"
    assert not r["risk_flags"]


def test_fever_is_review_not_autonomous_diagnosis():
    r = assess(base(temperature=39, symptoms="fever"))
    assert r["risk_level"] == "review"
    assert any("High temperature" in x for x in r["findings"])
    assert "No autonomous prescription" in r["medication_guidance"]


def test_tachycardia_is_detected():
    r = assess(base(pulse_rate=125))
    assert any("Pulse rate" in x for x in r["findings"])
    assert any("elevated pulse" in x.lower() for x in r["clinical_considerations"])


def test_low_pulse_is_detected():
    r = assess(base(pulse_rate=45))
    assert any("Pulse rate" in x for x in r["findings"])


def test_fast_breathing_is_detected():
    r = assess(base(respiratory_rate=30))
    assert any("Respiratory rate" in x for x in r["findings"])


def test_low_oxygen_is_urgent():
    r = assess(base(oxygen_saturation=88))
    assert r["risk_level"] == "urgent"
    assert any("Oxygen saturation" in x for x in r["risk_flags"])


def test_borderline_low_oxygen_is_review():
    r = assess(base(oxygen_saturation=92))
    assert r["risk_level"] == "urgent" or r["risk_level"] == "review"
    assert any("below 94%" in x for x in r["risk_flags"])


def test_severe_bp_is_urgent():
    r = assess(base(blood_pressure="185/125"))
    assert r["risk_level"] == "urgent"
    assert any("blood pressure" in x.lower() for x in r["risk_flags"])


def test_elevated_bp_is_review():
    r = assess(base(blood_pressure="145/92"))
    assert r["risk_level"] == "review"
    assert any("Blood pressure" in x for x in r["findings"])


def test_low_bp_is_detected():
    r = assess(base(blood_pressure="85/55"))
    assert any("Blood pressure is low" in x for x in r["findings"])


def test_urgent_symptom_is_flagged():
    r = assess(base(symptoms="difficulty breathing and chest pain"))
    assert r["risk_level"] == "urgent"
    assert r["risk_flags"]


def test_impossible_vitals_are_data_quality_errors():
    r = assess(base(temperature=70, oxygen_saturation=150, pulse_rate=-1))
    assert r["risk_level"] == "review"
    assert any("DATA QUALITY" in x for x in r["findings"])


def test_invalid_blood_pressure_format_is_rejected_for_interpretation():
    r = assess(base(blood_pressure="120"))
    assert r["risk_level"] == "review"
    assert any("Blood pressure must be entered" in x for x in r["findings"])


def test_invalid_blood_pressure_order_is_rejected():
    r = assess(base(blood_pressure="60/100"))
    assert r["risk_level"] == "review"
    assert any("Systolic blood pressure" in x for x in r["findings"])


def test_child_case_warns_about_adult_thresholds():
    r = assess(base(age=10, pulse_rate=110))
    assert any("below 18" in x for x in r["clinical_considerations"])


def test_multiple_serious_findings_are_not_hidden():
    r = assess(base(temperature=39.5, pulse_rate=125, respiratory_rate=30, oxygen_saturation=88, blood_pressure="185/125", symptoms="difficulty breathing"))
    assert r["risk_level"] == "urgent"
    assert any("Oxygen saturation" in x for x in r["risk_flags"])
    assert any("blood pressure" in x.lower() for x in r["risk_flags"])
    assert any("Pulse rate" in x for x in r["findings"])
    assert any("Respiratory rate" in x for x in r["findings"])
