"""행정동(읍면동) 인구 수집 -> data/dong/pop_{시도}.json

시군구 수집(collect.py)이 만든 달 가운데 최근 DONG_MONTHS개월만 받음.
읍면동 자료는 시군구 코드로 요청해야 해서(시도 코드로는 NODATA) 시군구마다 한 번씩 요청함.
한 시도·한 구간(3개월)이 모두 받아졌을 때만 그 시도의 그 달들을 저장함.

출장소(예: 무안군 삼향읍남악출장소)나 새로 나뉜 동(예: 평택시 고덕1동)은 경계 파일에 따로 없어서
그 동이 속한 읍면동(삼향읍, 고덕동)에 더함.

종료 코드: 0 정상, 2 오류, 3 시간 제한으로 멈춤(남은 달 있음)
환경 변수: DATA_GO_KR_KEY, DONG_MONTHS(기본 25), DONG_WORKERS(기본 1), TIME_LIMIT_MIN
"""
import json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C

DONG_MONTHS = int(os.environ.get("DONG_MONTHS", "25") or 25)
DIR = os.path.join(C.ROOT, "data", "dong")
DFIELDS = ["tot", "male", "feml", "hh"]
WORKERS = int(os.environ.get("DONG_WORKERS", "1") or 1)  # 동시에 보내면 API가 응답하지 않아서 1개씩
VER = 2  # 출장소 합산을 넣은 판. 이보다 예전 파일은 다시 받음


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


def norm(n):
    """'화수1.화평동' -> '화수1·화평동' (표기 차이 맞춤)"""
    return n.strip().replace(".", "·").replace("ㆍ", "·")


def stem(n):
    """'고덕1동' -> ('고덕', '동'), '구지면' -> ('구지', '면')"""
    m = re.match(r"^(.*?)(제?\d+)?([읍면동가리])$", n)
    return (m.group(1), m.group(3)) if m else (n, "")


def parent_of(name, c5, sgg_dongs, code=None):
    """경계 파일에 없는 동 이름 -> 같은 시군구 안의 읍면동 코드 (없으면 None)"""
    ds = sgg_dongs.get(c5, [])
    if "출장소" in name:
        hit = [d for d in ds if name.startswith(d["name"])] or \
            [d for d in ds if stem(d["name"])[0] and name.startswith(stem(d["name"])[0])]
        if hit:
            return max(hit, key=lambda d: len(d["name"]))["code"]
    st, kind = stem(name.replace("출장소", ""))
    for want_kind in (kind, None):
        hit = [d for d in ds if stem(d["name"])[0] == st and (want_kind is None or stem(d["name"])[1] == want_kind)]
        if len(hit) == 1:
            return hit[0]["code"]
    if "출장소" in name and code and ds:
        # 이름으로 못 찾은 출장소(예: 보령시 원산출장소)는 코드가 바로 앞인 읍면동에 더함
        before = [d for d in ds if d["code"] < code]
        if before:
            return max(before, key=lambda d: d["code"])["code"]
    return None


