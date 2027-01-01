"""공공데이터포털 표준데이터 내려받기 경로 확인용"""
import re, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
        return r.read().decode("utf-8", "replace")
js = get("https://www.data.go.kr/js/biz/mvc/std/std-download-manager.js")
print("JS", len(js))
for m in re.finditer(r"url\s*[:=]\s*['\"][^'\"]+['\"]|['\"]/[a-zA-Z/]+\.do['\"]|location\.href[^;]+;", js):
    print("  ", js[max(0, m.start()-80):m.end()+80].replace("\n", " ")[:300])
t = get("https://www.data.go.kr/data/15021148/standard.do")
for k in ["stdCsvDownloadBtn", "atchFileId", "uddi:67310bcf"]:
    for m in list(re.finditer(k, t))[:3]:
        print("CTX", k, "|", t[max(0, m.start()-300):m.end()+300].replace("\n", " ")[:600])
