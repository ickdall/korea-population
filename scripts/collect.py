"""행정안전부 주민등록 인구(공공데이터포털 API)를 시군구 단위로 모아 data/population.json에 저장.

- 인구·세대: apis.data.go.kr/1741000/admmPpltnHhStus (필수)
- 성·연령:   apis.data.go.kr/1741000/admmSexdAgePpltn (승인 전이면 건너뜀)

환경 변수
  DATA_GO_KR_KEY   공공데이터포털 일반 인증키 (Encoding/Decoding 모두 가능)
  BACKFILL_FROM    처음 받을 달 (YYYYMM, 기본 202001). 이미 받은 달은 다시 받지 않음
  REFRESH_MONTHS   최근 몇 달을 매번 다시 받을지 (기본 2)
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "data", "geo.json")
OUT = os.path.join(ROOT, "data", "population.json")

KEY = urllib.parse.unquote(os.environ.get("DATA_GO_KR_KEY", "").strip())
BACKFILL_FROM = os.environ.get("BACKFILL_FROM", "").strip() or "202001"
REFRESH_MONTHS = int(os.environ.get("REFRESH_MONTHS", "2") or 2)

HH_API = "https://apis.data.go.kr/1741000/admmPpltnHhStus/selectAdmmPpltnHhStus"
AGE_API = "https://apis.data.go.kr/1741000/admmSexdAgePpltn/selectAdmmSexdAgePpltn"

# 시도 코드: 지금 코드와 예전 코드(통합·개편 전)를 모두 조회
SIDO_CODES = ["11", "26", "27", "28", "29", "30", "31", "36", "41", "42", "43",
              "44", "45", "46", "47", "48", "50", "51", "52", "12"]
# 예전 시도 코드 -> 지금 시도 코드
SIDO_REMAP = {"29": "12", "46": "12", "42": "51", "45": "52"}
# 시도를 옮긴 시군구 (예전 코드 -> 지금 코드)
SGG_REMAP = {"47720": "27720"}  # 군위군: 경북 -> 대구 (2023.7)

FIELDS = ["tot", "male", "feml", "a0_14", "a65", "hh"]


class ApiError(Exception):
    pass


def ym_add(ym, n):
    y, m = int(ym[:4]), int(ym[4:])
    t = y * 12 + (m - 1) + n
    return f"{t // 12:04d}{t % 12 + 1:02d}"


def ym_range(a, b):
    out = []
    while a <= b:
        out.append(a)
        a = ym_add(a, 1)
    return out


def call(api, tries=4, **params):
    q = {"serviceKey": KEY, "type": "JSON", **params}
    url = api + "?" + urllib.parse.urlencode(q)
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                text = r.read().decode("utf-8", "replace")
            d = json.loads(text)
            resp = d.get("Response") or d.get("response") or {}
            head = resp.get("head") or {}
            code = str(head.get("resultCode", ""))
            if code == "3":  # NODATA
                return 0, []
            if code not in ("0", "00"):
                gw = d.get("OpenAPI_ServiceResponse", {}).get("cmmMsgHeader", {})
                raise ApiError(f"resultCode={code} {head.get('resultMsg') or gw.get('errMsg')}")
            items = (resp.get("items") or {}).get("item") or []
            if isinstance(items, dict):
                items = [items]
            return int(head.get("totalCount") or 0), items
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise ApiError(f"HTTP {e.code} (키 미등록 또는 활용신청 미승인)")
            last = f"HTTP {e.code}"
        except ApiError:
            raise
        except Exception as e:  # 연결 끊김, 시간 초과 등
            last = str(e)
        time.sleep(3 * (i + 1))
    raise ApiError(f"재시도 실패: {last}")


def fetch_all(api, sido, fr, to):
    rows, page, size = [], 1, 1000
    while True:
        total, items = call(api, admmCd=sido + "00000000", srchFrYm=fr, srchToYm=to,
                            lv="2", regSeCd="1", numOfRows=str(size), pageNo=str(page))
        rows += items
        if not items or len(rows) >= total or len(items) < size:
            return rows
        page += 1


def num(v):
    try:
        return int(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def age_buckets(row):
    """응답의 male{N}AgeNmprCnt / feml{N}AgeNmprCnt 항목을 10세 단위(0~100+) 11칸으로 묶음."""
    m, f = [0] * 11, [0] * 11
    singles = {"m": {}, "f": {}}
    found = False
    for k, v in row.items():
        g = re.match(r"^(male|feml)(\d+)AgeNmprCnt$", k)
        if not g:
            continue
        n = num(v)
        if n is None:
            continue
        found = True
        age = int(g.group(2))
        side = "m" if g.group(1) == "male" else "f"
        singles[side][age] = n
        (m if side == "m" else f)[min(age // 10, 10)] += n
    if not found:
        return None
    ages = sorted(singles["m"])
    step = ages[1] - ages[0] if len(ages) > 1 else 10
    if step == 1:  # 1세 단위
        a0 = sum(v for s in singles.values() for a, v in s.items() if a <= 14)
    else:          # 10세 단위면 0~14세는 0~9세 + 10~19세의 절반으로 어림
        a0 = None
    a65 = sum(v for s in singles.values() for a, v in s.items() if a >= 65) if step in (1, 5) else None
    if step == 10:
        a65 = None
    return {"m": m, "f": f, "a0_14": a0, "a65": a65, "step": step}


def load_geo():
    g = json.load(open(GEO, encoding="utf-8"))
    by_code = {r["code"]: r for r in g["regions"]}
    by_name = {(r["sido"], r["name"]): r["code"] for r in g["regions"]}
    return g, by_code, by_name


def map_code(row, by_code, by_name):
    """API 행 -> 지도 시군구 코드(5자리). 맞는 지역이 없으면 None."""
    c5 = str(row.get("admmCd", ""))[:5]
    c5 = SGG_REMAP.get(c5, c5)
    if c5 in by_code:
        return c5
    sido = SIDO_REMAP.get(c5[:2], c5[:2])
    return by_name.get((sido, (row.get("sggNm") or "").strip()))


def main():
    if not KEY:
        print("DATA_GO_KR_KEY가 없어요.", file=sys.stderr)
        return 1
    geo, by_code, by_name = load_geo()
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else None

    # 기존 데이터를 {ym: {code: [..]}} 형태로 펼침
    store, sido_store = {}, {}
    if old:
        for i, ym in enumerate(old["months"]):
            k = ym.replace("-", "")
            store[k] = {c: s[i] for c, s in old["series"].items() if s[i]}
            sido_store[k] = {c: s[i] for c, s in old.get("sido_series", {}).items() if s[i]}

    today = dt.date.today()
    last_possible = ym_add(f"{today.year:04d}{today.month:02d}", -1)
    want = ym_range(BACKFILL_FROM, last_possible)
    have = set(store)
    refresh = set(sorted(have)[-REFRESH_MONTHS:]) if have else set()
    todo = [m for m in want if m not in have or m in refresh]
    print(f"받을 달: {len(todo)}개 ({todo[0] if todo else '-'} ~ {todo[-1] if todo else '-'})")

    errors, unmatched = [], {}
    # 연도별로 묶어 한 번에 조회 (시도 x 연도)
    by_year = {}
    for m in todo:
        by_year.setdefault(m[:4], []).append(m)
    for year, months in sorted(by_year.items()):
        fr, to = months[0], months[-1]
        got = {m: {} for m in months}
        sido_tot = {m: {} for m in months}
        parents = {m: {} for m in months}
        for sido in SIDO_CODES:
            try:
                rows = fetch_all(HH_API, sido, fr, to)
            except ApiError as e:
                errors.append(f"인구 {sido} {fr}-{to}: {e}")
                print("  !", errors[-1])
                continue
            for r in rows:
                ym = str(r.get("statsYm"))
                if ym not in got:
                    continue
                vals = [num(r.get("totNmprCnt")), num(r.get("maleNmprCnt")),
                        num(r.get("femlNmprCnt")), None, None, num(r.get("hhCnt"))]
                if vals[0] is None:
                    continue
                code = map_code(r, by_code, by_name)
                adm = str(r.get("admmCd", ""))
                is_parent = adm[4] == "0" and any(c.startswith(adm[:4]) and c != adm[:5] for c in by_code)
                if code and not is_parent:
                    got[ym][code] = vals
                elif is_parent or not code:
                    parents[ym][(adm[:5], r.get("sggNm"))] = vals
                    if not code and not is_parent:
                        unmatched[f"{adm[:5]} {r.get('ctpvNm')} {r.get('sggNm')}"] = ym
        # 시도 합계: 구가 있는 시는 구 합계, 구 자료가 없는 달은 시 자료로 대신함
        for ym in months:
            if not got[ym]:
                continue
            tot = {}
            for code, v in got[ym].items():
                s = by_code[code]["sido"]
                tot.setdefault(s, [0, 0, 0, None, None, 0])
                for i in (0, 1, 2, 5):
                    tot[s][i] += v[i] or 0
            for (c5, name), v in parents[ym].items():
                if any(k.startswith(c5[:4]) for k in got[ym]):
                    continue  # 구 자료가 있으면 중복
                s = SIDO_REMAP.get(c5[:2], c5[:2])
                if c5 in SGG_REMAP:
                    s = SGG_REMAP[c5][:2]
                tot.setdefault(s, [0, 0, 0, None, None, 0])
                for i in (0, 1, 2, 5):
                    tot[s][i] += v[i] or 0
            store[ym] = got[ym]
            sido_store[ym] = tot
        print(f"  {year}: {sum(len(got[m]) for m in months)}행")

    # 성·연령 (최신 달) — 승인 전이면 건너뜀
    months_all = sorted(store)
    latest = months_all[-1] if months_all else None
    ages, ages_month, age_note = (old or {}).get("ages", {}), (old or {}).get("ages_month"), None
    if latest:
        try:
            new_ages = {}
            for sido in SIDO_CODES:
                for r in fetch_all(AGE_API, sido, latest, latest):
                    code = map_code(r, by_code, by_name)
                    adm = str(r.get("admmCd", ""))
                    is_parent = adm[4] == "0" and any(c.startswith(adm[:4]) and c != adm[:5] for c in by_code)
                    if not code or is_parent:
                        continue
                    b = age_buckets(r)
                    if b:
                        new_ages[code] = b
            if new_ages:
                ages = {c: {"m": b["m"], "f": b["f"]} for c, b in new_ages.items()}
                ages_month = f"{latest[:4]}-{latest[4:]}"
                for c, b in new_ages.items():
                    if c in store[latest]:
                        store[latest][c][3] = b["a0_14"]
                        store[latest][c][4] = b["a65"]
                print(f"  연령: {len(new_ages)}곳 ({ages_month})")
            else:
                age_note = "연령 자료 없음"
        except ApiError as e:
            age_note = f"연령 API 건너뜀: {e}"
            print("  !", age_note)

    if unmatched:
        print("  지도와 맞지 않는 지역:", ", ".join(sorted(unmatched))[:800])

    months_all = sorted(store)
    if not months_all:
        print("저장할 데이터가 없어요.", file=sys.stderr)
        return 2
    codes = sorted(by_code)
    sidos = sorted({r["sido"] for r in geo["regions"]})
    payload = {
        "updated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M"),
        "source": "행정안전부 주민등록 인구통계 (공공데이터포털 API, 거주자+거주불명자+재외국민)",
        "latest": f"{months_all[-1][:4]}-{months_all[-1][4:]}",
        "months": [f"{m[:4]}-{m[4:]}" for m in months_all],
        "fields": FIELDS,
        "series": {c: [store[m].get(c) for m in months_all] for c in codes},
        "sido_series": {s: [sido_store.get(m, {}).get(s) for m in months_all] for s in sidos},
        "ages": ages,
        "ages_month": ages_month,
        "notes": [n for n in [age_note] if n],
    }
    new_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if old:
        a = dict(old); b = dict(payload)
        a.pop("updated_at", None); b.pop("updated_at", None)
        if json.dumps(a, ensure_ascii=False, sort_keys=True) == json.dumps(b, ensure_ascii=False, sort_keys=True):
            print("바뀐 내용 없음")
            return 2 if errors else 0
    with open(OUT, "w", encoding="utf-8") as fp:
        fp.write(new_text)
    print(f"저장: {len(months_all)}개월, 최신 {payload['latest']}, {len(new_text)//1024}KB")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
