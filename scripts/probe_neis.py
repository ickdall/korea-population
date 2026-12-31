"""나이스 교육정보 API 구조 확인용 (키 값은 출력하지 않음)."""
import json, os, time, urllib.parse, urllib.request
from collections import Counter

KEY = os.environ.get("NEIS_KEY", "").strip()
BASE = "https://open.neis.go.kr/hub/"


def call(svc, **p):
    q = {"KEY": KEY, "Type": "json", "pIndex": "1", "pSize": "1000", **p}
    t0 = time.time()
    try:
        with urllib.request.urlopen(BASE + svc + "?" + urllib.parse.urlencode(q), timeout=60) as r:
            t = r.read().decode("utf-8", "replace")
    except Exception as e:
        t = f"ERR {e}"
    dt = time.time() - t0
    try:
        d = json.loads(t)
    except Exception:
        print(f"[{svc}] {dt:.1f}s 응답:", t[:300]); return 0, []
    if svc not in d:
        print(f"[{svc}] {dt:.1f}s", json.dumps(d, ensure_ascii=False)[:300]); return 0, []
    head = d[svc][0]["head"]
    total = head[0]["list_total_count"]
    print(f"[{svc}] {dt:.1f}s 전체 {total}건", head[1]["RESULT"])
    return total, d[svc][1]["row"]


print("키 길이:", len(KEY))
# 1) 학교 목록: 경북 초등학교
total, sch = call("schoolInfo", ATPT_OFCDC_SC_CODE="R10", SCHUL_KND_SC_NM="초등학교")
if sch:
    print("열:", list(sch[0].keys()))
    print("예:", {k: sch[0][k] for k in ("SD_SCHUL_CODE", "SCHUL_NM", "ORG_RDNMA", "ORG_RDNZC", "LCTN_SC_NM", "JU_ORG_NM") if k in sch[0]})
    gj = [s for s in sch if "경주" in (s.get("ORG_RDNMA") or "")]
    print("경주 초등학교:", len(gj), [s["SCHUL_NM"] for s in gj[:5]])
for kind in ("초등학교", "중학교"):
    n = 0
    for of in ("B10","C10","D10","E10","F10","G10","H10","I10","J10","K10","M10","N10","P10","Q10","R10","S10","T10"):
        t, _ = call("schoolInfo", ATPT_OFCDC_SC_CODE=of, SCHUL_KND_SC_NM=kind, pSize="1")
        n += t
    print(kind, "전국", n)

# 2) 한 학교 학사일정 (1년)
if sch:
    s = gj[0] if gj else sch[0]
    t, ev = call("SchoolSchedule", ATPT_OFCDC_SC_CODE="R10", SD_SCHUL_CODE=s["SD_SCHUL_CODE"],
                 AA_FROM_YMD="20260101", AA_TO_YMD="20271231")
    print(s["SCHUL_NM"], "일정 열:", list(ev[0].keys()) if ev else None)
    for e in ev:
        if "방학" in e.get("EVENT_NM", "") or "개학" in e.get("EVENT_NM", "") or "휴업" in e.get("EVENT_NM", ""):
            print("  ", e.get("AA_YMD"), e.get("EVENT_NM"), e.get("SBTR_DD_SC_NM"))

# 3) 교육청 전체 학사일정을 한 번에 (학교 코드 없이) 받을 수 있는지
for fr, to in (("20260720", "20260720"), ("20260701", "20260831"), ("20261201", "20270310")):
    t, ev = call("SchoolSchedule", ATPT_OFCDC_SC_CODE="R10", AA_FROM_YMD=fr, AA_TO_YMD=to)
    c = Counter(e.get("EVENT_NM") for e in ev)
    print(f"  {fr}~{to}: 첫 쪽 {len(ev)}행, 행사 이름 상위", c.most_common(12))
    print("   학교 종류", Counter(e.get("SCHUL_KND_SC_NM") for e in ev).most_common())
