"""초등학교·중학교·고등학교 방학 기간 수집 (나이스 교육정보 개방 포털) -> data/school/vac_{학년도}.json

1) 교육청마다 학교 목록(schoolInfo)을 받아 주소로 시군구를 정함
2) 학교마다 그 학년도(3월~다음 해 2월) 학사일정(SchoolSchedule)을 받아
   '여름방학'·'겨울방학' 날짜(없으면 방학식 다음 날 ~ 개학식 전날)로 방학 기간을 정함

학교마다 요청해야 해서(약 9,600곳) 시간 제한에 걸리면 받은 데까지 저장하고 다음 실행에서 이어 받음.
받은 지 REFRESH_DAYS일이 지난 학교는 다시 받음 (학교가 일정을 나중에 고치거나 올리므로).

종료 코드: 0 정상, 2 오류, 3 시간 제한으로 멈춤(남은 학교 있음)
환경 변수: NEIS_KEY, SCHOOL_AY(기본: 지금 학년도), REFRESH_DAYS(기본 7), TIME_LIMIT_MIN
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C

KEY = os.environ.get("NEIS_KEY", "").strip()
BASE = "https://open.neis.go.kr/hub/"
KST = dt.timezone(dt.timedelta(hours=9))
TODAY = dt.datetime.now(KST).date()
AY = int(os.environ.get("SCHOOL_AY") or (TODAY.year if TODAY.month >= 3 else TODAY.year - 1))
REFRESH_DAYS = int(os.environ.get("REFRESH_DAYS", "7") or 7)
DIR = os.path.join(C.ROOT, "data", "school")
OUT = os.path.join(DIR, f"vac_{AY}.json")

OFFICES = ["B10", "C10", "D10", "E10", "F10", "G10", "H10", "I10", "J10", "K10",
           "M10", "N10", "P10", "Q10", "R10", "S10", "T10"]
OFFICE_SIDO = {"B10": "11", "C10": "26", "D10": "27", "E10": "28", "F10": "12", "G10": "30", "H10": "31", "I10": "36",
               "J10": "41", "K10": "51", "M10": "43", "N10": "44", "P10": "52", "Q10": "12", "R10": "47", "S10": "48", "T10": "50"}
KINDS = {"초등학교": "e", "중학교": "m", "고등학교": "h"}
# 주소 첫 낱말 -> 지금 시도 코드
SIDO_BY_NAME = [("서울", "11"), ("부산", "26"), ("대구", "27"), ("인천", "28"), ("광주", "12"),
                ("대전", "30"), ("울산", "31"), ("세종", "36"), ("경기", "41"), ("충청북", "43"),
                ("충북", "43"), ("충청남", "44"), ("충남", "44"), ("전라남", "12"), ("전남", "12"),
                ("전라북", "52"), ("전북", "52"), ("경상북", "47"), ("경북", "47"), ("경상남", "48"),
                ("경남", "48"), ("제주", "50"), ("강원", "51")]


# 행정동 이름과 다른 법정동(주소 괄호 안 이름) -> 구 (구가 새로 생긴 부천시·화성시)
LEGAL = {
    "41192": "원미 심곡 춘의 도당 약대 소사 중 상",
    "41194": "소사본 심곡본 범박 괴안 송내 옥길 계수",
    "41196": "오정 여월 작 원종 고강 대장 삼정 내",
    "41597": "반송 석우 능 오산 청계 영천 중 신 목 산척 장지 송 방교 금곡 여울",
    "41595": "진안 병점 기산 반월 안녕 송산",
    "41593": "기안 배양 황계",
}
LEGAL_BY = {}
for _c, _ns in LEGAL.items():
    for _n in _ns.split():
        LEGAL_BY.setdefault(_c[:4], {})[_n + "동"] = _c


class NeisError(Exception):
    pass


def call(svc, **p):
    q = {"KEY": KEY, "Type": "json", "pSize": "1000", **p}
    url = BASE + svc + "?" + urllib.parse.urlencode(q)
    last = None
    for i in range(3):
        if C.over():
            raise NeisError("시간 제한")
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:  # 연결 끊김, 시간 초과 등
            last = str(e)
            time.sleep(5 * (i + 1))
            continue
        if svc in d:
            head = d[svc][0]["head"]
            return int(head[0]["list_total_count"]), d[svc][1]["row"]
        res = d.get("RESULT") or {}
        if res.get("CODE") == "INFO-200":  # 해당 자료 없음
            return 0, []
        raise NeisError(f"{res.get('CODE')} {res.get('MESSAGE')}")
    raise NeisError(f"재시도 실패: {last}")


def call_all(svc, **p):
    rows, page = [], 1
    while True:
        total, items = call(svc, pIndex=str(page), **p)
        rows += items
        if not items or len(rows) >= total:
            return rows
        page += 1


def stem(n):
    m = re.match(r"^(.*?)(제?\d+)?([읍면동가리])$", n)
    return m.group(1) if m else n


def make_locator():
    """주소 -> 지도 시군구 코드"""
    g, by_code, by_name = C.load_geo()
    dongs = {}
    for f in os.listdir(os.path.join(C.ROOT, "data", "dong")):
        if f.startswith("geo_"):
            for d in json.load(open(os.path.join(C.ROOT, "data", "dong", f), encoding="utf-8"))["dongs"]:
                dongs.setdefault(d["sgg"], []).append(d["name"])

    def locate(addr, detail):
        t = (addr or "").split()
        if len(t) < 2:
            return None
        sd = next((c for k, c in SIDO_BY_NAME if t[0].startswith(k)), None)
        if not sd:  # 시도 없이 '평택시 ...'로 시작하는 주소
            hit = [c for (s, n), c in by_name.items() if n == t[0]]
            return hit[0] if len(hit) == 1 else None
        if sd == "36":
            return "36110"
        for name in ([f"{t[1]} {t[2]}"] if len(t) > 2 else []) + [t[1]]:
            if (sd, name) in by_name:
                return by_name[(sd, name)]
        # 구가 새로 생겼거나 개편된 곳(화성시, 인천 중구·동구·서구):
        # 주소 끝 괄호 안 동 이름(예: '(운서동)')이나 주소의 읍면 이름으로 그 동이 있는 구를 찾음
        cands = [c for (s, n), c in by_name.items() if s == sd and (n.startswith(t[1] + " ") or sd == "28")]
        hint = re.findall(r"\(([^)]+)\)", detail or "")
        names = [x.strip() for h in hint for x in h.split(",")] + [x for x in t[2:4] if x[-1:] in "읍면동"]
        sub = LEGAL_BY.get(sd + ("19" if t[1] == "부천시" else "59" if t[1] == "화성시" else "--"), {})
        for nm in names:
            if nm in sub:
                return sub[nm]
        if t[1] == "화성시" and len(t) > 2 and t[2].startswith("동탄"):  # 동탄대로, 동탄순환대로 ...
            return "41597"
        for nm in names:
            st = stem(nm)
            for same in (lambda d: stem(d) == st or d == nm, lambda d: len(st) >= 2 and st in d):
                hit = [c for c in cands if any(same(d) for d in dongs.get(c, []))]
                if len(hit) == 1:
                    return hit[0]
        return None

    return locate


def window(key, ay):
    """방학이 들 수 있는 기간: 여름 6~9월, 겨울 12월~다음 해 2월"""
    return (f"{ay}0601", f"{ay}0930") if key == "s" else (f"{ay}1201", f"{ay + 1}0228")


def to_date(d):
    return dt.datetime.strptime(d, "%Y%m%d").date()


def split_runs(days, off):
    """방학 날짜들을 구간으로 나눔. 사이에 '학교 가는 날'(주말·휴업일이 아닌 평일)이 2일 이상 있으면 나눔
    (예: 1/1~2/5 겨울방학, 2/6~2/14 등교, 2/15~2/28 봄방학 -> 두 구간)"""
    runs = []
    for d in days:
        if runs:
            a, b = to_date(runs[-1][1]), to_date(d)
            school = sum(1 for k in range(1, (b - a).days)
                         if (a + dt.timedelta(days=k)).weekday() < 5
                         and (a + dt.timedelta(days=k)).strftime("%Y%m%d") not in off)
            if school < 2:
                runs[-1][1] = d
                continue
        runs.append([d, d])
    return runs


VER = 3  # 방학 기간을 정하는 방식이 바뀌면 올림 (3: 중간에 등교하는 방학을 구간으로 나눔)


def valid(s):
    """예전 방식으로 받은 학교는 다시 받음"""
    return s.get("v") == VER


def periods(events, ay):
    """학사일정 -> {'s': [시작, 끝], 'sp': [[시작, 끝], ...], 'w': ..., 'wp': ...} (날짜는 'YYYYMMDD')
    s·w는 첫 구간 시작 ~ 마지막 구간 끝. sp·wp는 중간에 등교하는 날이 있어 구간이 둘 이상일 때만 넣음"""
    out = {}
    # 주말 말고도 학교에 안 가는 날(공휴일·재량휴업일 등)
    off = {e["AA_YMD"] for e in events if (e.get("SBTR_DD_SC_NM") or "") == "휴업일"}
    words = {"s": ("여름방학",), "w": ("겨울방학", "봄방학", "학년말방학")}
    for key, word in (("s", "여름"), ("w", "겨울")):
        lo, hi = window(key, ay)
        days = sorted({e["AA_YMD"] for e in events
                       if lo <= e["AA_YMD"] <= hi
                       and any(w in e["EVENT_NM"].replace(" ", "") for w in words[key])
                       and "방학식" not in e["EVENT_NM"]})
        parts = split_runs(days, off)
        if len(parts) > 1:  # 하루이틀짜리 조각(잘못 적힌 일정)은 버림
            parts = [p for p in parts if days_between(p[0], p[1]) >= 2] or parts[:1]
        if not parts:
            # 날마다 적지 않은 학교: 방학식 다음 날 ~ 개학식 전날
            cer = sorted(e["AA_YMD"] for e in events if word + "방학식" in e["EVENT_NM"].replace(" ", ""))
            if cer:
                d0 = to_date(cer[0])
                op = sorted(e["AA_YMD"] for e in events if "개학" in e["EVENT_NM"] and e["AA_YMD"] > cer[0])
                if op:
                    d1 = to_date(op[0])
                    if 3 <= (d1 - d0).days <= 80:
                        parts = [[(d0 + dt.timedelta(days=1)).strftime("%Y%m%d"),
                                  (d1 - dt.timedelta(days=1)).strftime("%Y%m%d")]]
        if len(parts) == 1 and days_between(*parts[0]) < 10:
            # 첫날만 적은 학교: 개학(식) 전날까지로 늘림
            start = parts[0][0]
            op = sorted(e["AA_YMD"] for e in events if "개학" in e["EVENT_NM"] and e["AA_YMD"] > start)
            if op and 10 <= days_between(start, op[0]) <= 80:
                parts[0][1] = (to_date(op[0]) - dt.timedelta(days=1)).strftime("%Y%m%d")
        if parts:
            out[key] = [parts[0][0], parts[-1][1]]
            if len(parts) > 1:
                out[key + "p"] = parts
    return out


def days_between(a, b):
    return (dt.datetime.strptime(b, "%Y%m%d") - dt.datetime.strptime(a, "%Y%m%d")).days


def main():
    if not KEY:
        print("NEIS_KEY가 없어요.", file=sys.stderr)
        return 1
    os.makedirs(DIR, exist_ok=True)
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    prev = {s["code"]: s for s in old.get("schools", [])}

    # 1) 학교 목록
    locate = make_locator()
    schools, errors = {}, []
    for of in OFFICES:
        for kind, k in KINDS.items():
            try:
                rows = call_all("schoolInfo", ATPT_OFCDC_SC_CODE=of, SCHUL_KND_SC_NM=kind)
            except NeisError as e:
                errors.append(f"{of} {kind} 학교 목록: {e}")
                print("  !", errors[-1], flush=True)
                rows = []
                if len(errors) >= 3 and not schools:  # 처음부터 계속 실패: 나이스가 멈춘 것 -> 빨리 끝내고 다음에 다시
                    print("  ! 나이스 API가 응답하지 않아 중단 (예전 자료는 그대로 둠)", flush=True)
                    return 2
            for r in rows:
                code = r["SD_SCHUL_CODE"]
                p = prev.get(code, {})
                schools[code] = {
                    "code": code, "office": of, "name": r["SCHUL_NM"], "kind": k,
                    "sgg": locate(r.get("ORG_RDNMA"), r.get("ORG_RDNDA")),
                    "addr": " ".join((r.get("ORG_RDNMA") or "").split()[:3]),
                    "s": p.get("s"), "w": p.get("w"), "sp": p.get("sp"), "wp": p.get("wp"),
                    "fetched": p.get("fetched"), "v": p.get("v"),
                }
    if errors and not schools:
        return 2
    # 목록을 못 받은 교육청의 학교는 예전 자료를 그대로 둠
    for code, p in prev.items():
        if code not in schools and any(e.startswith(p.get("office", "?")) for e in errors):
            schools[code] = p
    # 주소로 못 정한 학교: 학교알리미 학생 수 자료(students_*.json)에 같은 이름·학교급이 하나뿐이면 그 시군구로
    sf = sorted(f for f in os.listdir(DIR) if f.startswith("students_"))
    if sf:
        by_nm = {}
        for x in json.load(open(os.path.join(DIR, sf[-1]), encoding="utf-8"))["schools"]:
            if x.get("sgg"):
                by_nm.setdefault((x["kind"], x["name"]), set()).add(x["sgg"])
        for s in schools.values():
            hit = {c for c in by_nm.get((s["kind"], s["name"]), set()) if c[:2] == OFFICE_SIDO.get(s["office"])}
            if not s["sgg"] and len(hit) == 1:
                s["sgg"] = next(iter(hit))
    nolook = [s for s in schools.values() if not s["sgg"]]
    print(f"학교 {len(schools)}곳 (초 {sum(s['kind'] == 'e' for s in schools.values())}, "
          f"중 {sum(s['kind'] == 'm' for s in schools.values())}, 고 {sum(s['kind'] == 'h' for s in schools.values())}), 시군구를 못 정한 곳 {len(nolook)}곳",
          [s["addr"] for s in nolook[:15]])

    # 2) 학사일정: 안 받았거나 오래된 학교부터
    cutoff = (TODAY - dt.timedelta(days=REFRESH_DAYS)).isoformat()
    todo = sorted((s for s in schools.values() if not s["fetched"] or s["fetched"] < cutoff or not valid(s)),
                  key=lambda s: s["fetched"] or "")
    print(f"학사일정 받을 학교: {len(todo)}곳 ({AY}학년도)", flush=True)
    done, fails, stop = 0, 0, None
    for s in todo:
        if C.over():
            stop = "시간 제한으로 중단 (남은 학교는 다음 실행에서 받음)"
            break
        if fails >= 5:
            stop = "API가 응답하지 않아 중단"
            break
        try:
            ev = call_all("SchoolSchedule", ATPT_OFCDC_SC_CODE=s["office"], SD_SCHUL_CODE=s["code"],
                          AA_FROM_YMD=f"{AY}0301", AA_TO_YMD=f"{AY + 1}0228")
        except NeisError as e:
            fails += 1
            errors.append(f"{s['name']}: {e}")
            print("  !", errors[-1], flush=True)
            if str(e).startswith("시간 제한"):
                stop = "시간 제한으로 중단 (남은 학교는 다음 실행에서 받음)"
                break
            continue
        fails = 0
        p = periods(ev, AY)
        s["s"], s["w"], s["sp"], s["wp"] = p.get("s"), p.get("w"), p.get("sp"), p.get("wp")
        s["fetched"], s["v"] = TODAY.isoformat(), VER
        done += 1
        if done % 500 == 0:
            print(f"  {done}곳 받음", flush=True)
    if stop:
        print("  !", stop)

    lst = sorted(schools.values(), key=lambda s: (s["sgg"] or "", s["kind"], s["name"]))
    lst = [{k: v for k, v in s.items() if v is not None or k not in ("sp", "wp")} for s in lst]
    have = [s for s in lst if s["fetched"]]
    out = {
        "updated_at": dt.datetime.now(KST).isoformat(timespec="minutes"),
        "source": "나이스 교육정보 개방 포털 (학교기본정보, 학사일정)",
        "ay": AY,
        "counts": {
            "schools": len(lst), "fetched": len(have),
            "summer": sum(1 for s in have if s["s"]), "winter": sum(1 for s in have if s["w"]),
            "split": sum(1 for s in have if s.get("sp") or s.get("wp")),
        },
        "schools": lst,
    }
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(text)
    print(f"저장: {OUT} ({len(text) // 1024} KB)", out["counts"])
    years = sorted(int(f[4:8]) for f in os.listdir(DIR) if re.match(r"vac_\d{4}\.json$", f))
    ip = os.path.join(DIR, "index.json")
    idx = json.load(open(ip, encoding="utf-8")) if os.path.exists(ip) else {}  # 학생 수(students) 등 다른 항목은 그대로
    idx.update({"latest": max(years), "years": years})
    json.dump(idx, open(ip, "w", encoding="utf-8"))
    left = len(lst) - sum(1 for s in lst if s["fetched"] and s["fetched"] >= cutoff)
    print(f"남은 학교: {left}곳")
    if left and done:
        return 3
    return 2 if errors and not done else 0


if __name__ == "__main__":
    sys.exit(main())
