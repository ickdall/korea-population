"""API 응답 구조 확인용 (키 값은 출력하지 않음)."""
import json, os, urllib.parse, urllib.request

KEY = urllib.parse.unquote(os.environ.get("DATA_GO_KR_KEY", "").strip())
print("key set:", bool(KEY), "len", len(KEY))
APIS = {
    "age": "https://apis.data.go.kr/1741000/admmSexdAgePpltn/selectAdmmSexdAgePpltn",
    "hh": "https://apis.data.go.kr/1741000/admmPpltnHhStus/selectAdmmPpltnHhStus",
}

def call(api, **p):
    q = {"serviceKey": KEY, "type": "JSON", "numOfRows": "100", "pageNo": "1", **p}
    url = APIS[api] + "?" + urllib.parse.urlencode(q)
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            t = r.read().decode("utf-8", "replace")
    except Exception as e:
        t = f"ERR {e}"
    return t

def show(tag, t):
    print(f"\n===== {tag} ({len(t)} bytes)")
    try:
        d = json.loads(t)
    except Exception:
        print(t[:600]); return
    def walk(n, path="", depth=0):
        if depth > 6: return
        if isinstance(n, dict):
            for k, v in n.items():
                if isinstance(v, (dict, list)): walk(v, path + "." + k, depth + 1)
                else: print(f"  {path}.{k} = {str(v)[:60]}")
        elif isinstance(n, list):
            print(f"  {path}[] len={len(n)}")
            if n: walk(n[0], path + "[0]", depth + 1)
            if len(n) > 1 and isinstance(n[-1], dict):
                print("  last:", {k: n[-1][k] for k in list(n[-1])[:8]})
    walk(d)

for api in ("age", "hh"):
    for lv in ("1", "2", "3"):
        show(f"{api} lv={lv} 경북 202610", call(api, admmCd="4700000000", srchFrYm="202610", srchToYm="202610", lv=lv, regSeCd="1"))
show("age 전국 lv=2", call("age", admmCd="1000000000", srchFrYm="202610", srchToYm="202610", lv="2", regSeCd="1"))
show("age 경주 202601-202610 lv=2", call("age", admmCd="4713000000", srchFrYm="202601", srchToYm="202610", lv="2", regSeCd="1"))
show("age 경북 201601 lv=2", call("age", admmCd="4700000000", srchFrYm="201601", srchToYm="201601", lv="2", regSeCd="1"))
