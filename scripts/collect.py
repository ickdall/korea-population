"""행정안전부 주민등록 인구(공공데이터포털 API)를 시군구 단위로 모아 data/population.json에 저장.

- 인구·세대: apis.data.go.kr/1741000/admmPpltnHhStus (필수)
- 성·연령:   apis.data.go.kr/1741000/stdgSexdAgePpltn (법정동 기준, 10세 단위. 시군구 합계는 행정동 기준과 같음)

환경 변수
  DATA_GO_KR_KEY   공공데이터포털 일반 인증키 (Encoding/Decoding 모두 가능)
  BACKFILL_FROM    처음 받을 달 (YYYYMM, 기본 202001). 이미 받은 달은 다시 받지 않음
  REFRESH_MONTHS   최근 몇 달을 매번 다시 받을지 (기본 2)
"""
import datetime as dt
import json
import os
import re
import signal
import threading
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
AGE_API = "https://apis.data.go.kr/1741000/stdgSexdAgePpltn/selectStdgSexdAgePpltn"

# 지금 시도 코드. 자료가 없으면 예전 코드(통합·개편 전)로 다시 조회
SIDO_CODES = ["11", "26", "27", "28", "30", "31", "36", "41", "43", "44",
              "47", "48", "50", "51", "52", "12"]
SIDO_OLD = {"12": ["29", "46"], "51": ["42"], "52": ["45"]}
CHUNK = 3            # API가 한 번에 허용하는 최대 기간(개월)
TIME_LIMIT_MIN = float(os.environ.get("TIME_LIMIT_MIN", "45") or 45)
STARTED = time.time()


def over():
    """시간 제한을 넘겼는지 (넘기면 받은 데까지 저장하고 끝냄)"""
    return (time.time() - STARTED) / 60 > TIME_LIMIT_MIN


def _alarm(signum, frame):
    raise TimeoutError("응답이 90초 넘게 끝나지 않음")
# 예전 시도 코드 -> 지금 시도 코드
SIDO_REMAP = {"29": "12", "46": "12", "42": "51", "45": "52"}
# 시도를 옮긴 시군구 (예전 코드 -> 지금 코드)
SGG_REMAP = {"47720": "27720"}  # 군위군: 경북 -> 대구 (2023.7)

FIELDS = ["tot", "male", "feml", "a0_19", "a60", "hh", "f20_39"]  # 연령 API가 10세 단위라 0~19세, 60세 이상
NF = len(FIELDS)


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


def call(api, tries=3, **params):
    q = {"serviceKey": KEY, "type": "JSON", **params}
    url = api + "?" + urllib.parse.urlencode(q)
    last = None
    for i in range(tries):
        if over():
            raise ApiError("시간 제한")
        try:
            # 응답이 아주 느리게 조금씩 오면 timeout이 안 걸려서, 요청 하나에 90초 상한을 둠
            # (알람은 메인 스레드에서만 쓸 수 있어서, 다른 스레드에서는 timeout만 씀)
            main = threading.current_thread() is threading.main_thread()
            if main:
                signal.signal(signal.SIGALRM, _alarm)
                signal.alarm(90)
            try:
                with urllib.request.urlopen(url, timeout=40) as r:
                    text = r.read().decode("utf-8", "replace")
            finally:
                if main:
                    signal.alarm(0)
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
            # 403은 활용신청 미승인일 때도, 게이트웨이가 불안정할 때도 나와서 다시 시도함
            last = f"HTTP {e.code}" + (" (활용신청 미승인일 수 있음)" if e.code in (401, 403) else "")
        except ApiError:
            raise
        except Exception as e:  # 연결 끊김, 시간 초과 등
            last = str(e)
        time.sleep(5 * (i + 1))
    raise ApiError(f"재시도 실패: {last}")


