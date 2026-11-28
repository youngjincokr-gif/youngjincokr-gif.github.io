"""API 연결 진단용 (키는 출력하지 않음)"""
import os, urllib.parse, requests
key = os.environ["SERVICE_KEY"].strip()
key = urllib.parse.unquote(key) if "%" in key else key
print("key length", len(key), "has % originally:", "%" in os.environ["SERVICE_KEY"])
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
try:
    print("my ip:", requests.get("https://api.ipify.org", timeout=10).text)
except Exception as e:
    print("ip check fail", e)
for scheme in ("https", "http"):
    for svc in ("RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade", "RTMSDataSvcAptRent/getRTMSDataSvcAptRent"):
        for ua in (UA, {}):
            url = f"{scheme}://apis.data.go.kr/1613000/{svc}"
            try:
                r = requests.get(url, params={"serviceKey": key, "LAWD_CD": "41117", "DEAL_YMD": "202610", "pageNo": 1, "numOfRows": 10}, headers=ua, timeout=30)
                print(scheme, svc.split('/')[0], "UA" if ua else "noUA", r.status_code, " ".join(r.text.split())[:220])
            except Exception as e:
                print(scheme, svc.split('/')[0], "UA" if ua else "noUA", "EXC", e)
# raw (already-encoded) key in URL string
enc = urllib.parse.quote(key, safe="")
r = requests.get(f"https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade?serviceKey={enc}&LAWD_CD=41117&DEAL_YMD=202610&pageNo=1&numOfRows=10", headers=UA, timeout=30)
print("manual-encoded", r.status_code, " ".join(r.text.split())[:220])
# 비교: 일부러 틀린 키
r = requests.get("https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade", params={"serviceKey": "0"*64, "LAWD_CD": "41117", "DEAL_YMD": "202610", "pageNo": 1, "numOfRows": 10}, headers=UA, timeout=30)
print("bogus-key", r.status_code, " ".join(r.text.split())[:220])
# 다른 기관 API (기상청) 같은 키로
r = requests.get("https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst", params={"serviceKey": key, "pageNo": 1, "numOfRows": 1, "dataType": "XML", "base_date": "20261127", "base_time": "0600", "nx": 60, "ny": 121}, headers=UA, timeout=30)
print("kma", r.status_code, " ".join(r.text.split())[:220])
