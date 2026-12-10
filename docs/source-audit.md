# 구조 변경 및 하드코딩 조사

감사 기준은 `f6755f139e9589ee136217823e976eeb198deb62`의 전체 Git 트리입니다. 최신 운영 데이터 1,119개 기관을 기준으로 빌드했습니다.

## 수집 경로

기존에는 발굴·병원별 보정·감사·공지·브라우저가 서로 다른 기준으로 같은 기관 정보를 바꿀 수 있었습니다. 현재는 발굴 단계가 후보와 신원 자료를 저장하고, 웹 수집기가 근거 단위로 가격을 갱신하며, 공식 X 수집기가 별도 관측을 추가합니다. 빌드는 저장 데이터를 읽어 HTML과 CSV를 생성합니다. 접근 오류, 원문 판독 보류, 가격 충돌 및 처방 중단을 구분합니다.

## 기존 파일별 조사와 처리

각 링크는 변경 전 파일입니다. 함수명은 병원별 예외나 산술·상태·출처 규칙을 확인할 수 있는 위치입니다.

| 기존 파일 | 처리 |
|---|---|
| [curated_refresh.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py) | 병원별 분기, 특정 용량 수와 세트 구성이 일치해야 하는 검증, 진료·배송·증명서 요금, 신규 접수·취급·예약 문구를 제거. 문서에 명시된 제품·판매 수량·약값·진료 경로를 대조. |
| [remaining_price_sources.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py) | 기관 ID와 도메인에 묶인 표 판독, 예상 상품 번호, 고정 진찰료 등식을 제거. 실제 링크와 이전 증거 URL, 표 머리글, 원문 진찰료, 금액 간 산술 검산을 사용. |
| [price_recovery.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/price_recovery.py) | 지정 기관만 통과시키던 구조 및 두 고정 추가요금, 최소 추출 용량 수를 제거. 원문 표 안의 약값과 총액을 별개로 판독. |
| [dynamic_price.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/dynamic_price.py) | 사이트마다 예상 용량 집합을 지정하던 검사를 제거. 구조화된 표, 현재 연결된 자료 및 이전에 확인한 가격 페이지를 대조. |
| [notice_corrections.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/notice_corrections.py) | CKK 공지 재주입 및 그날클리닉 생성·조건 주입 제거. 알림 및 기관은 원본 카탈로그에 이미 존재하는지 URL과 ID로 대조. |
| [clinic_notices.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/clinic_notices.py) | 공급·취소·예약·외국인 진료 공지 상수 제거. 기존 공지와 날짜·출처는 카탈로그에 보존. 공식 채널 메타데이터는 등록부로 이전. |
| [bulk_verify.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/bulk_verify.py) | 특정 기관 우선순위와 별도 가격 쓰기 경로 제거. 검증 큐는 이전 시도 시각과 후보 종류로 회전. |
| [enrich_official.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/enrich_official.py) | 기관별 고정 주소·신원·검색어·지역·우선 배정 제거. 기존 카탈로그에 보존된 신원 자료와 범용 이름·도메인·공공 명부 대조 사용. |
| [price_audit.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/price_audit.py) | ID별 재검증 파서 선택 및 가격 검증 성공/실패 시 기관 상태 변경 제거. 정기 수집과 수동 품질 감사가 동일한 공식 가격 검증기를 사용. |
| [watch_sources.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/watch_sources.py) | 특정 기관의 요금 페이지를 매번 변경하는 흐름, 수집기별 중복 쓰기 제거. 등록부와 마지막 근거 URL을 사용. |
| [discover.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/discover.py) | 고정 병원 검색 및 신고된 특정 홈페이지 매회 우선 방문 제거. 표기 별칭·디렉터리 ID는 데이터로 관리. 모든 도도부현을 순환. |
| [national_sources.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/national_sources.py) | 날짜가 박힌 명부 다운로드 주소와 일부 진료과 이름에 한정한 검사 제거. 최신 공식 목록 및 기존 캐시 주소와 전국 명부를 사용. |
| [fix_5mg_price_units.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/fix_5mg_price_units.py) | 과거 7개 기관 수입 가격·단위·조건을 포함한 레거시 모듈과 전용 workflow 제거. 이전 수집 결과 및 Git 원본 보존. |
| [repair_sakai_price.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/repair_sakai_price.py) | 특정 기관의 고정 가격·총액 보정 모듈과 전용 workflow 제거. 수동 보정값을 현재 데이터에 재입력하는 경로 제거. |
| [price_integrity.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/price_integrity.py) | 수동/기존 기관이 per-dose 검증을 건너뛰던 분기 제거. 기존 가격의 원문 단위·금액도 같은 규칙으로 검사. |
| [strict_price_parser.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/strict_price_parser.py) | 충돌 후보 금액에 적용하던 고정 가격 구간 제거. 공개된 양의 금액, 명시된 수량·용량 및 화면 노출 검증 사용. |
| [price_engine_v2.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/price_engine_v2.py) | 원문 가격 및 환산 금액의 고정 허용 구간 제거. 약명과 가격표 구조 및 수량을 검증. |
| [collect_promotions.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/collect_promotions.py) | 광고 가격 고정 허용 구간 제거. 같은 용량 구간에서 수량·금액을 확인. |
| [x_image_ocr.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/x_image_ocr.py) | OCR 후보 가격의 고정 허용 구간 제거. 게시물 귀속과 이중 판독을 요구. |
| [index.template.html](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/index.template.html) | 실크 온라인만 받던 산정 문구, 코야마 전용 브라우저 검색 별칭, 검색 연도, 충돌 가격 범위 제거. 서버 행 버전에 묶인 개인 편집을 사용. |
| [build.py](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/build.py) | 빌드 중 CKK 공지와 기관을 주입하는 호출 및 처방 중단을 가격 검증 결과로 분류하는 로직 제거. |
| [.github/workflows/verify-price-engine.yml](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/.github/workflows/verify-price-engine.yml) | 실제 W·사카이·Femuse·Yokoi 관련 원문이 고정 금액과 일치해야 하던 검사를 합성 가격표, 단위 검증 및 실제 수집 점검으로 대체. |
| [.github/workflows/publish-pages.yml](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/.github/workflows/publish-pages.yml) | 특정 예약 URL과 CKK 공지 문구를 필수 배포 조건으로 강제하던 검사 제거. 전 기관 ID·용량 검사 및 공개 응답의 파일 동일성 검사 사용. |
| [.github/workflows/price-check.yml](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/.github/workflows/price-check.yml) | 특정 커밋 메시지일 때만 실행되는 복수 갱신 경로와 실데이터 갱신용 과거 스크립트 호출 제거. 하루 한 번의 카탈로그 쓰기 경로로 통합. |
| [.github/workflows/price-quality-audit.yml](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/.github/workflows/price-quality-audit.yml) | 두 번째 카탈로그 쓰기 작업을 독립 감사 산출물로 변경. |
| [.github/workflows/review-legacy-prices.yml](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/.github/workflows/review-legacy-prices.yml) | 과거 원문 대조 기능을 읽기 전용 감사 산출물로 유지. |
| [.github/workflows/fix-5mg-price-units.yml](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/.github/workflows/fix-5mg-price-units.yml) | 5mg 전용 과거 보정 workflow 제거. |
| [.github/workflows/repair-sakai-price.yml](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/.github/workflows/repair-sakai-price.yml) | 사카이 전용 과거 보정 workflow 제거. |

