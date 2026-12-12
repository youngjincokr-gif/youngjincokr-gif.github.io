"""수원시 아파트 매매·전월세 실거래가를 국토교통부 API로 받아 대시보드(index.html)를 다시 만듭니다.

GitHub Actions에서 매일 실행됩니다. 직접 실행하려면:
    SERVICE_KEY=발급받은키 python scripts/update_data.py
"""
import json
import re
from collections import Counter
import os
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "template.html")
OUTPUT = os.path.join(ROOT, "index.html")

# 수원시 4개 구 (법정동코드 앞 5자리)
LAWD = {"장안구": "41111", "권선구": "41113", "팔달구": "41115", "영통구": "41117"}

# 매매는 '상세 자료' API를 먼저 쓰고, 권한이 없으면 일반 API로 넘어갑니다.
TRADE_URLS = [
    "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev",
    "https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade",
]
RENT_URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptRent/getRTMSDataSvcAptRent"
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
KST = timezone(timedelta(hours=9))


class ApiError(Exception):
    pass


def clean(key):
    key = (key or "").strip()
    # 'Encoding' 키를 넣어도 동작하도록 한 번 풀어 줍니다.
    return urllib.parse.unquote(key) if "%" in key else key


def service_keys():
    """매매용 키와 전월세용 키. 전월세 키를 따로 등록하지 않으면 매매 키를 같이 씁니다."""
    trade = clean(os.environ.get("SERVICE_KEY"))
    if not trade:
        sys.exit("SERVICE_KEY 환경변수가 비어 있습니다. GitHub 저장소 Settings → Secrets 에 MOLIT_SERVICE_KEY 를 등록하세요.")
    rent = clean(os.environ.get("RENT_SERVICE_KEY")) or trade
    return trade, rent


RETRY_CODES = {"01", "04", "05", "99"}   # 포털·기관 쪽 일시 오류: 기다렸다가 다시 시도
WAITS = [10, 30, 60, 120]


def get_page(url, key, lawd, ymd, page):
    """한 페이지를 받습니다. 일시 오류(04 등)는 최대 4번 기다렸다가 다시 시도합니다."""
    params = {"serviceKey": key, "LAWD_CD": lawd, "DEAL_YMD": ymd, "pageNo": page, "numOfRows": 1000}
    last = ""
    for wait in WAITS + [None]:
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=40)
            body = " ".join(r.text.split())
            root = ET.fromstring(r.content) if r.status_code == 200 else None
        except (requests.RequestException, ET.ParseError) as e:
            root, body, last = None, "", str(e)
        if root is not None:
            code = root.findtext(".//resultCode")
            if code is not None and code.strip() in ("000", "00"):
                return root
            reason = (code or root.findtext(".//returnReasonCode") or "").strip()
            last = f"코드 {reason}: {body[:300]}"
            if reason not in RETRY_CODES:
                raise ApiError(last)          # 키 오류(30) 등은 다시 해도 소용없음
        elif not last:
            last = f"HTTP {r.status_code}: {body[:300]}"
        if wait is None:
            break
        print(f"  ...{lawd} {ymd} 일시 오류, {wait}초 뒤 다시 시도 ({last[:60]})")
        time.sleep(wait)
    raise ApiError(last)


def fetch(url, key, lawd, ymd):
    """한 지역·한 달치 자료를 페이지를 넘기며 모두 받습니다."""
    items, page = [], 1
    while True:
        root = get_page(url, key, lawd, ymd, page)
        batch = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
        items += batch
        total = int(root.findtext(".//totalCount") or 0)
        if len(items) >= total or not batch:
            return items
        page += 1


def num(s, cast=float):
    s = (s or "").replace(",", "").strip()
    return cast(s) if s else cast(0)


def previous_snapshot():
    """지금 저장소에 있는 index.html(어제 화면)에서 데이터를 꺼냅니다. 새로 등록된 거래를 찾는 데 씁니다."""
    try:
        with open(OUTPUT, encoding="utf-8") as f:
            m = re.search(r"const RAW=(\{.*?\});\n", f.read(), re.S)
        return json.loads(m.group(1)) if m else None
    except (OSError, ValueError):
        return None


