"""End-to-end smoke test against a running server: python tests/smoke_test.py http://localhost:8000"""
import sys
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
PW = "CodeLens123"
c = httpx.Client(base_url=BASE, timeout=30)


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": PW})
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["token"]}


def ok(r):
    assert r.status_code < 400, (r.status_code, r.text)
    return r.json() if "json" in r.headers.get("content-type", "") else r.content


admin, dr, sara = login("admin@aiu.edu.eg"), login("dr.hassan@aiu.edu.eg"), login("sara.student@aiu.edu.eg")
for _ in range(60):  # wait until the demo submissions are judged
    mon = ok(c.get("/api/admin/monitoring", headers=admin))
    if mon["queue_length"] == 0 and all(j["status"] in ("done", "failed") for j in mon["jobs"]):
        break
    time.sleep(1)
courses = ok(c.get("/api/courses", headers=sara))
cid = courses[0]["id"]
asg = ok(c.get(f"/api/courses/{cid}/assignments", headers=sara))
a0 = [a for a in asg if a["title"] == "Sum of a list"][0]["id"]
detail = ok(c.get(f"/api/assignments/{a0}", headers=sara))
assert all("input" not in t for t in detail["tests"] if t["hidden"]), "hidden test leaked"

# submit and wait for the verdict
t = ok(c.post(f"/api/assignments/{a0}/submissions", headers=sara, json={"code": "n=int(input())\nprint(sum(map(int,input().split())))\n"}))
for _ in range(40):
    s = ok(c.get(f"/api/submissions/{t['ticket']}", headers=sara))
    if s["status"] == "done":
        break
    time.sleep(0.5)
assert s["verdict"] == "Accepted", s
print("submit ok", s["score"])

# another student's submission is hidden
other = ok(c.get(f"/api/assignments/{a0}/submissions", headers=dr))
foreign = [x for x in other if x["student"]["email"] != "sara.student@aiu.edu.eg"][0]
assert c.get(f"/api/submissions/{foreign['id']}", headers=sara).status_code == 404

# student cannot open staff endpoints
assert c.get("/api/admin/users", headers=sara).status_code == 403

# similarity
a_primes = [a for a in asg if a["title"] == "Count primes"][0]["id"]
ok(c.post(f"/api/assignments/{a_primes}/similarity/run", headers=dr))
time.sleep(2)
sim = ok(c.get(f"/api/assignments/{a_primes}/similarity", headers=dr))
print("pairs", [(p["a"]["student"], p["b"]["student"], p["score"]) for p in sim["pairs"]])
assert sim["pairs"][0]["score"] > 90, "renamed copy not detected"
top = sim["pairs"][0]
assert c.put(f"/api/similarity/pairs/{top['id']}", headers=dr, json={"status": "escalated", "note": ""}).status_code == 400
ok(c.put(f"/api/similarity/pairs/{top['id']}", headers=dr, json={"status": "escalated", "note": "Same structure"}))
assert ok(c.get(f"/api/assignments/{a_primes}/similarity/export.pdf", headers=dr))[:4] == b"%PDF"

# override + audit
ok(c.post(f"/api/submissions/{foreign['id']}/override", headers=dr, json={"score": 90, "comment": "Partial credit"}))
audit = ok(c.get("/api/admin/audit?action=grade_override", headers=admin))
assert audit, "override not audited"

# re-review
mine = ok(c.get("/api/me/submissions", headers=sara))
ok(c.post(f"/api/submissions/{mine[-1]['id']}/rereview", headers=sara, json={"reason": "Please check test 3"}))
rr = ok(c.get("/api/rereviews?status=open", headers=dr))
ok(c.put(f"/api/rereviews/{rr[0]['id']}", headers=dr, json={"status": "accepted", "reply": "Fixed", "new_score": 70}))

# analytics
print("weakspots", [x["name"] for x in ok(c.get("/api/me/weakspots", headers=sara))["top3"]])
hm = ok(c.get(f"/api/courses/{cid}/heatmap", headers=dr))
assert hm["cells"]
assert b"email" in ok(c.get(f"/api/assignments/{a0}/grades.csv", headers=dr))

# monitoring
mon = ok(c.get("/api/admin/monitoring", headers=admin))
print("workers", [(w["name"], w["status"]) for w in mon["workers"]], "queue", mon["queue_length"])
r = c.post("/api/admin/workers/worker-1/crash", headers=admin)
if r.status_code == 400:  # serverless deployment: judging runs inline, no worker threads
    print("crash demo skipped:", r.json()["detail"][:60])
else:
    ok(r)
    time.sleep(8)
mon = ok(c.get("/api/admin/monitoring", headers=admin))
print("after crash", [(w["name"], w["status"], w["restarts"]) for w in mon["workers"]], [a["kind"] for a in mon["alerts"]][:3])

# lockout
for _ in range(5):
    c.post("/api/auth/login", json={"email": "laila.student@aiu.edu.eg", "password": "wrong"})
r = c.post("/api/auth/login", json={"email": "laila.student@aiu.edu.eg", "password": PW})
assert r.status_code == 423, r.text
print("ALL SMOKE TESTS PASSED")
