"""학교알리미 OpenAPI 접속 확인용 (키 값은 출력하지 않음)"""
import os, subprocess, urllib.parse
KEY = os.environ.get("SCHOOLINFO_KEY", "").strip()
print("key length", len(KEY))
def curl(url, extra=()):
    r = subprocess.run(["curl", "-sS", "-m", "20", "-o", "/tmp/b", "-w", "%{http_code} %{remote_ip} %{content_type}", *extra, url],
                       capture_output=True, text=True)
    body = open("/tmp/b", "rb").read() if os.path.exists("/tmp/b") else b""
    txt = body.decode("utf-8", "replace")
    if KEY:
        txt = txt.replace(KEY, "***")
    print(">>", url.replace(KEY, "***") if KEY else url, "|", r.stdout, r.stderr.strip()[:150])
    print("   body:", " ".join(txt.split())[:700])
UA = ["-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
      "-H", "Accept: text/html,application/json,*/*", "-H", "Accept-Language: ko-KR,ko;q=0.9"]
curl("https://www.schoolinfo.go.kr/")
curl("https://www.schoolinfo.go.kr/", UA)
curl("https://www.schoolinfo.go.kr/ng/go/pnnggo_a01_l0.do", UA)
for code in ["0", "09", "62"]:
    q = urllib.parse.urlencode({"apiKey": KEY, "apiType": code, "sidoCode": "47", "sggCode": "47130", "schulKndCode": "02"})
    curl("http://www.schoolinfo.go.kr/openApi.do?" + q, UA)
    curl("https://www.schoolinfo.go.kr/openApi.do?" + q, UA)
curl("https://ipinfo.io/country")
