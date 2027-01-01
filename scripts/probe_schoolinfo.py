"""학교알리미 OpenAPI 모양 확인용 (키 값은 출력하지 않음)"""
import json, os, re, urllib.request, urllib.parse, html

NAMES = ["SCHOOLINFO_KEY", "SCHOOL_INFO_KEY", "SCHOOLINFO_API_KEY", "SCHOOL_ALIMI_KEY", "ALIMI_KEY", "SCHOOLINFO",
         "SCHOOL_KEY", "SCHOOLALIMI_KEY", "SCHOOLINFO_API", "ALIMI_API_KEY"]
for n in NAMES:
    print("secret", n, "length", len(os.environ.get(n, "").strip()))
KEY = next((os.environ[n].strip() for n in NAMES if os.environ.get(n, "").strip()), "")
UA = {"User-Agent": "Mozilla/5.0"}


def get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


# 1) API 목록 페이지에서 apiType 설명 찾기
for page in ["http://www.schoolinfo.go.kr/ng/go/pnnggo_a01_l0.do", "https://www.schoolinfo.go.kr/ng/go/pnnggo_a01_l0.do"]:
    try:
        t = get(page, 20)
        txt = html.unescape(re.sub(r"<[^>]+>", " ", t))
        txt = re.sub(r"\s+", " ", txt)
        for m in re.finditer(r"apiType", txt):
            print("CTX:", txt[max(0, m.start() - 300): m.start() + 600])
        for m in re.finditer(r"학생수|학급", txt):
            print("STU:", txt[max(0, m.start() - 120): m.start() + 200])
        links = set(re.findall(r'href="([^"]+\.(?:pdf|xlsx?|hwp|zip)[^"]*)"', t))
        links |= set(re.findall(r"(/[^\"' ]*(?:fileDown|download)[^\"' ]*)", t))
        print("LINKS:", list(links)[:20])
    except Exception as e:
        print("page error", e)

# 2) apiType 값을 차례로 시험 (경주시 초등학교)
base = "https://www.schoolinfo.go.kr/openApi.do"
for scheme in ("http", "https"):
    errs = 0
    for code in ["0", "1"] + [f"{i:02d}" for i in range(0, 100)]:
        if errs >= 4:
            print("too many errors, stop")
            break
        q = {"apiKey": KEY, "apiType": code, "sidoCode": "47", "sggCode": "47130", "schulKndCode": "02"}
        url = base.replace("https", scheme) + "?" + urllib.parse.urlencode(q)
        try:
            t = get(url, 15)
            errs = 0
        except Exception as e:
            print(scheme, code, "ERR", str(e)[:80])
            errs += 1
            continue
        try:
            d = json.loads(t)
        except Exception:
            print(scheme, code, "NOTJSON", t[:150].replace(KEY, "***"))
            continue
        lst = d.get("list") if isinstance(d, dict) else None
        head = {k: v for k, v in d.items() if k != "list"} if isinstance(d, dict) else None
        if lst:
            print(scheme, code, "ROWS", len(lst), "HEAD", head, "ROW0", json.dumps(lst[0], ensure_ascii=False)[:900])
        else:
            print(scheme, code, "EMPTY", json.dumps(head, ensure_ascii=False)[:200])
    break
