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

# 읍면동(lv=3): 시도 코드로 한 번에 오는지, 시군구 코드로 받아야 하는지
for tag, params in [("hh lv3 sido", dict(admmCd="4700000000")), ("hh lv3 sgg", dict(admmCd="4713000000"))]:
    for i in range(3):
        t, dt = call("hh", srchFrYm="202611", srchToYm="202611", lv="3", regSeCd="1", **params)
        print(f"\n===== {tag} {i+1} {dt:.1f}s"); print(t[:1500])
        if not t.startswith("ERR"): break
        time.sleep(8)
# 행정동 성·연령 API 승인 여부 다시 확인
for i in range(2):
    t, dt = call("age", srchFrYm="202611", srchToYm="202611", lv="3", regSeCd="1", admmCd="4713000000", numOfRows="2")
    print(f"\n===== admm age {i+1} {dt:.1f}s"); print(t[:1500])
    if not t.startswith("ERR"): break
    time.sleep(8)
