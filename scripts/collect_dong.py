"""행정동(읍면동) 인구 수집 -> data/dong/pop_{시도}.json

시군구 수집(collect.py)이 만든 달 가운데 최근 DONG_MONTHS개월만 받음.
읍면동 자료는 시군구 코드로 요청해야 해서(시도 코드로는 NODATA) 시군구마다 한 번씩 요청함.
한 시도·한 구간(3개월)이 모두 받아졌을 때만 그 시도의 그 달들을 저장함.

환경 변수: DATA_GO_KR_KEY, DONG_MONTHS(기본 25), TIME_LIMIT_MIN
"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C

DONG_MONTHS = int(os.environ.get("DONG_MONTHS", "25") or 25)
DIR = os.path.join(C.ROOT, "data", "dong")
DFIELDS = ["tot", "male", "feml", "hh"]


def fetch(code, fr, to, lv):
    rows, page = [], 1
    while True:
        total, items = C.call(C.HH_API, admmCd=code, srchFrYm=fr, srchToYm=to, lv=lv,
                              regSeCd="1", numOfRows="1000", pageNo=str(page))
        rows += items
        if not items or len(rows) >= total or len(items) < 1000:
            return rows
        page += 1


def retry(fn, *a):
    err = None
    for wait in (0, 20, 60):
        if wait and C.over():
            break
        time.sleep(wait)
        try:
            return fn(*a)
        except C.ApiError as e:
            err = e
    raise err or C.ApiError("시간 제한")


def load_dong_geo():
    geo, idx_code = {}, {}
    for sd in C.SIDO_CODES:
        g = json.load(open(os.path.join(DIR, f"geo_{sd}.json"), encoding="utf-8"))
        geo[sd] = g
        for d in g["dongs"]:
            idx_code[d["code"]] = sd
    return geo, idx_code


def main():
    if not C.KEY:
        print("DATA_GO_KR_KEY가 없어요.", file=sys.stderr)
        return 1
    sgeo, by_code, by_name = C.load_geo()
    dgeo, dong_sido = load_dong_geo()
    # (시도, 시군구 이름, 동 이름) -> 동 코드. 시군구 이름은 "포항시 남구"와 "포항시" 둘 다 넣음 (구가 생기기 전 자료용)
    by_dname = {}
    for sd, g in dgeo.items():
        for d in g["dongs"]:
            nm = by_code[d["sgg"]]["name"] if d["sgg"] in by_code else ""
            for key in {nm, nm.split(" ")[0]}:
                by_dname.setdefault((sd, key, d["name"]), d["code"])

    pop = json.load(open(C.OUT, encoding="utf-8"))
    want = [m.replace("-", "") for m in pop["months"]][-DONG_MONTHS:]

    # 기존 파일 읽기: store[sd][ym] = {동코드: [..]}
    store = {}
    for sd in C.SIDO_CODES:
        p = os.path.join(DIR, f"pop_{sd}.json")
        store[sd] = {}
        if os.path.exists(p):
            o = json.load(open(p, encoding="utf-8"))
            for i, ym in enumerate(o["months"]):
                k = ym.replace("-", "")
                if k in want:
                    store[sd][k] = {c: s[i] for c, s in o["series"].items() if s[i]}
    todo = [m for m in want if any(m not in store[sd] for sd in C.SIDO_CODES)]
    print(f"받을 달: {len(todo)}개 ({todo[0] if todo else '-'} ~ {todo[-1] if todo else '-'})")

    chunks = [todo[i:i + C.CHUNK] for i in range(0, len(todo), C.CHUNK)]
    errors, unmatched = [], {}
    for months in reversed(chunks):  # 최근 달부터
        fr, to = months[0], months[-1]
        for sd in C.SIDO_CODES:
            need = [m for m in months if m not in store[sd]]
            if not need:
                continue
            if C.over():
                errors.append("시간 제한으로 중단 (남은 달은 다음 실행에서 받음)")
                break
            got = {m: {} for m in need}
            ok = True
            try:
                # 1) 그 시기의 시군구 목록 (예전 시도 코드 포함)
                by_m = {m: {} for m in need}
                for code in [sd] + C.SIDO_OLD.get(sd, []):
                    for r in retry(fetch, code + "00000000", need[0], need[-1], "2"):
                        if r.get("statsYm") in by_m:
                            by_m[r["statsYm"]][str(r.get("admmCd", ""))[:5]] = (r.get("sggNm") or "").strip()
                # 2) 구가 있는 시는 그 달에 구 자료가 있으면 건너뜀 (시군구 코드 -> 쓸 달)
                leaf_months = {}
                for m, sggs in by_m.items():
                    names = set(sggs.values())
                    for c, n in sggs.items():
                        if not (n.endswith("시") and " " not in n and any(x.startswith(n + " ") for x in names)):
                            leaf_months.setdefault(c, set()).add(m)
                # 3) 시군구마다 읍면동 요청
                for c5 in sorted(leaf_months):
                    use = leaf_months[c5]
                    for r in retry(fetch, c5 + "00000", min(use), max(use), "3"):
                        ym = r.get("statsYm")
                        if ym not in use or not r.get("dongNm"):
                            continue
                        v = [C.num(r.get("totNmprCnt")), C.num(r.get("maleNmprCnt")),
                             C.num(r.get("femlNmprCnt")), C.num(r.get("hhCnt"))]
                        if v[0] is None:
                            continue
                        adm = str(r.get("admmCd", ""))
                        code = adm if adm in dong_sido else None
                        if not code:
                            row_sgg = C.map_code(r, by_code, by_name)
                            sgg_nm = by_code[row_sgg]["name"] if row_sgg else (r.get("sggNm") or "").strip()
                            code = by_dname.get((sd, sgg_nm, r["dongNm"].strip())) or \
                                by_dname.get((sd, sgg_nm.split(" ")[0], r["dongNm"].strip()))
                        if code and dong_sido.get(code) == sd:
                            got[ym][code] = v
                        else:
                            unmatched[f"{adm} {r.get('sggNm')} {r.get('dongNm')}"] = ym
            except C.ApiError as e:
                ok = False
                errors.append(f"{sd} {fr}-{to}: {e}")
                print("  !", errors[-1], flush=True)
            if ok:
                for m in need:
                    if got[m]:
                        store[sd][m] = got[m]
                print(f"  {fr}~{to} {sd}: {sum(len(got[m]) for m in need)}행", flush=True)
        if errors and errors[-1].startswith("시간 제한"):
            print("  !", errors[-1])
            break

    if unmatched:
        print(f"  지도와 맞지 않는 동 {len(unmatched)}곳:", ", ".join(sorted(unmatched))[:1500])

    changed = 0
    for sd in C.SIDO_CODES:
        ms = sorted(store[sd])
        if not ms:
            continue
        codes = [d["code"] for d in dgeo[sd]["dongs"]]
        out = {
            "months": [f"{m[:4]}-{m[4:]}" for m in ms],
            "fields": DFIELDS,
            "series": {c: [store[sd][m].get(c) for m in ms] for c in codes},
        }
        text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        p = os.path.join(DIR, f"pop_{sd}.json")
        if os.path.exists(p) and open(p, encoding="utf-8").read() == text:
            continue
        open(p, "w", encoding="utf-8").write(text)
        changed += 1
    print(f"저장: 시도 {changed}곳 파일 갱신")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
