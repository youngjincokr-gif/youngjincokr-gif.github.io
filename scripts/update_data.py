"""수원시 아파트 매매·전월세 실거래가를 국토교통부 API로 받아 대시보드(index.html)를 다시 만듭니다.

GitHub Actions에서 매일 실행됩니다. 직접 실행하려면:
    SERVICE_KEY=발급받은키 python scripts/update_data.py
"""
import json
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


def main():
    key, rent_key = service_keys()
    now = datetime.now(KST)
    year, cur_month = now.year, now.month
    months = [f"{year}{m:02d}" for m in range(1, cur_month + 1)]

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
    sale_max = rent_max = ""

    def node(gu, dong, apt):
        return G.setdefault(gu, {}).setdefault(dong, {}).setdefault(apt, {"s": [], "r": []})

    for gu, lawd in LAWD.items():
        for ymd in months:
            for it in fetch(trade_url, key, lawd, ymd):
                if it.get("cdealType", "").upper() == "O":  # 해제(취소)된 거래 제외
                    n_cancel += 1
                    continue
                m, d = int(it["dealMonth"]), int(it["dealDay"])
                node(gu, it.get("umdNm", "기타"), it.get("aptNm", "이름없음"))["s"].append(
                    [m, d, round(num(it.get("excluUseAr")), 2), int(num(it.get("floor"))), num(it.get("dealAmount"), int)])
                n_s += 1
                sale_max = max(sale_max, f"{year}-{m:02d}-{d:02d}")
            for it in fetch(RENT_URL, rent_key, lawd, ymd):
                m, d = int(it["dealMonth"]), int(it["dealDay"])
                rent = num(it.get("monthlyRent"), int)
                ctype = it.get("contractType", "")
                node(gu, it.get("umdNm", "기타"), it.get("aptNm", "이름없음"))["r"].append(
                    [m, d, round(num(it.get("excluUseAr")), 2), int(num(it.get("floor"))), num(it.get("deposit"), int),
                     rent, 1 if rent > 0 else 0, {"신규": 0, "갱신": 1}.get(ctype, 2),
                     1 if it.get("useRRRight", "") == "사용" else 0])
                n_r += 1
                rent_max = max(rent_max, f"{year}-{m:02d}-{d:02d}")
            time.sleep(0.2)
        print(f"{gu}: 누적 매매 {n_s}건, 전월세 {n_r}건")

    if n_s + n_r == 0:
        sys.exit("받은 거래가 0건입니다. 기존 대시보드를 덮어쓰지 않고 종료합니다.")

    meta = {
        "year": year,
        "months": cur_month,
        "full": cur_month - 1,          # 이번 달은 진행 중이므로 완결 월에서 제외
        "saleMax": sale_max or "-",
        "rentMax": rent_max or "-",
        "nS": n_s, "nR": n_r, "nCancel": n_cancel,
        "updated": now.strftime("%Y-%m-%d"),
    }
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
