"""행정동 경계(mapshaper 결과, EPSG:5179)를 시도별 SVG 경로 파일(data/dong/geo_{시도}.json)로 변환.

사용: python3 scripts/build_dong_geo.py dong.json sggline.json sgg.json
  dong.json    : mapshaper HangJeongDong_ver20261001.geojson -proj EPSG:5179
                 -each 'area=Math.round(this.area/1e4)/100' -simplify interval=30 keep-shapes
                 -filter-islands min-area=20000 -clean -o format=geojson precision=1
  sggline.json : mapshaper dong.json -dissolve sgg -o format=geojson precision=1
  sgg.json     : build_geo.py에 쓴 시군구 파일 (지도 좌표의 기준점을 맞추려고 씀)
좌표 단위는 25m (지도 geo.json의 250m 단위에 scale(0.1)로 겹쳐 그림)
"""
import json, os, sys

UNIT = 25.0


def rings(geom):
    if geom["type"] == "Polygon":
        return geom["coordinates"]
    return [r for poly in geom["coordinates"] for r in poly]


def main(dong_path, line_path, sgg_path):
    sgg = json.load(open(sgg_path))["features"]
    xs = [p[0] for f in sgg for r in rings(f["geometry"]) for p in r]
    ys = [p[1] for f in sgg for r in rings(f["geometry"]) for p in r]
    x0, y1 = min(xs), max(ys)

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

    dongs = json.load(open(dong_path))["features"]
    lines = json.load(open(line_path))["features"]
    by_sido = {}
    for f in sorted(dongs, key=lambda f: f["properties"]["adm_cd2"]):
        p = f["properties"]
        by_sido.setdefault(p["sido"], {"dongs": [], "sgg": []})["dongs"].append({
            "code": p["adm_cd2"], "name": p["adm_nm"].split(" ")[-1], "sgg": p["sgg"],
            "area": p["area"], "d": path(f["geometry"]),
        })
    for f in lines:
        sd = f["properties"]["sgg"][:2]
        by_sido[sd]["sgg"].append({"code": f["properties"]["sgg"], "d": path(f["geometry"])})
    os.makedirs("data/dong", exist_ok=True)
    total = 0
    for sd, v in sorted(by_sido.items()):
        out = {"boundary_version": "2026-10-01", "unit": UNIT, **v}
        text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        open(f"data/dong/geo_{sd}.json", "w").write(text)
        total += len(text)
        print(sd, len(v["dongs"]), "동", len(text) // 1024, "KB")
    print("합계", total // 1024, "KB")


if __name__ == "__main__":
    main(*sys.argv[1:4])
