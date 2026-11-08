# 전주 주거지역 추천 배포

## 변경된 구조

브라우저 → Flask API → 비공개 거래 데이터 / GIS 집계 / 카카오 API.
추천 필터·순위·가격 중앙값과 사분위수는 `recommendation.py`에서 계산합니다.
원본 거래 내역, REST 키, VWorld 키는 브라우저에 보내지 않습니다.
화면용 HTML·JavaScript, 지도에 표시하는 구역·건물 수·집계 가격·추천 결과는 방문자가 볼 수 있습니다.
공개 결과의 반복 수집까지 막는 구조는 아닙니다. 현재 로그인 제한은 없습니다.

## 1. 로컬 확인

1. 처음 한 번 `서버준비.cmd`를 실행합니다.
2. 기존 `.env`에 세 API 키가 들어 있는지 확인합니다. 키를 채팅이나 저장소에 올리지 않습니다.
3. `경로서버실행.cmd`를 실행합니다.
4. 브라우저에서 `http://127.0.0.1:5501`을 엽니다. Live Server는 사용하지 않습니다.
5. 카카오 JavaScript SDK 허용 도메인에 위 주소를 등록합니다.
6. 지도, 지역 검색, 목적지 추가, 시세 전체 보기, 추천, 개별 경로를 확인합니다.

현재 PC의 `.runtime`에는 검증용 의존성을 설치해 두었습니다.
Windows에서는 Gunicorn 대신 Flask의 로컬 서버를 사용합니다.

## 2. GitHub 비공개 저장소

GitHub에서 새 저장소를 만들 때 **Private**를 선택합니다.
다음 파일을 포함합니다.

- `index.html`, `map.js`, `routes.js`
- `route_server.py`, `recommendation.py`, `gis_buildings.py`
- `requirements.txt`, `.python-version`, `render.yaml`
- `data/housing-candidates.json`, `data/gis-building-cells.json`
- `data/location-codes.json` (미리 연결한 법정동 코드. 첫 요청의 주소 API 71회 호출 방지)
- `.gitignore`, `.env.example`, 이 문서

두 JSON은 서버 실행에 필요하므로 비공개 저장소에는 포함합니다. 웹 URL로 제공하지는 않습니다.
`.env`, `.runtime`, ZIP, 원본 CSV 폴더는 올리지 않습니다. `.gitignore`에 제외 규칙이 있습니다.
TEST.html과 test-map.js는 로컬 파일로 남아 있지만 배포 서버에서는 제공하지 않습니다.

## 3. Render 연결

Render에서 **New → Web Service**를 선택하고 비공개 저장소 접근을 연결합니다.
서비스를 생성할 때 선택한 요금제와 비용을 확인합니다.

| 설정 | 값 |
| --- | --- |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn route_server:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 600 --access-logfile -` |
| Health Check Path | `/health` |

`render.yaml`을 이용하는 Blueprint 배포도 가능합니다.
환경변수에는 `.env`의 값을 직접 복사합니다.

| 환경변수 | 내용 |
| --- | --- |
| KAKAO_JAVASCRIPT_KEY | 지도 SDK 키, 브라우저에 공개됨 |
| KAKAO_REST_API_KEY | 서버용 REST 키 |
| VWORLD_API_KEY | VWorld 서버용 키 |
| VWORLD_DOMAIN | VWorld에 등록한 배포 도메인 |
| PUBLIC_ORIGIN | 선택 사항. 발급된 HTTPS 주소, 끝 `/` 제외 |

배포 주소 발급 후 카카오 JavaScript SDK 허용 도메인에 해당 HTTPS 주소를 등록합니다.
VWorld의 도메인 제한도 확인합니다. 현재 포함된 GIS 캐시가 있으면 건물 전체 수집을 다시 하지 않습니다.
캐시는 서버 파일시스템에 저장되므로 재배포 후에도 유지하려면 비공개 저장소에 최신 집계를 반영합니다.

## 4. 최종 확인

다른 기기에서 발급된 HTTPS 링크를 열어 지도·검색·추천·경로 조회를 확인합니다.
`/.env`, `/route_server.py`, `/recommendation.py`, `/data/housing-candidates.json`, `/gis/cells`는 404여야 합니다.
브라우저 Network에서 REST 키·개별 거래 목록이 반환되지 않는지 확인합니다.

목적지는 최대 5곳, 경로 비교 후보는 최대 50곳입니다. 후보 × 목적지만큼 외부 호출이 생길 수 있습니다.
추천 동시 계산은 프로세스당 2개, API 요청은 연결 IP당 분당 30개로 제한합니다.
외부 API 응답은 최대 2,048개를 10분간 메모리에 재사용합니다.
공유 프록시 환경에서는 연결 IP가 합쳐져 제한이 함께 적용될 수 있습니다.
공개 서비스의 비용 통제는 카카오 계정의 쿼터 설정도 함께 확인합니다.

## 검증 명령

의존성 설치 후 `python -m unittest test_deployment -v`.
로컬 `.runtime` 설치를 사용하면 먼저 PowerShell에서 `$env:PYTHONPATH = "$PWD\.runtime"`를 설정합니다.
테스트는 외부 API를 호출하지 않고 비공개 경로, 입력 검증, 가격 집계, 경로 필터, 응답의 원본 내역 제외를 확인합니다.

참고: https://render.com/docs/deploy-flask

## 2026-11-08 확인 결과

- 자동 테스트 7개 통과, 화면용 JavaScript 문법 검사 통과.
- 현재 키로 실제 카카오 주소 검색 성공.
- 실제 거래 데이터와 GIS 캐시로 477개 구역 집계 응답 확인, 개별 거래 목록 미포함.
- 버스·도보·자동차 개별 경로 각각 실제 조회 성공.
- 실제 후보 1곳으로 자동차 경로·편의점·가격·순위 계산 통합 확인 성공.
- 임시 로컬 서버의 실제 HTTP 요청에서 화면 200, 비공개 파일 404 확인.
- 외부 배포와 브라우저 지도 화면 검증은 계정 연결 및 배포 도메인 등록 후 진행합니다.
