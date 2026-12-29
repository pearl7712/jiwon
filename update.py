"""공공데이터포털 '대한민국 공공서비스(혜택) 정보'를 받아 시·도별 파일로 나눕니다.
인증키는 GitHub Secret DATA_GO_KR_KEY에서만 읽으며, 화면이나 파일에 남기지 않습니다."""
import collections, datetime, json, os, pathlib, re, shutil, sys, time
import urllib.error, urllib.parse, urllib.request

BASE = os.environ.get("API_BASE", "https://api.odcloud.kr/api/gov24/v3/serviceList")
KEY = "".join(os.environ.get("DATA_GO_KR_KEY", "").split())
if "%" in KEY:  # Encoding 키가 저장된 경우 원래 키로 되돌림
    KEY = urllib.parse.unquote(KEY)
HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "site"
PER = 500


def stop(msg):
    print("::error::" + msg)
    sys.exit(1)


def get(page):
    q = urllib.parse.urlencode({"page": page, "perPage": PER, "returnType": "JSON", "serviceKey": KEY})
    why = ""
    for n in range(4):
        try:
            with urllib.request.urlopen(BASE + "?" + q, timeout=90) as r:
                d = json.loads(r.read().decode("utf-8"))
            if isinstance(d.get("data"), list):
                return d
            why = "예상과 다른 응답 형식"
        except urllib.error.HTTPError as e:
            why = f"응답 코드 {e.code}"
            if e.code in (400, 401, 403):
                stop(f"인증키가 거절되었습니다({why}). 승인 직후라면 1~2시간 뒤 다시 실행하고, 계속되면 인증키를 다시 저장하세요.")
        except Exception as e:
            why = type(e).__name__  # 주소에 키가 들어 있으므로 오류 원문은 출력하지 않음
        time.sleep(5 * (n + 1))
    stop(f"{page}쪽을 받지 못했습니다({why}). 잠시 뒤 다시 실행하세요.")


FULL = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "대전광역시": "대전",
        "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원", "강원도": "강원",
        "충청북도": "충북", "충청남도": "충남", "전북특별자치도": "전북", "전라북도": "전북",
        "전남광주통합특별시": "전남광주", "광주광역시": "전남광주", "전라남도": "전남광주",
        "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주"}
OLD = {("인천", "중구"): ["제물포구", "영종구"], ("인천", "동구"): ["제물포구"],
       ("인천", "서구"): ["서해구", "검단구"], ("인천", "남구"): ["미추홀구"]}


def regions():
    m = re.search(r"^const R=(\{.*?\});$", (HERE / "index.html").read_text("utf-8"), re.M)
    return {k: v.split() for k, v in json.loads(m[1]).items()}


R = regions()


def place(org, kind):
    """(시·도, [시·군·구]) / 전국이면 ('전국', []) / 알 수 없으면 None"""
    org = " ".join(org.split())
    for full, s in FULL.items():
        if org.startswith(full):
            rest = org[len(full):].strip()
            if s == "경북" and rest.startswith("군위군"):
                return "대구", ["군위군"]
            for g in R[s]:
                if rest.startswith(g):
                    return s, [g]
            for (a, b), new in OLD.items():
                if a == s and rest.startswith(b):
                    return s, new
            return s, []
    if "중앙" in kind or kind == "공공기관":
        return "전국", []
    hit = [(s, g) for s in R for g in R[s] if len(g) > 2 and org.startswith(g)]
    if len(hit) == 1:
        return hit[0][0], [hit[0][1]]
    for s in R:
        if s != "전남광주" and org.startswith(s):
            return s, []
    if org.startswith(("전남", "광주교통", "광주도시")):
        return "전남광주", []
    return None


def cut(v, n):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    return v if len(v) <= n else v[: n - 1].rstrip() + "…"


def main():
    if not KEY:
        stop("DATA_GO_KR_KEY가 비어 있습니다. Settings > Secrets and variables > Actions에서 저장하세요.")
    first = get(1)
    total, rows, page = int(first.get("totalCount") or 0), first["data"], 1
    while len(rows) < total and page < 200:
        page += 1
        more = get(page)["data"]
        if not more:
            break
        rows += more
    rows = list({r.get("서비스ID"): r for r in rows}.values())
    if len(rows) < 1000 or len(rows) < total * 0.95:
        stop(f"받은 자료가 너무 적어({len(rows)}/{total}건) 기존 사이트를 그대로 둡니다.")
    files, lost = collections.defaultdict(list), collections.Counter()
    for r in rows:
        org, kind = cut(r.get("소관기관명"), 60), cut(r.get("소관기관유형"), 30)
        p = place(org, kind)
        if not p:
            lost[f"{org} ({kind})"] += 1
            continue
        url = str(r.get("상세조회URL") or "").strip()
        files[p[0]].append({
            "i": cut(r.get("서비스ID"), 40), "n": cut(r.get("서비스명"), 90), "p": cut(r.get("서비스목적요약"), 140),
            "w": cut(r.get("지원대상"), 170), "a": cut(r.get("지원내용"), 200), "h": cut(r.get("신청방법"), 90),
            "d": cut(r.get("신청기한"), 90), "t": cut(r.get("전화문의"), 60), "f": cut(r.get("서비스분야"), 20),
            "k": cut(r.get("지원유형"), 30), "u": cut(r.get("사용자구분"), 40), "o": org, "g": p[1],
            "m": re.sub(r"\D", "", str(r.get("수정일시") or ""))[:8],
            "l": url if re.match(r"https?://(www\.)?gov\.kr/", url) else ""})
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "data").mkdir(parents=True)
    shutil.copy(HERE / "index.html", OUT / "index.html")
    names = ["전국", *R]
    for n, s in enumerate(names):
        v = sorted(files[s], key=lambda x: x["m"], reverse=True)
        (OUT / "data" / f"{n}.json").write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")), "utf-8")
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    meta = {"date": f"{now.year}년 {now.month}월 {now.day}일", "total": sum(map(len, files.values())),
            "files": {s: n for n, s in enumerate(names)}}
    (OUT / "data" / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    (HERE / "last-update.txt").write_text(f"{now:%Y-%m-%d %H:%M} 지원금 {meta['total']}건\n", "utf-8")
    text = [f"## 갱신 성공: {meta['total']}건", ""] + [f"- {s}: {len(files[s])}건" for s in names]
    text += ["", f"지역을 알 수 없어 뺀 자료: {sum(lost.values())}건"] + [f"- {k}: {v}" for k, v in lost.most_common(40)]
    print("\n".join(text))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(text) + "\n")


if __name__ == "__main__":
    main()
