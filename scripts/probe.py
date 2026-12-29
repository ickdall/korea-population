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

rows("hh lv2 경북 202610", "hh", admmCd="4700000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1")
rows("hh lv2 경기 202610", "hh", admmCd="4100000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1")
rows("hh lv2 전국 202610", "hh", admmCd="1000000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1")
rows("hh lv2 경북 202601-202603", "hh", admmCd="4700000000", srchFrYm="202601", srchToYm="202603", lv="2", regSeCd="1", numOfRows="10")
rows("hh lv2 경북 202611", "hh", admmCd="4700000000", srchFrYm="202611", srchToYm="202611", lv="2", regSeCd="1")
rows("hh lv2 광주 202001", "hh", admmCd="2900000000", srchFrYm="202001", srchToYm="202001", lv="2", regSeCd="1")
rows("hh lv2 전남광주 202610", "hh", admmCd="1200000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1")
rows("hh lv3 포항 202610", "hh", admmCd="4711000000", srchFrYm="202610", srchToYm="202610", lv="3", regSeCd="1")
rows("hh regSeCd2 경북", "hh", admmCd="4700000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="2", numOfRows="5")
rows("age lv2 경북 202610", "age", admmCd="4700000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1", numOfRows="3")
t, _ = call("age", admmCd="4700000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1", numOfRows="1")
print("age raw:", t[:1500])
