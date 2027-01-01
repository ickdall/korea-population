"""국토교통부 공동주택(K-apt) 단지 목록 + 기본정보 -> data/apt/apt.json

- 단지 목록: AptListService4/getSigunguAptList4 (시군구별 단지코드)
- 기본 정보: AptBasisInfoServiceV5/getAphusBassInfoV5 (세대수·동수·주소·사용승인일 등)
대상 시도는 APT_SIDO(기본: 영남권 26,27,31,47,48). 시간 제한에 걸리면 rc 3으로 끝내고 이어 받음.
기본 정보는 한 번 받으면 90일 동안 다시 받지 않음(목록에 새로 생긴 단지만 새로 받음).
"""
import json, os, sys, time, urllib.parse, urllib.request, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C

KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
SIDO = os.environ.get("APT_SIDO", "26,27,31,47,48").split(",")
OUT = os.path.join(C.ROOT, "data", "apt", "apt.json")
B = "https://apis.data.go.kr/1613000/"
T0, LIMIT = time.time(), float(os.environ.get("TIME_LIMIT_MIN", "75")) * 60
VER = 1


class Err(Exception):
    pass


def call(op, **p):
    url = B + op + "?" + urllib.parse.urlencode({"serviceKey": KEY, "_type": "json", **p})
    last = None
    for i in range(4):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            resp = d.get("response") or d.get("Response") or {}
            head = resp.get("header") or resp.get("head") or {}
            code = str(head.get("resultCode", ""))
            if code in ("03", "3"):
                return 0, []
            if code not in ("00", "0", "000"):
                gw = (d.get("OpenAPI_ServiceResponse") or {}).get("cmmMsgHeader", {})
                raise Err(f"resultCode={code} {head.get('resultMsg') or gw.get('errMsg')}")
            body = resp.get("body") or resp
            items = body.get("items") or []
            if isinstance(items, dict):
                items = items.get("item") or []
            if isinstance(items, dict):
                items = [items]
            return int(body.get("totalCount") or len(items)), items
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code} {e.read()[:200]!r}"
            if e.code in (401, 403):
                raise Err(last)
        except (Err, ValueError) as e:
            last = str(e)
            if "NOT_REGISTERED" in last or "LIMITED" in last:
                raise
        except Exception as e:
            last = str(e)
        time.sleep(2 + 3 * i)
    raise Err(last)


def num(v):
    try:
        return int(float(str(v).replace(",", "")))
    except Exception:
        return None


def main():
    if not KEY:
        print("DATA_GO_KR_KEY 없음")
        return 1
    g, by_code, by_name = C.load_geo()
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    apts = {a["c"]: a for a in old.get("apts", [])}
    today = dt.date.today()
    # 1) 시군구마다 단지 목록
    seen = {}
    for r in g["regions"]:
        if r["sido"] not in SIDO:
            continue
        page = 1
        while True:
            tot, items = call("AptListService4/getSigunguAptList4", sigunguCode=r["code"], pageNo=page, numOfRows=1000)
            for it in items:
                c = it.get("kaptCode")
                if c:
                    seen[c] = {"sgg": r["code"], "name": it.get("kaptName"), "bjd": it.get("bjdCode"),
                               "ldong": " ".join(x for x in (it.get("as3"), it.get("as4")) if x)}
            if page * 1000 >= tot or not items:
                break
            page += 1
        print(r["code"], r["name"], "단지", tot)
    print("목록 단지:", len(seen))
    # 2) 기본 정보 (새 단지, 오래된 단지 먼저)
    def stale(c):
        a = apts.get(c)
        return not a or a.get("v") != VER or (today - dt.date.fromisoformat(a["f"])).days > 90
    todo = sorted((c for c in seen if stale(c)), key=lambda c: apts.get(c, {}).get("f", ""))
    print("기본 정보 받을 단지:", len(todo))
    done = err = 0
    for c in todo:
        if time.time() - T0 > LIMIT:
            break
        try:
            _, items = call("AptBasisInfoServiceV5/getAphusBassInfoV5", kaptCode=c)
        except Err as e:
            err += 1
            print("오류", c, e)
            if "NOT_REGISTERED" in str(e) or "LIMITED" in str(e) or err > 30:
                break
            continue
        it = items[0] if items else {}
        s = seen[c]
        apts[c] = {"c": c, "n": it.get("kaptName") or s["name"], "sgg": s["sgg"], "bjd": it.get("bjdCode") or s["bjd"],
                   "ld": s["ldong"], "addr": it.get("kaptAddr"), "road": it.get("doroJuso"),
                   "hh": num(it.get("kaptdaCnt")), "dong": num(it.get("kaptDongCnt")), "use": it.get("kaptUsedate"),
                   "type": it.get("codeAptNm"), "sale": it.get("codeSaleNm"), "f": today.isoformat(), "v": VER}
        done += 1
        if done % 500 == 0:
            print("기본 정보", done, "/", len(todo))
    # 목록에서 사라진 단지는 뺌 (이번 대상 시도 안에서만)
    for c in list(apts):
        if apts[c]["sgg"][:2] in SIDO and c not in seen:
            del apts[c]
    lst = sorted(apts.values(), key=lambda a: (a["sgg"], -(a["hh"] or 0)))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"updated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"),
               "source": "국토교통부 공동주택관리정보시스템(K-apt) 단지 기본정보", "sido": sorted(set(SIDO) | set(old.get("sido", []))),
               "apts": lst}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    left = sum(1 for c in seen if stale(c))
    print(f"저장: {len(lst)}단지, 이번에 받은 기본 정보 {done}, 오류 {err}, 남은 단지 {left}")
    if left and done:
        return 3
    return 0 if not err else 1


if __name__ == "__main__":
    sys.exit(main())