def fetch_all(api, sido, fr, to):
    rows, page, size = [], 1, 1000
    cd = "stdgCd" if api == AGE_API else "admmCd"
    while True:
        total, items = call(api, **{cd: sido + "00000000"}, srchFrYm=fr, srchToYm=to,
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
    """응답의 male{N}AgeNmprCnt / feml{N}AgeNmprCnt(10세 단위)를 11칸(0~9세 … 100세 이상)으로 묶음."""
    m, f = [0] * 11, [0] * 11
    found = False
    for k, v in row.items():
        g = re.match(r"^(male|feml)(\d+)AgeNmprCnt$", k)
        n = num(v) if g else None
        if n is None:
            continue
        found = True
        (m if g.group(1) == "male" else f)[min(int(g.group(2)) // 10, 10)] += n
    if not found:
        return None
    return {"m": m, "f": f, "a0_19": sum(m[:2]) + sum(f[:2]), "a60": sum(m[6:]) + sum(f[6:]),
            "f20_39": f[2] + f[3]}


def load_geo():
    g = json.load(open(GEO, encoding="utf-8"))
    by_code = {r["code"]: r for r in g["regions"]}
    by_name = {(r["sido"], r["name"]): r["code"] for r in g["regions"]}
    return g, by_code, by_name


def cur_prefix(c5):
    """예전 시도 코드를 지금 코드로 바꾼 시군구 앞 4자리 (구가 있는 시 확인용)"""
    return SIDO_REMAP.get(c5[:2], c5[:2]) + c5[2:4]


def is_parent_code(adm, by_code, name=""):
    """구가 있는 시(예: 포항시 -> 포항시 남구·북구)인지. 이름으로 판단"""
    name = (name or "").strip()
    if not name.endswith("시") or " " in name:
        return False
    sido = SIDO_REMAP.get(adm[:2], adm[:2])
    return any(r["sido"] == sido and r["name"].startswith(name + " ") for r in by_code.values())


def map_code(row, by_code, by_name):
    """API 행 -> 지도 시군구 코드(5자리). 맞는 지역이 없으면 None."""
    c5 = str(row.get("admmCd") or row.get("stdgCd") or "")[:5]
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
            store[k] = {c: s[i] + [None] * (NF - len(s[i])) for c, s in old["series"].items() if s[i]}
            sido_store[k] = {c: s[i] + [None] * (NF - len(s[i])) for c, s in old.get("sido_series", {}).items() if s[i]}

    today = dt.date.today()
    last_possible = ym_add(f"{today.year:04d}{today.month:02d}", -1)
    want = ym_range(BACKFILL_FROM, last_possible)
    have = set(store)
    refresh = set(sorted(have)[-REFRESH_MONTHS:]) if have else set()
    no_data = set((old or {}).get("no_data_months", []))
    if os.environ.get("FORCE_ALL") == "1":  # 이미 받은 달도 모두 다시 받음
        refresh = set(have)
    todo = [m for m in want if (m not in have and m not in no_data) or m in refresh]
    print(f"받을 달: {len(todo)}개 ({todo[0] if todo else '-'} ~ {todo[-1] if todo else '-'})")

    errors, unmatched = [], {}
    chunks = [todo[i:i + CHUNK] for i in range(0, len(todo), CHUNK)]
    # 최근 달부터 받아서, 시간이 모자라도 최신 자료는 먼저 저장되게 함
    # 서버가 불안정해 실패한 구간은 맨 뒤에 한 번 더 시도
    queue = [(m, 0) for m in reversed(chunks)]
    while queue:
        months, attempt = queue.pop(0)
        if over():
            errors.append("시간 제한으로 중단 (남은 달은 다음 실행에서 받음)")
            print("  !", errors[-1])
            break
        fr, to = months[0], months[-1]
        err_before = len(errors)
        got = {m: {} for m in months}
        parents = {m: {} for m in months}
        ok_sido = {m: set() for m in months}
        cur_ok = {m: set() for m in months}
        for sido in SIDO_CODES:
            for code in [sido] + SIDO_OLD.get(sido, []):
                if code != sido and all(sido in cur_ok[m] for m in months):
                    break  # 지금 코드로 모두 받았으면 예전 코드는 조회 안 함
                rows, err = None, None
                for wait in (0, 20, 60):  # 실패한 시도만 잠시 뒤 다시 요청
                    if wait and over():
                        break
                    time.sleep(wait)
                    try:
                        rows = fetch_all(HH_API, code, fr, to)
                        break
                    except ApiError as e:
                        err = e
                if rows is None:
                    errors.append(f"인구 {code} {fr}-{to}: {err}")
                    print("  !", errors[-1])
                    continue
                for r in rows:
                    ym = str(r.get("statsYm"))
                    if ym not in got:
                        continue
                    vals = [num(r.get("totNmprCnt")), num(r.get("maleNmprCnt")),
                            num(r.get("femlNmprCnt")), None, None, num(r.get("hhCnt")), None]
                    if vals[0] is None:
                        continue
                    ok_sido[ym].add(sido)
                    if code == sido:
                        cur_ok[ym].add(sido)
                    mcode = map_code(r, by_code, by_name)
                    adm = str(r.get("admmCd", ""))
                    is_parent = is_parent_code(adm, by_code, r.get("sggNm"))
                    if mcode and not is_parent:
                        got[ym][mcode] = vals
                    else:
                        parents[ym][(adm[:5], r.get("sggNm"))] = vals
                        if not mcode and not is_parent:
                            unmatched[f"{adm[:5]} {r.get('ctpvNm')} {r.get('sggNm')}"] = ym
        saved = []
        for ym in months:
            # 시도가 하나라도 빠진 달은 저장하지 않고 다음에 다시 받음
            if len(ok_sido[ym]) < len(SIDO_CODES):
                continue
            tot = {}
            def add(sd, v):
                tot.setdefault(sd, [0, 0, 0, None, None, 0, None])
                for i in (0, 1, 2, 5):
                    tot[sd][i] = None if tot[sd][i] is None or v[i] is None else tot[sd][i] + v[i]
            for code, v in got[ym].items():
                add(by_code[code]["sido"], v)
            for (c5, name), v in parents[ym].items():
                if any(by_code[k]["name"].startswith((name or "").strip() + " ") and by_code[k]["sido"] == cur_prefix(c5)[:2] for k in got[ym]):
                    continue  # 구 자료가 있으면 중복
                sd = SGG_REMAP[c5][:2] if c5 in SGG_REMAP else SIDO_REMAP.get(c5[:2], c5[:2])
                add(sd, v)
            store[ym] = got[ym]
            sido_store[ym] = tot
            saved.append(ym)
        # 어느 시도에서도 자료가 없던 달(API 제공 범위 밖)은 기록해 두고 다음부터 건너뜀
        recent = ym_add(last_possible, -2)
        for ym in months:
            if not ok_sido[ym] and ym < recent and not any(f" {fr}-{to}:" in e for e in errors):
                no_data.add(ym)
        failed = len(errors) > err_before and len(saved) < len(months)
        if failed and attempt == 0:
            queue.append(([m for m in months if m not in saved], 1))
            del errors[err_before:]  # 다시 시도하므로 오류로 세지 않음
        print(f"  {fr}~{to}: 저장 {len(saved)}개월 ({sum(len(got[m]) for m in saved)}행)")

    # 성·연령: 연령 자료가 없는 모든 달 (최신 달부터, 최신 달은 피라미드용으로 매번)
    months_all = sorted(store)
    latest = months_all[-1] if months_all else None
    ages, ages_month, age_note = (old or {}).get("ages", {}), (old or {}).get("ages_month"), None
    age_fail = 0
    if latest:
        for ym in reversed(months_all):
            if ym != latest and any(v[6] is not None for v in store[ym].values()):
                continue
            if over() or age_fail >= 3:
                age_note = "연령 자료 일부는 다음 실행에서 받음"
                print("  !", age_note)
                break
            try:
                got_age, ok = {}, set()
                for sido in SIDO_CODES:
                    for code in [sido] + SIDO_OLD.get(sido, []):
                        if code != sido and sido in ok:
                            break
                        rows, err = None, None
                        for wait in (0, 20, 60, 120):  # 끊기면 잠시 뒤 다시 요청
                            if wait and over():
                                break
                            time.sleep(wait)
                            try:
                                rows = fetch_all(AGE_API, code, ym, ym)
                                break
                            except ApiError as e:
                                err = e
                        if rows is None:
                            raise err
                        for r in rows:
                            ok.add(sido)
                            mcode = map_code(r, by_code, by_name)
                            adm = str(r.get("stdgCd", ""))
                            is_parent = is_parent_code(adm, by_code, r.get("sggNm"))
                            b = age_buckets(r) if mcode and not is_parent else None
                            if b:
                                got_age[mcode] = b
                for c, b in got_age.items():
                    if c in store[ym]:
                        store[ym][c][3] = b["a0_19"]
                        store[ym][c][4] = b["a60"]
                        store[ym][c][6] = b["f20_39"]
                if ym == latest and got_age:
                    ages = {c: {"m": b["m"], "f": b["f"]} for c, b in got_age.items()}
                    ages_month = f"{latest[:4]}-{latest[4:]}"
                print(f"  연령 {ym}: {len(got_age)}곳")
            except ApiError as e:
                age_note = f"연령 API 일부 실패: {e}"
                age_fail += 1
                print("  !", ym, age_note)

    # 연령을 이번에 못 받은 달은 이전 파일의 값을 그대로 둠 (재수집 중 API 실패 대비)
    if old:
        om = [m.replace("-", "") for m in old.get("months", [])]
        for ym, rows in store.items():
            if ym not in om:
                continue
            j = om.index(ym)
            for c, v in rows.items():
                ov = (old.get("series", {}).get(c) or [None] * len(om))[j]
                if ov and v[3] is None and v[4] is None and ov[3] is not None:
                    v[3], v[4] = ov[3], ov[4]
                    if len(ov) > 6:
                        v[6] = ov[6]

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
        "no_data_months": sorted(no_data),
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
