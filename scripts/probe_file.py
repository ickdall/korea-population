"""공공데이터포털 파일 데이터 내려받기 경로 확인용"""
import re, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
def get(u, n=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
            b = r.read(n) if n else r.read()
            return r.status, r.headers.get("Content-Type"), r.headers.get("Content-Disposition"), b
    except Exception as e:
        return "ERR", str(e)[:200], None, b""
for pk in ["15021148"]:
    for path in [f"https://www.data.go.kr/data/{pk}/standard.do", f"https://www.data.go.kr/data/{pk}/fileData.do"]:
        st, ct, cd, b = get(path)
        t = b.decode("utf-8", "replace")
        print(">>", path, st, ct, len(t))
        for m in sorted(set(re.findall(r"[^\s\"'<>]*(?:[Dd]ownload|atchFileId|fileDetailSn|uddi:)[^\s\"'<>]*", t)))[:40]:
            print("   ", m[:250])
        for m in re.findall(r"fn_fileDataDown\([^)]*\)|fileDown[A-Za-z]*\([^)]*\)|standardDown[A-Za-z]*\([^)]*\)", t)[:20]:
            print("   fn", m[:250])
