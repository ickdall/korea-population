"""공동주택 단지 API 확인용 (키 값은 출력하지 않음)"""
import os, urllib.parse, urllib.request, json, re
KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
print("key length", len(KEY))
def get(base, **p):
    url = base + "?" + urllib.parse.urlencode({"serviceKey": KEY, "_type": "json", "type": "json", **p})
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            t = r.read().decode("utf-8", "replace")
            st = r.status
    except urllib.error.HTTPError as e:
        t, st = e.read().decode("utf-8", "replace"), e.code
    except Exception as e:
        t, st = str(e), "ERR"
    print(">>", base.split("1613000/")[-1], p, "|", st, "|", " ".join(t.replace(KEY, "***").split())[:900])
    return t
B = "https://apis.data.go.kr/1613000/"
code = None
for svc, op in [("AptListService3", "getSigunguAptList3"), ("AptListService4", "getSigunguAptList4"), ("AptListService2", "getSigunguAptList"),
                ("AptListService3", "getLegaldongAptList3"), ("AptListService4", "getTotalAptList4"), ("AptListService3", "getTotalAptList3")]:
    p = {"sigunguCode": "47130", "pageNo": 1, "numOfRows": 3} if "Sigungu" in op else {"bjdCode": "4713011000", "pageNo": 1, "numOfRows": 3} if "Legal" in op else {"pageNo": 1, "numOfRows": 3}
    t = get(B + svc + "/" + op, **p)
    m = re.search(r'"kaptCode"\s*:\s*"([A-Z0-9]+)"', t) or re.search(r"<kaptCode>([A-Z0-9]+)<", t)
    if m and not code:
        code = m.group(1)
print("kaptCode", code)
for svc, op in [("AptBasisInfoServiceV4", "getAphusBassInfoV4"), ("AptBasisInfoServiceV3", "getAphusBassInfoV3"), ("AptBasisInfoServiceV5", "getAphusBassInfoV5"),
                ("AptBasisInfoServiceV4", "getAphusDtlInfoV4"), ("AptBasisInfoServiceV3", "getAphusDtlInfoV3")]:
    get(B + svc + "/" + op, kaptCode=code or "A10027875")
