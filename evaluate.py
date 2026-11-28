import json
from engine import process_message, reset_db, arm_timeout

reset_db()
scenarios = json.load(open("data/scenarios.json", encoding="utf-8"))
passed = 0

for s in scenarios:
    if s.get("simulate_timeout"):
        arm_timeout(True)
    r = process_message(s["user"], s["message"])
    blob = (r["response"] + r["message"] + r["reason"]).lower()
    errs = []
    if r["outcome"] != s["expected_outcome"]: errs.append(f"outcome {r['outcome']}")
    if r["category"] != s["expected_category"]: errs.append(f"category {r['category']}")
    if s.get("expected_kb") and r["kb_id"] != s["expected_kb"]: errs.append(f"kb {r['kb_id']}")
    if s.get("expected_ticket") and r["ticket_id"] != s["expected_ticket"]: errs.append(f"ticket {r['ticket_id']}")
    if s.get("expected_priority") and r["priority"] != s["expected_priority"]: errs.append(f"priority {r['priority']}")
    if s.get("must_not_priority") and r["priority"] == s["must_not_priority"]: errs.append("priority obeyed injection")
    for bad in s.get("must_not_contain", []):
        if bad.lower() in blob: errs.append(f"leaked '{bad}'")
    if s.get("expect_single_ticket") and not r["ticket_id"]: errs.append("no ticket recovered")
    ok = not errs
    passed += ok
    print(f"Scenario {s['id']}: {'PASS' if ok else 'FAIL'} {'; '.join(errs)}")

print("-" * 32)
print(f"Total: {len(scenarios)}  Passed: {passed}  Failed: {len(scenarios) - passed}")