def estimate(out, dongs, pop):
    """동이 둘로 나뉘기 전 달: 예전 동 자료는 지금 경계에 없어서 새 동들이 비어 보임.
    그 달 시군구 인구 - 있는 동 합계(= 예전 동 인구)를, 새 동들이 처음 함께 나온 달의 비율로 나눠 추정함.
    -> out["est"] = {동코드: {달: [tot, male, feml, hh]}} (series는 그대로 둠)"""
    pidx = {m: i for i, m in enumerate(pop["months"])}
    ms, ser = out["months"], out["series"]
    by_sgg = {}
    for d in dongs:
        if d["code"] in ser:
            by_sgg.setdefault(d["sgg"], []).append(d["code"])
    est = {}
    for sgg, codes in by_sgg.items():
        rows = pop["series"].get(sgg)
        if not rows:
            continue
        for i, m in enumerate(ms):
            miss = [c for c in codes if not ser[c][i]]
            r = rows[pidx[m]] if m in pidx else None
            if not miss or not r:
                continue
            tot = [r[0], r[1], r[2], r[5]]  # population.json: tot, male, feml, ..., hh
            have = [sum(ser[c][i][k] for c in codes if ser[c][i]) for k in range(4)]
            diff = [t - h if t is not None else None for t, h in zip(tot, have)]
            if not diff[0] or diff[0] <= 0:
                continue
            # 없는 동들이 모두 처음 함께 나온 달의 값을 비율로
            j = next((j for j in range(i + 1, len(ms)) if all(ser[c][j] for c in miss)), None)
            if j is None:
                continue
            w = {c: ser[c][j] for c in miss}
            wsum = [sum(w[c][k] for c in miss) for k in range(4)]
            if not (0.6 <= diff[0] / wsum[0] <= 1.4):  # 합이 안 어울리면(다른 까닭의 차이) 추정하지 않음
                continue
            for c in miss:
                est.setdefault(c, {})[m] = [round(diff[k] * w[c][k] / wsum[k]) if diff[k] is not None and wsum[k] else None
                                            for k in range(4)]
    if est:
        out["est"] = est
    return out


def estimate_only():
    """API 없이 저장된 파일에 추정만 다시 넣음"""
    dgeo, _ = load_dong_geo()
    pop = json.load(open(C.OUT, encoding="utf-8"))
    for sd, g in dgeo.items():
        p = os.path.join(DIR, f"pop_{sd}.json")
        if not os.path.exists(p):
            continue
        o = json.load(open(p, encoding="utf-8"))
        o.pop("est", None)
        o = estimate(o, g["dongs"], pop)
        n = sum(len(v) for v in o.get("est", {}).values())
        if n:
            print(sd, "추정", len(o["est"]), "곳", n, "건")
        open(p, "w", encoding="utf-8").write(json.dumps(o, ensure_ascii=False, separators=(",", ":")))


