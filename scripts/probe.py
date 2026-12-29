"""API 응답 구조 확인용 (키 값은 출력하지 않음)."""
import json, os, time, urllib.parse, urllib.request

KEY = urllib.parse.unquote(os.environ.get("DATA_GO_KR_KEY", "").strip())
APIS = {
    "age": "https://apis.data.go.kr/1741000/admmSexdAgePpltn/selectAdmmSexdAgePpltn",
    "hh": "https://apis.data.go.kr/1741000/admmPpltnHhStus/selectAdmmPpltnHhStus",
}

def call(api, **p):
    q = {"serviceKey": KEY, "type": "JSON", "numOfRows": "100", "pageNo": "1", **p}
    url = APIS[api] + "?" + urllib.parse.urlencode(q)
    t0 = time.time()
    try:
        with urllib.request.urlopen(url, timeout=90) as r:
            t = r.read().decode("utf-8", "replace")
    except Exception as e:
        t = f"ERR {e}"
    return t, time.time() - t0

def rows(tag, api, **p):
    t, dt = call(api, **p)
    print(f"\n===== {tag} {dt:.1f}s")
    try:
        d = json.loads(t)["Response"]
    except Exception:
        print(t[:300]); return []
    print("head", d.get("head"))
    it = (d.get("items") or {}).get("item") or []
    if isinstance(it, dict): it = [it]
    for x in it[:60]:
        print(" ", x.get("statsYm"), x.get("admmCd"), x.get("ctpvNm"), x.get("sggNm"), x.get("dongNm"), x.get("totNmprCnt"), x.get("hhCnt"))
    return it

APIS["stdg"] = "https://apis.data.go.kr/1741000/stdgSexdAgePpltn/selectStdgSexdAgePpltn"
for tag, params in [("stdg admmCd", dict(admmCd="4700000000")), ("stdg stdgCd", dict(stdgCd="4700000000"))]:
    for i in range(3):
        t, dt = call("stdg", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1", numOfRows="2", **params)
        print(f"\n===== {tag} {i+1} {dt:.1f}s")
        print(t[:3000])
        if not t.startswith("ERR"): break
        time.sleep(8)
