"""학교 위치 표준데이터 확인용 (키 값은 출력하지 않음)"""
import os, re, urllib.request, urllib.parse
KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return "ERR", str(e)
for base in ["https://api.data.go.kr/openapi/tn_pubr_public_elesch_mskul_lc_api", "http://api.data.go.kr/openapi/tn_pubr_public_elesch_mskul_lc_api"]:
    st, t = get(base + "?" + urllib.parse.urlencode({"serviceKey": KEY, "pageNo": 1, "numOfRows": 2, "type": "json"}))
    print(">>", base, st, " ".join(t.replace(KEY, "***").split())[:1200])
st, js = get("https://www.data.go.kr/js/biz/mvc/std/std-download-manager.js")
for m in re.finditer(r"\.do|\.json|href|ajax", js):
    print("JS", js[max(0, m.start()-120):m.end()+60].replace("\n", " ")[:220])
