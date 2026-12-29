"""mapshaper 결과(EPSG:5179 GeoJSON)를 대시보드용 SVG 경로 파일(data/geo.json)로 변환.

사용: python3 scripts/build_geo.py sgg.json sido.json
경계 원본: vuski/admdongkor (통계청 SGIS 행정동 경계, 공공누리 제1유형) ver20261001
"""
import json, re, sys

UNIT = 250.0  # 1 단위 = 250m

def disp_name(sggnm):
    # 수원시장안구 -> 수원시 장안구
    m = re.match(r"^(.+?시)(.+구)$", sggnm)
    return f"{m.group(1)} {m.group(2)}" if m and not sggnm.endswith("특별시") else sggnm

def rings(geom):
    if geom["type"] == "Polygon":
        return geom["coordinates"]
    return [r for poly in geom["coordinates"] for r in poly]

def main(sgg_path, sido_path):
    sgg = json.load(open(sgg_path))["features"]
    sido = json.load(open(sido_path))["features"]
    xs = [p[0] for f in sgg for r in rings(f["geometry"]) for p in r]
    ys = [p[1] for f in sgg for r in rings(f["geometry"]) for p in r]
    x0, y1 = min(xs), max(ys)
    W = round((max(xs) - x0) / UNIT) + 1
    H = round((y1 - min(ys)) / UNIT) + 1

    def path(geom):
        out = []
        for r in rings(geom):
            pts, last = [], None
            for x, y in r:
                q = (round((x - x0) / UNIT), round((y1 - y) / UNIT))
                if q != last:
                    pts.append(q); last = q
            if len(pts) < 4:
                continue
            s = f"M{pts[0][0]} {pts[0][1]}"
            px, py = pts[0]
            for x, y in pts[1:-1]:
                s += f"l{x-px} {y-py}"; px, py = x, y
            out.append(s + "z")
        return "".join(out)

    regions = []
    for f in sorted(sgg, key=lambda f: f["properties"]["sgg"]):
        p = f["properties"]
        regions.append({
            "code": p["sgg"], "name": disp_name(p["sggnm"]), "sido": p["sido"],
            "sidonm": p["sidonm"], "area": p["area"], "d": path(f["geometry"]),
        })
    sidos = [{"code": f["properties"]["sido"], "name": f["properties"]["sidonm"],
              "d": path(f["geometry"])} for f in sorted(sido, key=lambda f: f["properties"]["sido"])]
    out = {
        "boundary_version": "2026-10-01",
        "source": "통계청 SGIS 행정동 경계(공공누리 제1유형) · 가공 vuski/admdongkor",
        "width": W, "height": H, "regions": regions, "sido": sidos,
    }
    json.dump(out, open("data/geo.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print(len(regions), "regions", len(sidos), "sido", W, "x", H)

if __name__ == "__main__":
    main(*sys.argv[1:3])
