# 수원시 아파트 매매·전세·월세 실거래 대시보드

광개토부동산(https://blog.naver.com/ggtrealty)이 운영하는 대시보드입니다.
국토교통부 실거래가 API에서 수원시(장안·권선·팔달·영통구) 최근 12개월(이번 달 포함) 거래를 매일 받아 `index.html`을 자동으로 다시 만듭니다.

## 파일 구성
| 파일 | 역할 |
|---|---|
| `index.html` | 실제로 보이는 대시보드 (자동으로 다시 만들어지므로 직접 고치지 마세요) |
| `template.html` | 대시보드 디자인 원본. 화면을 고칠 때는 이 파일을 고칩니다 |
| `scripts/update_data.py` | API에서 데이터를 받아 `index.html`을 만드는 스크립트 |
| `scripts/make_blog_images.py` | 블로그용 이미지(PNG)를 `blog/` 폴더에 만드는 스크립트 |
| `blog_config.json` | 블로그 이미지를 만들 지역·단지 목록 (단지를 추가하려면 여기에 한 줄 추가) |
| `blog/` | 매일 새로 만들어지는 블로그용 이미지. https://youngjincokr-gif.github.io/blog/ 에서 보고 내려받기 |
| `data/fresh_log.json` | 날마다 새로 등록된 거래 기록(최근 35일, 주간 글용) |
| `og-image.png` | 네이버 블로그 등에 링크를 붙였을 때 보이는 대표 이미지 |
| `3d-house/` | 6011동 4층 3D 집 둘러보기 페이지(https://youngjincokr-gif.github.io/3d-house/), 링크 미리보기 이미지 `og-image.png`, 블로그용 캡처 `blog/` |
| `.github/workflows/update.yml` | 매일 한국시간 오전 9시 17분쯤 위 스크립트를 실행하는 예약 작업  |

## 처음 한 번만 설정
1. 공공데이터포털(data.go.kr)에서 아래 두 API를 활용신청합니다.
   - 국토교통부_아파트 매매 실거래가 상세 자료 (또는 일반 '아파트 매매 실거래가 자료')
   - 국토교통부_아파트 전월세 실거래가 자료
2. 저장소 **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `MOLIT_SERVICE_KEY`
   - Secret: 공공데이터포털 마이페이지의 일반 인증키(Decoding 키 권장)
   - 매매와 전월세 API의 인증키가 서로 다르면, 전월세 키를 `MOLIT_RENT_KEY` 이름으로 하나 더 등록합니다. 같으면 하나만 등록하면 됩니다.
3. 저장소 **Settings → Pages**: Source = Deploy from a branch, Branch = main / (root)
4. **Actions 탭 → '실거래 데이터 자동 갱신' → Run workflow** 를 눌러 첫 실행을 확인합니다.

## 참고
- 단지별 타입(A·B·C…)은 `template.html`의 `APT_TYPES`에 전용면적→타입으로 적어 둔 단지만 표시됩니다. 다른 단지를 추가하려면 거기에 한 줄 추가합니다.
- 해제(취소) 신고된 매매는 집계에서 뺍니다.
- 국토교통부 API가 일시 오류(코드 04 등)를 내면 기다렸다가 다시 시도하고, 그래도 실패하면 기존 화면을 그대로 둡니다.
- 이번 달은 진행 중이라 증감 판정에서 제외됩니다. 실거래 신고 기한(계약 후 30일) 때문에 최근 1~2개월 건수는 이후 늘어날 수 있습니다.
- 기간은 항상 최근 12개월(이번 달 포함)입니다. 예: 2027년 1월에는 2026년 2월~2027년 1월. 그 앞 12개월 자료는 '직전 거래 비교'에만 씁니다.
- 예약 실행은 GitHub 사정으로 몇 시간 늦어질 수 있고, 저장소 활동이 60일 없으면 자동으로 꺼질 수 있습니다. 꺼지면 Actions 탭에서 다시 켜면 됩니다.