## 코드에 들어 있던 운영값

아래 값은 삭제한 코드의 식별용 과거 값입니다. 현재 가격과 처방 조건은 각 기관의 관측 자료를 확인해야 합니다.

| 이전 판정 | 제거한 값 또는 가정 | 대체 방식 |
|---|---|---|
| 일본넷클리닉 약값 검산 | 두 총액이 약값에 각각 11,000엔, 14,300엔을 더한 값일 때만 인정 | 원문 열의 판매 단위와 약값·부대비용을 판독 |
| 후루사토 내과 | 4펜 합계가 낱펜 가격의 4배에 1,000엔을 더한 값인지 검사 | 안내된 진찰료와 약값을 원문에서 대조 |
| 라피스 덴진 | 해외 초진 4,000엔, 국내 초진 2,000엔, 재진 무료, 증명서 3,000엔을 코드가 반복 입력 | 날짜·출처가 있는 과거 자료로 보존. 새 비용은 원문 관측으로 갱신 |
| 도쿄 실크, 마루고토, NOW, 라이트 | 진찰료·배송료 0엔, 총액 포함 항목, 도서 지역 추가료 및 방문·온라인별 요금 조건을 기관별로 입력 | 경로·항목·금액을 해당 페이지에서 점검 |
| 정기배송 중단 사례 | 신규 단회 4펜 상한, 묶음·정기배송·쓰시마 접수 중단을 코드로 재기록 | 수량·예약·배송 공지를 개별 관측으로 관리 |
| 실제 사이트에 대한 고정 금액 CI | W 68,640·99,000엔, 기야마 198,000엔, Femuse 33,600·58,800·84,000엔, 요코이 54,000·96,000·144,000·192,000엔 | 금액 변경 회귀 자료와 실제 원문의 용량·수량·금액 검증을 분리 |

