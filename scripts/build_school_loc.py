"""전국초중등학교위치표준데이터(한국교육시설안전원) CSV -> data/school/loc.json

data/school/raw/location.csv (공공데이터포털에서 내려받은 파일, cp949 또는 utf-8)
위도·경도를 지도 좌표(EPSG:5179, 250m 단위, data/geo.json과 같은 원점)로 바꾸고
점이 들어 있는 시군구를 경계로 정함. 필요: pip install pyproj
"""
import csv, io, json, os, re, sys
from pyproj import Transformer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C

X0, Y1, UNIT = 746227.5, 2068555.0, 250.0  # build_geo.py 원점(원본 경계 서쪽·북쪽 끝)을 학교 주소 시군구와 가장 잘 맞게 보정
KIND = {"초등학교": "e", "중학교": "m", "고등학교": "h"}
DIR = os.path.join(C.ROOT, "data", "school")


def rings_of(d):
    out, x, y = [], 0, 0
    for c, a in re.findall(r"([Mlz])([^Mlz]*)", d):
        n = list(map(float, re.findall(r"-?\d*\.?\d+", a)))
        if c == "M":
            x, y = n[0], n[1]; ring = [(x, y)]; out.append(ring)
        elif c == "l":
            for i in range(0, len(n), 2):
                x += n[i]; y += n[i + 1]; ring.append((x, y))
    return out


def inside(px, py, ring):
    c = False
    for i in range(len(ring)):
        (x1, y1), (x2, y2) = ring[i], ring[i - 1]
        if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
            c = not c
    return c


def main():
    g, by_code, by_name = C.load_geo()
    regs = []
    for r in g["regions"]:
        rs = rings_of(r["d"])
        xs = [p[0] for q in rs for p in q]; ys = [p[1] for q in rs for p in q]
        regs.append((r["code"], rs, min(xs), max(xs), min(ys), max(ys)))
    raw = open(os.path.join(DIR, "raw", "location.csv"), "rb").read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")
    t = Transformer.from_crs(4326, 5179, always_xy=True)
    out, miss = [], 0
    for r in csv.DictReader(io.StringIO(text)):
        try:
            lat, lon = float(r["위도"]), float(r["경도"])
        except ValueError:
            miss += 1; continue
        X, Y = t.transform(lon, lat)
        px, py = (X - X0) / UNIT, (Y1 - Y) / UNIT
        hit = None
        for code, rs, a, b, c, d in regs:
            if a <= px <= b and c <= py <= d and sum(inside(px, py, q) for q in rs) % 2:
                hit = code; break
        if not hit:  # 바닷가 등 경계 밖: 가장 가까운 시군구 상자
            best = min(regs, key=lambda q: max(q[2] - px, 0, px - q[3]) ** 2 + max(q[4] - py, 0, py - q[5]) ** 2)
            if max(best[2] - px, 0, px - best[3]) + max(best[4] - py, 0, py - best[5]) < 8:
                hit = best[0]
        if not hit:
            miss += 1
        out.append({"name": r["학교명"], "kind": KIND.get(r["학교급구분"], "?"), "sgg": hit, "x": round(px, 1), "y": round(py, 1),
                    "est": r["설립형태"], "br": r["본교분교구분"] == "분교"})
    # 학생 수 자료(학교알리미)와 같은 학교로 이어 붙이기: 이름·학교급이 같고 시군구가 같으면, 아니면 전국에 하나뿐이면
    sf = sorted(f for f in os.listdir(DIR) if f.startswith("students_"))
    if sf:
        by = {}
        for i, x in enumerate(out):
            by.setdefault((x["kind"], x["name"]), []).append(i)
        linked = 0
        for st in json.load(open(os.path.join(DIR, sf[-1]), encoding="utf-8"))["schools"]:
            c = by.get((st["kind"], st["name"]), [])
            same = [i for i in c if out[i]["sgg"] == st["sgg"]]
            pick = same[0] if len(same) == 1 else c[0] if len(c) == 1 else None
            if pick is not None and st["sgg"]:
                out[pick]["sgg"] = st["sgg"]; out[pick]["stu"] = st["stu"]; linked += 1
        print("학생 수와 이어진 학교", linked)
    json.dump({"source": "한국교육시설안전원 전국초중등학교위치표준데이터", "schools": out}, open(os.path.join(DIR, "loc.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("학교", len(out), "시군구 못 정한 곳", miss)


if __name__ == "__main__":
    main()