def window_of(meta):
    """화면 자료의 월 칸(1~12) → (연, 월). 예전 형식(그해 1~12월)도 읽습니다."""
    if meta.get("ym"):
        return [(int(s[:4]), int(s[5:7])) for s in meta["ym"]]
    y = meta.get("year", 0)
    return [(y, m) for m in range(1, 13)]


def deal_rows(G, win):
    """(구, 동, 단지, 구분, 연, 월, 일, 면적, 금액) 열쇠와 그 거래의 층 목록. win: 월 칸 → (연, 월)."""
    rows = {}
    for gu, dongs in G.items():
        for dong, apts in dongs.items():
            for apt, o in apts.items():
                for x in o["s"]:
                    rows.setdefault((gu, dong, apt, 0, *win[x[0] - 1], x[1], x[2], x[4]), []).append((x[3], x[5] if len(x) > 5 else ""))
                for x in o["r"]:
                    if x[6] == 0:  # 전세만
                        rows.setdefault((gu, dong, apt, 1, *win[x[0] - 1], x[1], x[2], x[4]), []).append((x[3], ""))
    return rows


FRESH_LOG = os.path.join(ROOT, "data", "fresh_log.json")


def load_log():
    try:
        with open(FRESH_LOG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def main():
    key, rent_key = service_keys()
    now = datetime.now(KST)
    year, cur_month = now.year, now.month
    # 최근 12개월(이번 달 포함). 화면 자료의 '월' 값은 이 12칸 중 몇 번째 달인지(1~12)입니다.
    def shift(y, m, k):
        i = y * 12 + (m - 1) + k
        return i // 12, i % 12 + 1
    win = [shift(year, cur_month, k) for k in range(-11, 1)]
    slot = {ym: i + 1 for i, ym in enumerate(win)}
    months = [f"{y}{m:02d}" for y, m in win]
    # 그 앞 12개월: 직전 거래 비교에만 씁니다.
    before = [f"{y}{m:02d}" for y, m in (shift(year, cur_month, k) for k in range(-23, -11))]

    # 어느 매매 API가 이 키로 열리는지 먼저 확인
    trade_url = None
    for u in TRADE_URLS:
        try:
            fetch(u, key, LAWD["영통구"], months[-1])
            trade_url = u
            break
        except ApiError as e:
            print(f"[안내] {u.split('/')[-1]} 사용 불가: {e}")
    if not trade_url:
        sys.exit("매매 API 호출에 실패했습니다. 공공데이터포털에서 '아파트 매매 실거래가' API 활용신청 상태와 인증키를 확인하세요.")
    print("매매 API:", trade_url.split("/")[-1])

    G, n_s, n_r, n_cancel = {}, 0, 0, 0
    # 직전 거래 비교용: (구, 동, 단지, 구분, 면적(정수)) -> [(연, 월, 일, 면적, 층, 금액)]
    hist = {}

    def add_hist(kind, gu, dong, apt, y, m, d, area, floor, price, bldg=""):
        hist.setdefault((gu, dong, apt, kind, int(area)), []).append((y, m, d, area, floor, price, bldg))
    sale_max = rent_max = ""

    ADDR = {}

    def note_addr(gu, dong, apt, it):
        """단지 주소(지번·도로명)를 기록합니다. 위치 확인·좌표 찾기용."""
        a = ADDR.setdefault(f"{gu}|{dong}|{apt}", ["", ""])
        jb = (it.get("jibun") or "").strip()
        if jb and not a[0]:
            a[0] = f"수원시 {gu} {dong} {jb}"
        rn = (it.get("roadNm") or it.get("roadnm") or "").strip()
        if rn and not a[1]:
            bon = (it.get("roadNmBonbun") or "").lstrip("0")
            bu = (it.get("roadNmBubun") or "").lstrip("0")
            a[1] = f"수원시 {gu} {rn}" + (f" {bon}" if bon else "") + (f"-{bu}" if bu else "")

    def node(gu, dong, apt):
        return G.setdefault(gu, {}).setdefault(dong, {}).setdefault(apt, {"s": [], "r": []})

    for gu, lawd in LAWD.items():
        for ymd in months:
            for it in fetch(trade_url, key, lawd, ymd):
                if it.get("cdealType", "").upper() == "O":  # 해제(취소)된 거래 제외
                    n_cancel += 1
                    continue
                y, m, d = int(it.get("dealYear") or ymd[:4]), int(it["dealMonth"]), int(it["dealDay"])
                if (y, m) not in slot:
                    continue
                dong, apt = it.get("umdNm", "기타"), it.get("aptNm", "이름없음")
                # 6번째 값: 건물 동(소유권 이전등기를 마친 거래만 공개, 없으면 빈칸)
                rec = [slot[(y, m)], d, round(num(it.get("excluUseAr")), 2), int(num(it.get("floor"))), num(it.get("dealAmount"), int),
                       (it.get("aptDong") or "").strip()]
                node(gu, dong, apt)["s"].append(rec)
                note_addr(gu, dong, apt, it)
                add_hist(0, gu, dong, apt, y, m, *rec[1:])
                n_s += 1
                sale_max = max(sale_max, f"{y}-{m:02d}-{d:02d}")
            for it in fetch(RENT_URL, rent_key, lawd, ymd):
                y, m, d = int(it.get("dealYear") or ymd[:4]), int(it["dealMonth"]), int(it["dealDay"])
                if (y, m) not in slot:
                    continue
                rent = num(it.get("monthlyRent"), int)
                ctype = it.get("contractType", "")
                dong, apt = it.get("umdNm", "기타"), it.get("aptNm", "이름없음")
                rec = [slot[(y, m)], d, round(num(it.get("excluUseAr")), 2), int(num(it.get("floor"))), num(it.get("deposit"), int),
                       rent, 1 if rent > 0 else 0, {"신규": 0, "갱신": 1}.get(ctype, 2),
                       1 if it.get("useRRRight", "") == "사용" else 0]
                node(gu, dong, apt)["r"].append(rec)
                note_addr(gu, dong, apt, it)
                if rent == 0:
                    add_hist(1, gu, dong, apt, y, m, *rec[1:5])
                n_r += 1
                rent_max = max(rent_max, f"{y}-{m:02d}-{d:02d}")
            time.sleep(0.2)
        print(f"{gu}: 누적 매매 {n_s}건, 전월세 {n_r}건")

    # 그 앞 12개월 거래도 받아 직전 거래 비교에만 씁니다(화면 집계에는 넣지 않음).
    for gu, lawd in LAWD.items():
        for ymd in before:
            try:
                for it in fetch(trade_url, key, lawd, ymd):
                    if it.get("cdealType", "").upper() == "O":
                        continue
                    add_hist(0, gu, it.get("umdNm", "기타"), it.get("aptNm", "이름없음"), int(it.get("dealYear") or ymd[:4]), int(it["dealMonth"]), int(it["dealDay"]),
                             round(num(it.get("excluUseAr")), 2), int(num(it.get("floor"))), num(it.get("dealAmount"), int),
                             (it.get("aptDong") or "").strip())
                for it in fetch(RENT_URL, rent_key, lawd, ymd):
                    if num(it.get("monthlyRent"), int) == 0:
                        add_hist(1, gu, it.get("umdNm", "기타"), it.get("aptNm", "이름없음"), int(it.get("dealYear") or ymd[:4]), int(it["dealMonth"]), int(it["dealDay"]),
                                 round(num(it.get("excluUseAr")), 2), int(num(it.get("floor"))), num(it.get("deposit"), int))
            except ApiError as e:
                print(f"[안내] 비교용 {gu} {ymd} 자료를 받지 못했습니다(직전 거래 비교에만 영향): {e}")
            time.sleep(0.2)

    if n_s + n_r == 0:
        sys.exit("받은 거래가 0건입니다. 기존 대시보드를 덮어쓰지 않고 종료합니다.")

    # 새로 등록된 거래 = 오늘 받은 거래 - 어제 화면에 있던 거래
    prev = previous_snapshot()
    fresh, fresh_mode = None, None
    if prev and set(prev["g"]) == set(G):
        cur, old = deal_rows(G, win), deal_rows(prev["g"], window_of(prev.get("meta", {})))
        new_keys = {k: len(v) - len(old.get(k, [])) for k, v in cur.items() if len(v) > len(old.get(k, []))}
        if sum(new_keys.values()) <= 1500:   # 너무 많으면(구 추가 등) 비교가 의미 없으므로 생략
            fresh_mode = "new"
            fresh = []
            for (gu, dong, apt, kind, y, m, d, area, price), cnt in new_keys.items():
                me = (y, m, d)
                cands = [h for h in hist.get((gu, dong, apt, kind, int(area)), []) if h[:3] < me]
                p = max(cands, key=lambda h: h[:3]) if cands else None
                for floor, bldg in cur[(gu, dong, apt, kind, y, m, d, area, price)][-cnt:]:
                    fresh.append([kind, gu, dong, apt, y, m, d, area, floor, price, list(p) if p else 0, bldg])
    print("새로 등록된 거래:", "비교 생략" if fresh is None else f"{len(fresh)}건")

    # 단지 주소 저장(이전 기록과 합침)
    addr_path = os.path.join(os.path.dirname(FRESH_LOG), "apt_addr.json")
    old = {}
    if os.path.exists(addr_path):
        old = json.load(open(addr_path, encoding="utf-8"))
    for k, v in ADDR.items():
        o = old.get(k, ["", ""])
        old[k] = [o[0] or v[0], o[1] or v[1]]
    with open(addr_path, "w", encoding="utf-8") as f:
        json.dump(old, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    # 최근 35일치 '새로 등록된 거래'를 쌓아 둡니다(주간 글용).
    today = now.strftime("%Y-%m-%d")
    # 같은 날 여러 번 실행돼도 그날 앞서 찾은 거래는 지우지 않고 이어서 쌓습니다.
    log = [e for e in load_log() if e[0] >= (now - timedelta(days=35)).strftime("%Y-%m-%d")]
    if fresh:
        log += [[today] + f for f in fresh]
    os.makedirs(os.path.dirname(FRESH_LOG), exist_ok=True)
    with open(FRESH_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, separators=(",", ":"))
    week_from = (now - timedelta(days=6)).strftime("%Y-%m-%d")
    fresh7 = [e for e in log if e[0] >= week_from]

    meta = {
        "year": year,
        "ym": [f"{y}-{m:02d}" for y, m in win],   # 월 칸 1~12가 가리키는 연-월(최근 12개월)
        "months": 12,
        "full": 11,                     # 이번 달은 진행 중이므로 완결 월에서 제외
        "saleMax": sale_max or "-",
        "rentMax": rent_max or "-",
        "nS": n_s, "nR": n_r, "nCancel": n_cancel,
        "updated": now.strftime("%Y-%m-%d"),
        "source": "api",
    }
    today_log = [e[1:] for e in log if e[0] == today]
    if fresh is not None or today_log:
        # '오늘 업데이트' = 오늘 실행에서 찾은 새 거래 전체(같은 날 여러 번 돌아도 합쳐서)
        meta["fresh"], meta["freshMode"] = today_log, "new"
    if fresh7:
        meta["fresh7"] = fresh7
    data = json.dumps({"g": G, "meta": meta}, ensure_ascii=False, separators=(",", ":"))
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()
    if "__DATA__" not in html:
        sys.exit("template.html 에 __DATA__ 자리표시가 없습니다.")
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(html.replace("__DATA__", data))
    print("완료:", meta)


if __name__ == "__main__":
    main()