최초 자료에 운영 조건이 남은 38개 기관은 `data/historical_terms.json`에 당시 출처와 기존 자료의 기록일을 보관합니다. 예약 확인일이 별도로 있으면 함께 기록합니다. 재수집 근거가 없는 기존 조건은 공개 상세 화면에 기록일과 출처를 표시합니다.

## 기존 기관별 규칙의 위치

아래 항목은 기존 카탈로그 ID 또는 병원별 코드가 등장한 실행 함수·상수 위치입니다. 테스트 함수의 합성 금액은 제외했습니다. 고정 금액 및 조건의 원래 문구는 링크의 해당 줄에서 확인할 수 있습니다.

| 파일과 위치 | 대상 기관 또는 규칙 |
|---|---|
| [curated_refresh.py · ub_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L17) | ub_prices |
| [curated_refresh.py · mirai_fukuoka_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L43) | mirai_fukuoka_prices |
| [curated_refresh.py · REVIEWED_OFFICIAL_SOURCES](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L72) | origami, sdh, yamamoto |
| [curated_refresh.py · joy_totals](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L88) | joy_totals |
| [curated_refresh.py · joy_current_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L119) | joy_current_prices |
| [curated_refresh.py · silk_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L160) | silk-online |
| [curated_refresh.py · monline_four_pen_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L207) | monline_four_pen_prices |
| [curated_refresh.py · column_price_tables](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L241) | now, sdh |
| [curated_refresh.py · refresh](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/curated_refresh.py#L291) | aurelia, ckk, ehealth, japan-net-clinic, kakuyasu, kichijoji, lapis-tenjin, light-online, light-visit, marugoto, mil, mirai-medical, mirai-medical-tokyo, modena, monline, nagoya-joy, now, pique, sdh, silk-online, silk-visit, sururim-tenjin, ub-online |
| [remaining_price_sources.py · SOURCES](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py#L11) | found-3d7887e35db2, found-4b057da3a3c6, lapis-tenjin, marugoto, national-096abc24df2cd7, national-16f3ddca8e8c5b, national-26965c7e8c382c, national-36c2f40a94c1b5, national-3b454e7b60d5ab, national-3ba16144280470, national-41d451dfa000ec, national-6e7bb19eb643bf, national-7cbdccfa47a859, national-802b7e457b42e5, national-95b2e4a7ebdd3a, national-98760a47e1c99f, national-9c9cc51beac113, national-c42ded090a3d64, national-d1a629b7ff2653, national-e57fb163c9070e |
| [remaining_price_sources.py · layout_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py#L69) | national-36c2f40a94c1b5, national-3b454e7b60d5ab, national-41d451dfa000ec, national-6e7bb19eb643bf, national-7cbdccfa47a859, national-95b2e4a7ebdd3a, national-9c9cc51beac113, national-c42ded090a3d64, national-d1a629b7ff2653 |
| [remaining_price_sources.py · rechecked_layout](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py#L158) | found-3d7887e35db2, found-4b057da3a3c6, national-096abc24df2cd7, national-16f3ddca8e8c5b, national-26965c7e8c382c, national-3ba16144280470, national-98760a47e1c99f, national-9c9cc51beac113, national-d1a629b7ff2653 |
| [remaining_price_sources.py · reviewed_table](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py#L241) | found-3d7887e35db2, found-4b057da3a3c6, lapis-tenjin, marugoto, national-096abc24df2cd7, national-16f3ddca8e8c5b, national-26965c7e8c382c, national-36c2f40a94c1b5, national-3b454e7b60d5ab, national-3ba16144280470, national-41d451dfa000ec, national-6e7bb19eb643bf, national-7cbdccfa47a859, national-802b7e457b42e5, national-95b2e4a7ebdd3a, national-98760a47e1c99f, national-9c9cc51beac113, national-c42ded090a3d64, national-d1a629b7ff2653, national-e57fb163c9070e |
| [remaining_price_sources.py · PLAN_LIST](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py#L331) | mt-diet, origami |
| [remaining_price_sources.py · plan_page](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py#L333) | plan_page |
| [remaining_price_sources.py · treatment_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/remaining_price_sources.py#L356) | mt-diet |
| [price_recovery.py · scoped_structured_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/price_recovery.py#L64) | ehealth, japan-net-clinic, kichijoji, light-online, light-visit, mil, modena |
| [dynamic_price.py · official_article_prices](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/dynamic_price.py#L32) | sururim-tenjin |
| [notice_corrections.py · CKK_NOTICE](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/notice_corrections.py#L2) | CKK_NOTICE |
| [notice_corrections.py · add_geunal_record](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/notice_corrections.py#L3) | geunal-osaka |
| [notice_corrections.py · apply_notice_corrections](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/notice_corrections.py#L25) | ckk |
| [notice_corrections.py · verify_notice_corrections](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/notice_corrections.py#L36) | ckk |
| [clinic_notices.py · CHANNELS](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/clinic_notices.py#L19) | baba, ckk, mirai-medical, mirai-medical-tokyo, ub-online |
| [clinic_notices.py · SEED](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/clinic_notices.py#L27) | aurelia, baba, ckk, mirai-medical, ub-online |
| [bulk_verify.py · choose](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/bulk_verify.py#L87) | found-92e31deb5f1d |
| [enrich_official.py · apply_confirmed_identity](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/enrich_official.py#L114) | found-92e31deb5f1d, found-9934ba42db54 |
| [enrich_official.py · run](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/enrich_official.py#L139) | found-92e31deb5f1d |
| [discover.py · ALIASES](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/discover.py#L46) | ckk, kakuyasu, koyomi, lapis-tenjin, monline, sdh, shinjuku-eki, silk-visit, sururim-tenjin, ub-online |
| [discover.py · KNOWN_DIRECTORY_SLUGS](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/discover.py#L58) | aurelia, baba, ehealth, fontana, japan-net-clinic, japan-web-clinic, koyomi, lapis-tenjin, mbcf, mil, mirai-medical, mirai-medical-tokyo, modena, okachi, sururim-tenjin, ub-online |
| [fix_5mg_price_units.py · SOURCES](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/fix_5mg_price_units.py#L27) | national-3ba16144280470, national-5a0014ff50fb32, national-74496af43d6b1b, national-a44a974e3df021, national-af1c31d0f63e16, national-bc39c46aff3977, national-f35b616276017d |
| [fix_5mg_price_units.py · verify_cases](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/fix_5mg_price_units.py#L66) | national-3ba16144280470, national-5a0014ff50fb32, national-74496af43d6b1b, national-a44a974e3df021, national-af1c31d0f63e16, national-bc39c46aff3977, national-f35b616276017d |
| [repair_sakai_price.py · CLINIC_ID](https://github.com/garimabi84-web/japan-mounjaro-tracker/blob/f6755f139e9589ee136217823e976eeb198deb62/repair_sakai_price.py#L19) | national-456f1e52068eb3 |

## 데이터 보존과 검증

원본 카탈로그, 검색 아카이브, 변경 기록, 관측 시각·출처, 압축된 의료기관 명부 및 기존 XLSX를 삭제하지 않습니다. 초기 PR은 운영 카탈로그를 수정하지 않습니다. 가격 갱신 시 이전 근거와 가격은 이력으로 보관하고, 수집 실패 시에는 마지막 관측이 유지됩니다. 옛 엑셀, CSV 및 모니터 JS는 판정 규칙을 공급하지 않습니다.

검증에는 기존 패키지·타 약제·가격 충돌 및 모바일/데스크톱 가시성 테스트, 도메인을 교체한 기존 표 사례 20개, 가격·처방·예약·배송 변경, 네트워크 실패, 브라우저 백업 및 실제 OCR 엔진 검사가 포함됩니다. 운영 배포 후 새 데이터·웹페이지 결과는 PR 실행 기록에서 확인합니다.

공식 X 계정의 모든 게시물이 공개 색인에 노출된다는 보장은 없습니다. 0건, 접근 오류 및 일부 성공을 개별 계정에 기록합니다. 등록부의 날짜는 해당 URL을 기록한 날짜이며 수수료·공급·예약 조건의 현재 유효일로 사용하지 않습니다.
