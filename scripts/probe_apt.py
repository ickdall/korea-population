"""공동주택 단지 API 확인용 (키 값은 출력하지 않음)"""
import os, urllib.parse, urllib.request, re
KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
def get(base, **p):
    url = base + "?" + urllib.parse.urlencode({"serviceKey": KEY, "_type": "json", **p})
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            t, st = r.read().decode("utf-8", "replace"), r.status
    except urllib.error.HTTPError as e:
        t, st = e.read().decode("utf-8", "replace"), e.code
    except Exception as e:
        t, st = str(e), "ERR"
    print(">>", base.split("1613000/")[-1], p, "|", st, "|", " ".join(t.replace(KEY, "***").split())[:1500])
    return t
B = "https://apis.data.go.kr/1613000/"
t = get(B + "AptListService4/getSigunguAptList4", sigunguCode="47130", pageNo=1, numOfRows=3)
m = re.search(r'"kaptCode"\s*:\s*"([A-Z0-9]+)"', t) or re.search(r"<kaptCode>([A-Z0-9]+)<", t)
get(B + "AptListService4/getSigunguAptList4", sigunguCode="48121", pageNo=1, numOfRows=1)
get(B + "AptBasisInfoServiceV5/getAphusBassInfoV5", kaptCode=m.group(1) if m else "A10027875")
