"""학교알리미 '학교 현황'(학년별·학급별 학생수) CSV -> data/school/students_{연도}.json

학교알리미는 해외 접속을 막아서 수집 서버(깃허브)에서 API로 받을 수 없음.
1년에 한 번(4월 1일 기준, 5월쯤 공시) 학교알리미에서 내려받은 CSV를
data/school/raw/{연도}_{e|m|h}.csv 로 올리면 이 스크립트가 지도용 파일을 만듦.
  e: 초등학교, m: 중학교, h: 고등학교
"""
import csv, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C

DIR = os.path.join(C.ROOT, "data", "school")
SIDO = [("서울", "11"), ("부산", "26"), ("대구", "27"), ("인천", "28"), ("광주", "12"), ("전남광주", "12"),
        ("대전", "30"), ("울산", "31"), ("세종", "36"), ("경기", "41"), ("충청북", "43"), ("충북", "43"),
        ("충청남", "44"), ("충남", "44"), ("전라남", "12"), ("전남", "12"), ("전북", "52"), ("전라북", "52"),
        ("경상북", "47"), ("경북", "47"), ("경상남", "48"), ("경남", "48"), ("제주", "50"), ("강원", "51")]
KIND = {"02": "e", "03": "m", "04": "h"}


def num(v):
    m = re.match(r"\s*([\d.]+)", v or "")
    return float(m.group(1)) if m else None


def main():
    g, by_code, by_name = C.load_geo()
    # 나이스 학교 목록(방학 자료)으로 빈 지역 칸을 학교 이름으로 채움
    neis = {}
    vac = sorted(glob.glob(os.path.join(DIR, "vac_*.json")))
    if vac:
        for s in json.load(open(vac[-1], encoding="utf-8"))["schools"]:
            if s.get("sgg"):
                neis.setdefault((s["kind"], s["name"]), set()).add(s["sgg"])

    def sgg_of(region, kind, name):
        t = (region or "").split()
        if t:
            sd = next((c for k, c in sorted(SIDO, key=lambda x: -len(x[0])) if t[0].startswith(k)), None)
            if sd == "36":
                return "36110"
            if sd and (sd, " ".join(t[1:])) in by_name:
                return by_name[(sd, " ".join(t[1:]))]
        hit = neis.get((kind, name), set())
        return next(iter(hit)) if len(hit) == 1 else None

    years = {}
    for f in sorted(glob.glob(os.path.join(DIR, "raw", "*_*.csv"))):
        y, k = re.match(r"(\d{4})_([emh])\.csv$", os.path.basename(f)).groups()
        rows = list(csv.DictReader(open(f, encoding="utf-8-sig")))
        out, miss = years.setdefault(y, ([], [])), 0
        for r in rows:
            kind = KIND.get(r.get("학교급코드", "").zfill(2), k)
            if r.get("제외여부") == "Y":
                continue
            grades = [int(num(r[c]) or 0) for c in r if re.fullmatch(r"\d학년", c or "")]
            sgg = sgg_of(r.get("지역"), kind, r["학교명"])
            if not sgg:
                miss += 1
            out[0].append({"name": r["학교명"], "kind": kind, "sgg": sgg, "est": r.get("설립구분"),
                           "cls": int(num(r.get("학급수(계)")) or 0), "stu": int(num(r.get("학생수(계)")) or 0),
                           "grade_cls": grades, "spc": int(num(r.get("특수학급")) or 0)})
        print(f"{os.path.basename(f)}: 학교 {len(rows)}곳, 시군구 못 정한 곳 {miss}곳")
    idx = []
    for y, (lst, _) in years.items():
        lst.sort(key=lambda s: (s["sgg"] or "", s["kind"], s["name"]))
        p = os.path.join(DIR, f"students_{y}.json")
        json.dump({"year": int(y), "basis": f"{y}년 4월 1일 기준 학교알리미 공시", "kinds": sorted({s["kind"] for s in lst}),
                   "schools": lst}, open(p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        idx.append(int(y))
        print("저장:", p, len(lst), "곳")
    ip = os.path.join(DIR, "index.json")
    o = json.load(open(ip, encoding="utf-8")) if os.path.exists(ip) else {}
    o["students"] = sorted(idx)
    json.dump(o, open(ip, "w", encoding="utf-8"))


if __name__ == "__main__":
    main()
