"""단지 위치(좌표) 찾기 — 카카오 로컬 '키워드로 장소 검색' API 사용.

index.html 에 들어 있는 단지 목록을 읽어, 아직 좌표가 없는 단지만 카카오에서 검색해
data/coords.json 에 저장합니다. 이미 찾은 단지는 다시 검색하지 않습니다.

환경변수 KAKAO_REST_KEY 가 없으면 아무것도 하지 않고 끝납니다.
결과 형식: {"구|동|단지": [위도, 경도, "카카오 장소명", 신뢰도]}   신뢰도 1=확실, 0=확인 필요
못 찾은 단지는 null 로 저장하고, 다음 실행 때 다시 시도합니다.
"""
import json
import os
import re
import sys
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
OUT = os.path.join(ROOT, "data", "coords.json")
URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
ADDR_URL = "https://dapi.kakao.com/v2/local/search/address.json"
ADDR_FILE = os.path.join(ROOT, "data", "apt_addr.json")


def norm(s):
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"아파트|단지|[\s·.,\-]", "", s)
    return s.lower()


def search(key, q, url=URL):
    for i in range(3):
        try:
            r = requests.get(url, params={"query": q, "size": 10},
                             headers={"Authorization": f"KakaoAK {key}"}, timeout=15)
            if r.status_code == 200:
                return r.json().get("documents", [])
            if r.status_code in (401, 403):
                sys.exit(f"카카오 인증 실패({r.status_code}): {r.text[:200]}")
            if r.status_code == 429:
                sys.exit("카카오 하루 무료 사용량 초과 — 내일 이어서 찾습니다.")
        except requests.RequestException as e:
            print(f"  일시 오류, 다시 시도: {e.__class__.__name__}")
        time.sleep(2 * (i + 1))
    return []


def pick(docs, gu, dong, apt):
    """후보 중 수원시·같은 구에 있는 아파트를 고르고, 이름·동이 맞을수록 높은 점수."""
    n = norm(apt)
    best, best_s = None, -1
    for d in docs:
        addr = d.get("address_name", "")
        if "수원" not in addr or gu not in addr:
            continue
        s = 0
        cat = d.get("category_name", "")
        if "아파트" in cat:
            s += 3
        if dong in addr:
            s += 2
        pn = norm(d.get("place_name", ""))
        if n and (n in pn or pn in n):
            s += 3
        # 상가·관리사무소·어린이집 등 단지 안 시설은 감점
        if re.search(r"상가|관리사무소|어린이집|경로당|주차장|정문|후문|입구|동$", d.get("place_name", "")):
            s -= 2
        if s > best_s:
            best, best_s = d, s
    # 아파트도 아니고 이름도 안 맞는 후보(가게·수리업체 등)는 버림
    if not best or best_s < 3:
        return None
    sure = 1 if best_s >= 6 else 0
    return [round(float(best["y"]), 6), round(float(best["x"]), 6), best["place_name"], sure]


def by_address(key, addr):
    """국토부 신고 주소(지번 → 도로명 순)로 좌표를 찾습니다. 주소 기준이라 '확실'로 표시."""
    for a in addr:
        if not a:
            continue
        docs = search(key, "경기 " + a, ADDR_URL)
        time.sleep(0.1)
        if docs:
            d = docs[0]
            return [round(float(d["y"]), 6), round(float(d["x"]), 6), a, 1, "a"]
    return None


def main():
    key = os.environ.get("KAKAO_REST_KEY", "").strip()
    if not key:
        print("KAKAO_REST_KEY 없음 — 단지 위치 찾기를 건너뜁니다.")
        return
    html = open(INDEX, encoding="utf-8").read()
    raw = json.loads(re.search(r"const RAW=(\{.*?\});\n", html, re.S).group(1))
    coords = {}
    if os.path.exists(OUT):
        coords = json.load(open(OUT, encoding="utf-8"))
    addrs = json.load(open(ADDR_FILE, encoding="utf-8")) if os.path.exists(ADDR_FILE) else {}
    # 주소로 찾은 적이 없는 단지(이름 검색 결과·못 찾음)는 주소가 있으면 다시 찾습니다.
    todo = [(g, d, a) for g, ds in raw["g"].items() for d, apts in ds.items() for a in apts
            if not coords.get(f"{g}|{d}|{a}")
            or (len(coords[f"{g}|{d}|{a}"]) < 5 and any(addrs.get(f"{g}|{d}|{a}", [])))]
    print(f"단지 {sum(len(a) for ds in raw['g'].values() for a in ds.values())}곳 중 위치 찾을 곳 {len(todo)}곳")
    for g, d, a in todo:
        hit = by_address(key, addrs.get(f"{g}|{d}|{a}", []))
        if hit:
            coords[f"{g}|{d}|{a}"] = hit
            continue
        for q in (f"수원 {d} {a}", f"수원 {g} {a}", f"{a} 아파트 수원"):
            hit = pick(search(key, q), g, d, a)
            time.sleep(0.15)
            if hit and hit[3]:
                break
        coords[f"{g}|{d}|{a}"] = hit
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(coords, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    miss = [k for k, v in coords.items() if not v]
    check = [f"{k} → {v[2]}" for k, v in coords.items() if v and not v[3]]
    print(f"위치 확실 {len(coords) - len(miss) - len(check)}곳 · 확인 필요 {len(check)}곳 · 못 찾음 {len(miss)}곳")
    for c in check:
        print("  확인 필요:", c)
    for m in miss:
        print("  못 찾음:", m)


if __name__ == "__main__":
    main()
