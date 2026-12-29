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

import sys
for tag,cd,fr,to in [("서울 2020 1-3","11","202001","202003"),("서울 2016","11","201601","201601"),("서울 2010","11","201001","201001"),
  ("광주29 2025-06","29","202506","202506"),("광주29 2026-06","29","202606","202606"),("전남광주12 2025-06","12","202506","202506"),
  ("전남광주12 2026-06","12","202606","202606"),("전남광주12 2026-07","12","202607","202607"),("강원42 2020","42","202001","202001"),("강원51 2020","51","202001","202001"),
  ("전북45 2023","45","202301","202301"),("전북52 2023","52","202301","202301"),("경기 2023 부천","41","202301","202301"),("서울 4개월","11","202601","202604")]:
    it=rows(tag,"hh",admmCd=cd+"00000000",srchFrYm=fr,srchToYm=to,lv="2",regSeCd="1",numOfRows="3")
