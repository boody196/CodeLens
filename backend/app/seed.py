"""Demo data so every page has something to show. Runs once, on an empty database."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .services.assessment import GradingPolicyManager, ReferenceManager
from .services.identity import hasher
from .services.queue import TicketManager

DEMO_PASSWORD = "CodeLens123"

SUM_REF = """n = int(input())
nums = list(map(int, input().split()))
total = 0
for x in nums:
    total += x
print(total)
"""

STUDENT_SUBS = {
    # email: [(assignment_index, code), ...]
    "sara.student@aiu.edu.eg": [
        (0, """n = int(input())
nums = list(map(int, input().split()))
s = 0
for i in range(1, n):
    s += nums[i]
print(s)
"""),
        (0, SUM_REF),
        (1, """#include <iostream>
using namespace std;
int main() {
    int n;
    cin >> n;
    int f = 1;
    for (int i = 2; i <= n; i++) f *= i;
    cout << f << endl;
}
"""),
    ],
    "omar.student@aiu.edu.eg": [
        (0, """n = input()
nums = input().split()
print(sum(nums))
"""),
        (0, """count = int(input())
values = list(map(int, input().split()))
result = 0
for v in values:
    result += v
print(result)
"""),
        (2, """def is_prime(k):
    if k < 2:
        return False
    for d in range(2, k):
        if k % d == 0:
            return False
    return True

n = int(input())
c = 0
for k in range(n):
    if is_prime(k):
        c += 1
print(c)
"""),
    ],
    "laila.student@aiu.edu.eg": [
        (0, """n = int(input())
a = list(map(int, input().split()))
print(sum(a[:n-1]))
"""),
        (2, """n = int(input())
count = 0
k = 2
while k <= n:
    p = True
    d = 2
    while d * d <= k:
        if k % d == 0:
            p = False
        d += 1
    if p:
        count += 1
print(count)
"""),
    ],
    "youssef.student@aiu.edu.eg": [
        (0, """n = int(input())
nums = list(map(int, input().split()))
print(totl)
"""),
        (1, """#include <iostream>
using namespace std;
int main() {
    long long n, f = 1;
    cin >> n;
    for (long long i = 2; i <= n; i++) f *= i;
    cout << f << endl;
    return 0;
}
"""),
        (2, """n=int(input())
cnt=0
num=2
while num<=n:
    prime=True
    div=2
    while div*div<=num:
        if num%div==0:
            prime=False
        div+=1
    if prime:
        cnt+=1
print(cnt)
"""),
    ],
    "mariam.student@aiu.edu.eg": [
        (0, """def main():
    n = int(input())
    nums = list(map(int, input().split()))
    print(sum(nums))

main()
"""),
        (1, """#include <iostream>
using namespace std;
int main() {
    int n
    cin >> n;
    cout << n << endl;
}
"""),
    ],
}


def seed(db: Session):
    if db.scalar(select(m.User).limit(1)):
        return False

    def user(email, name, role):
        u = m.User(email=email, name=name, role=role, password_hash=hasher.hash(DEMO_PASSWORD))
        db.add(u)
        return u

    user("admin@aiu.edu.eg", "Platform Admin", "admin")
    dr = user("dr.hassan@aiu.edu.eg", "Dr. Hassan Ali", "instructor")
    ta = user("ta.nour@aiu.edu.eg", "Nour (TA)", "instructor")
    students = [user(e, e.split(".")[0].title() + " " + n, "student") for e, n in [
        ("sara.student@aiu.edu.eg", "Adel"), ("omar.student@aiu.edu.eg", "Khaled"), ("laila.student@aiu.edu.eg", "Samir"),
        ("youssef.student@aiu.edu.eg", "Fathy"), ("mariam.student@aiu.edu.eg", "Hany")]]
    db.flush()

    course = m.Course(name="Programming 1", code="CSE111", semester="Fall 2026", join_code="CSE111", owner_id=dr.id)
    db.add(course)
    db.flush()
    db.add(m.Enrollment(course_id=course.id, user_id=ta.id, role="ta"))
    for s in students:
        db.add(m.Enrollment(course_id=course.id, user_id=s.id, role="student"))
    db.add(m.Announcement(course_id=course.id, author_id=dr.id, title="Welcome to CSE111",
                          body="Submit your solutions on CodeLens. After each submission you get an explanation of what went wrong, not only a verdict."))

    now = m.now()
    specs = [
        dict(title="Sum of a list", language="python", deadline=now + timedelta(days=7),
             statement="Read n, then n integers on one line. Print their sum.\n\nExample\nInput:\n3\n1 2 3\nOutput:\n6",
             tests=[("3\n1 2 3\n", False, 1), ("5\n10 20 30 40 50\n", False, 1), ("1\n-7\n", True, 2), ("4\n0 0 0 5\n", True, 2)],
             ref=SUM_REF),
        dict(title="Factorial", language="cpp", deadline=now + timedelta(days=10),
             statement="Read n (0 <= n <= 20) and print n!.\n\nExample\nInput:\n5\nOutput:\n120",
             tests=[("5\n", False, 1), ("0\n", False, 1), ("15\n", True, 2), ("20\n", True, 2)],
             expected=["120", "1", "1307674368000", "2432902008176640000"],
             ref="#include <iostream>\nint main(){long long n,f=1;std::cin>>n;for(long long i=2;i<=n;i++)f*=i;std::cout<<f<<std::endl;}\n"),
        dict(title="Count primes", language="python", deadline=now + timedelta(hours=20),
             statement="Read n and print how many prime numbers are <= n.\n\nExample\nInput:\n10\nOutput:\n4",
             tests=[("10\n", False, 1), ("2\n", False, 1), ("1\n", True, 1), ("100\n", True, 1), ("30000\n", True, 2)],
             ref="n=int(input())\nprint(sum(1 for k in range(2,n+1) if all(k%d for d in range(2,int(k**0.5)+1))))\n"),
    ]
    assignments = []
    for sp in specs:
        a = m.Assignment(course_id=course.id, title=sp["title"], statement=sp["statement"], language=sp["language"],
                         deadline=sp["deadline"], status="published", time_limit_ms=2000, memory_mb=256,
                         max_submissions=20, late_allowed=True)
        db.add(a)
        db.flush()
        GradingPolicyManager.get(db, a.id)
        known = sp.get("expected") or [""] * len(sp["tests"])
        for i, ((inp, hidden, w), exp) in enumerate(zip(sp["tests"], known)):
            db.add(m.TestCase(assignment_id=a.id, input=inp, expected_output=exp, hidden=hidden, weight=w, position=i))
        db.add(m.ReferenceSolution(assignment_id=a.id, code=sp["ref"]))
        assignments.append(a)
    db.add(m.Assignment(course_id=course.id, title="Reverse a string (draft)", statement="Read a line and print it reversed.",
                        language="python", deadline=now + timedelta(days=21), status="draft"))
    db.commit()
    for a in assignments:
        try:
            ReferenceManager.generate_expected(db, a)
        except Exception as exc:  # e.g. no C++ compiler on a serverless host: keep the known outputs
            db.rollback()
            print(f"seed: kept stored expected outputs for {a.title}: {getattr(exc, 'detail', exc)}")

    by_email = {s.email: s for s in students}
    for email, subs in STUDENT_SUBS.items():
        for idx, code in subs:
            a = assignments[idx]
            sub = m.Submission(assignment_id=a.id, student_id=by_email[email].id, code=code, language=a.language, status="queued")
            db.add(sub)
            db.flush()
            TicketManager.enqueue(db, sub)
    db.commit()
    return True