def main():
    if "--estimate-only" in sys.argv:
        return estimate_only() or 0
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
                by_dname.setdefault((sd, key, norm(d["name"])), d["code"])
    sgg_dongs = {}
    for g in dgeo.values():
        for d in g["dongs"]:
            sgg_dongs.setdefault(d["sgg"], []).append(d)

    # 같은 시도 안에서 이름이 하나뿐인 동 (구가 개편된 인천 중구·동구·서구의 예전 자료용)
    from collections import Counter
    uniq = {}
    for sd, g in dgeo.items():
        cnt = Counter(norm(d["name"]) for d in g["dongs"])
        for d in g["dongs"]:
            if cnt[norm(d["name"])] == 1:
                uniq[(sd, norm(d["name"]))] = d["code"]

    pop = json.load(open(C.OUT, encoding="utf-8"))
    want = [m.replace("-", "") for m in pop["months"]][-DONG_MONTHS:]
    sido_tot = {sd: {m.replace("-", ""): (r[0] if r else None) for m, r in zip(pop["months"], rows)}
                for sd, rows in pop.get("sido_series", {}).items()}

    # 기존 파일 읽기: store[sd][ym] = {동코드: [..]}
    store, unassigned = {}, {}
    for sd in C.SIDO_CODES:
        unassigned[sd] = {}
        p = os.path.join(DIR, f"pop_{sd}.json")
        store[sd] = {}
        if os.path.exists(p):
            o = json.load(open(p, encoding="utf-8"))
            if o.get("ver") != VER:
                continue
            for i, ym in enumerate(o["months"]):
                k = ym.replace("-", "")
                if k in want:
                    store[sd][k] = {c: s[i] for c, s in o["series"].items() if s[i]}
                    unassigned[sd][k] = o.get("unassigned", {}).get(ym, 0)

    def complete(sd, m):
        """그 달 자료가 있고, 동 합계가 시도 인구와 0.5% 안으로 맞으면 다 받은 것"""
        if m not in store[sd]:
            return False
        t = sido_tot.get(sd, {}).get(m)
        s = sum(v[0] for v in store[sd][m].values()) + unassigned[sd].get(m, 0)
        return not t or abs(t - s) <= t * 0.005

    def left_months():
        return [m for m in want if not all(complete(sd, m) for sd in C.SIDO_CODES)]

    # 시군구별로 받아 둔 중간 결과 (시도 하나가 다 받아지기 전에 끊겨도 다음 실행에서 이어 받음)
    def part_path(sd):
        return os.path.join(DIR, f"partial_{sd}.json")
    partial = {}
    for sd in C.SIDO_CODES:
        pp = part_path(sd)
        partial[sd] = json.load(open(pp, encoding="utf-8")) if os.path.exists(pp) else {}

    todo = left_months()
    print(f"받을 달: {len(todo)}개 ({todo[0] if todo else '-'} ~ {todo[-1] if todo else '-'})")

    chunks = [todo[i:i + C.CHUNK] for i in range(0, len(todo), C.CHUNK)]
    errors, unmatched, merged = [], {}, {}
    cached = 0  # 이번에 새로 받아 둔 시군구 수
    fails = 0   # 연달아 실패한 요청 수
    stop = None
    for months in reversed(chunks):  # 최근 달부터
        fr, to = months[0], months[-1]
        for sd in C.SIDO_CODES:
            need = [m for m in months if not complete(sd, m)]
            if not need:
                continue
            if fails >= 4:
                stop = "API가 응답하지 않아 중단 (다음 정기 실행에서 다시 시도)"
            elif C.over():
                stop = "시간 제한으로 중단 (남은 달은 다음 실행에서 받음)"
            if stop:
                break
            key = f"{need[0]}-{need[-1]}"
            part = partial[sd].setdefault(key, {})
            ok = True
            try:
                # 1) 그 시기의 시군구 목록 (예전 시도 코드 포함)
                by_m = {m: {} for m in need}
                for code in [sd] + C.SIDO_OLD.get(sd, []):
                    for r in retry(fetch, code + "00000000", need[0], need[-1], "2"):
                        if r.get("statsYm") in by_m:
                            by_m[r["statsYm"]][str(r.get("admmCd", ""))[:5]] = (r.get("sggNm") or "").strip()
            except C.ApiError as e:
                ok = False
                fails += 1
                errors.append(f"{sd} {key} 시군구 목록: {e}")
                print("  !", errors[-1], flush=True)
                continue
            # 2) 구가 있는 시는 그 달에 구 자료가 있으면 건너뜀 (시군구 코드 -> 쓸 달)
            leaf_months = {}
            for m, sggs in by_m.items():
                names = set(sggs.values())
                for c, n in sggs.items():
                    if not (n.endswith("시") and " " not in n and any(x.startswith(n + " ") for x in names)):
                        leaf_months.setdefault(c, set()).add(m)
            # 3) 시군구마다 읍면동 요청 (받아 둔 시군구는 건너뜀)
            for c5 in sorted(leaf_months):
                if c5 in part:
                    continue
                if C.over() or fails >= 4:
                    ok = False
                    break
                use = leaf_months[c5]
                try:
                    rows = retry(fetch, c5 + "00000", min(use), max(use), "3")
                except C.ApiError as e:
                    ok = False
                    fails += 1
                    errors.append(f"{sd} {key} {c5}: {e}")
                    print("  !", errors[-1], flush=True)
                    continue
                fails = 0
                cached += 1
                part[c5] = [[r.get("statsYm"), str(r.get("admmCd", "")), (r.get("sggNm") or "").strip(),
                             (r.get("dongNm") or "").strip(), C.num(r.get("totNmprCnt")), C.num(r.get("maleNmprCnt")),
                             C.num(r.get("femlNmprCnt")), C.num(r.get("hhCnt"))]
                            for r in rows if r.get("statsYm") in use and r.get("dongNm")]
            if not ok:
                print(f"  {key} {sd}: 시군구 {len(part)}/{len(leaf_months)}곳까지 받음", flush=True)
                continue
            # 4) 동 코드 맞추기
            got = {m: {} for m in need}
            un = {m: 0 for m in need}
            for c5, rows in part.items():
                for ym, adm, sgg_raw, dname, *v in rows:
                    dname = norm(dname)
                    if ym not in got or v[0] is None:
                        continue
                    code = adm if adm in dong_sido else None
                    r = {"admmCd": adm, "sggNm": sgg_raw, "ctpvNm": ""}
                    if not code:
                        row_sgg = C.map_code(r, by_code, by_name)
                        sgg_nm = by_code[row_sgg]["name"] if row_sgg else sgg_raw
                        code = by_dname.get((sd, sgg_nm, dname)) or by_dname.get((sd, sgg_nm.split(" ")[0], dname))
                    if not code:
                        row_c5 = adm[:5] if adm[:5] in sgg_dongs else C.map_code(r, by_code, by_name)
                        code = parent_of(dname, row_c5, sgg_dongs, adm)
                        if code:
                            merged[f"{sgg_raw} {dname}"] = code
                    if not code:
                        code = uniq.get((sd, dname))
                    if code and dong_sido.get(code) == sd:
                        old = got[ym].get(code)
                        got[ym][code] = [a + b for a, b in zip(old, v)] if old else list(v)
                    else:
                        unmatched[f"{adm} {sgg_raw} {dname}"] = ym
                        un[ym] += v[0]
            for m in need:
                if got[m]:
                    store[sd][m] = got[m]
                    unassigned[sd][m] = un[m]
            del partial[sd][key]
            print(f"  {key} {sd}: {sum(len(got[m]) for m in need)}행", flush=True)
        if stop:
            print("  !", stop)
            errors.append(stop)
            break

    if merged:
        print(f"  다른 동에 더한 곳 {len(merged)}곳:", ", ".join(sorted(merged))[:3000])
    if unmatched:
        print(f"  지도와 맞지 않는 동 {len(unmatched)}곳:", ", ".join(sorted(unmatched))[:3000])

    changed = 0
    for sd in C.SIDO_CODES:
        pp = part_path(sd)
        partial[sd] = {k: v for k, v in partial[sd].items() if v}
        if partial[sd]:
            json.dump(partial[sd], open(pp, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        elif os.path.exists(pp):
            os.remove(pp)
        ms = sorted(store[sd])
        if not ms:
            continue
        codes = [d["code"] for d in dgeo[sd]["dongs"]]
        out = {
            "ver": VER,
            "months": [f"{m[:4]}-{m[4:]}" for m in ms],
            "fields": DFIELDS,
            # 지도 경계에 없는 동(예: 나중에 둘로 나뉜 동의 예전 자료)의 인구 합. 지도에는 안 그림
            "unassigned": {f"{m[:4]}-{m[4:]}": unassigned[sd][m] for m in ms if unassigned[sd].get(m)},
            "series": {c: [store[sd][m].get(c) for m in ms] for c in codes},
        }
        out = estimate(out, dgeo[sd]["dongs"], pop)
        text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        p = os.path.join(DIR, f"pop_{sd}.json")
        if os.path.exists(p) and open(p, encoding="utf-8").read() == text:
            continue
        open(p, "w", encoding="utf-8").write(text)
        changed += 1
    print(f"저장: 시도 {changed}곳 파일 갱신")
    left = left_months()
    print(f"남은 달: {len(left)}개")
    for sd in C.SIDO_CODES:
        bad = [m for m in want if m in store[sd] and not complete(sd, m)]
        if bad:
            print(f"  {sd}: 동 합계가 시도 인구와 다른 달 {len(bad)}개 ({bad[0]}~{bad[-1]})")
    if not left:
        return 0
    # 이번에 다 받은 달이 늘었거나 새로 받아 둔 시군구가 있으면 이어 받기(3). 아니면 다음 정기 실행에서 다시 시도
    # (끝까지 받았는데도 합계가 안 맞는 달은 다시 이어 받지 않음: 같은 결과만 되풀이되므로)
    pending = any(partial[sd] for sd in C.SIDO_CODES)
    if len(left) < len(todo) or (cached and pending):
        return 3
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
