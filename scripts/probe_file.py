"""학교 위치 표준데이터 내려받기 확인용"""
import json, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
      "Referer": "https://www.data.go.kr/data/15021148/standard.do", "X-Requested-With": "XMLHttpRequest"}
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return "ERR", str(e).encode()
for u in ["https://www.data.go.kr/download/columList.json?pk=15021148", "https://www.data.go.kr/download/standard.json?publicDataPk=15021148"]:
    st, b = get(u)
    t = b.decode("utf-8", "replace")
    print(">>", u, st, len(b), t[:1500].replace("\n", " "))
    try:
        d = json.loads(t)
        print("KEYS", list(d)[:20] if isinstance(d, dict) else type(d))
    except Exception as e:
        print("not json", e)
