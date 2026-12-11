# model — 연구 모형(DFMBA 10차 월세 예측) 운영 코드

노경수 님의 DFMBA 연구(`ksroh1913/DFMBA` final-model-v4, 커밋 `ee2d0be`) 10차 모형을 이 저장소로 옮긴 것이다.
연구 저장소처럼 원자료를 따로 모으지 않고, 서비스가 매일 갱신하는 **지표 패널**(`/indicators/bundle?set=all`)을 입력으로 쓴다.
전체 설계와 단계는 [docs/연구모형-이식-설계.md](../docs/연구모형-이식-설계.md).

**지금 단계: 이식 완료(1~6단계, 2026-12-07)** — 패널로 연구와 같은 모형 입력표(17개 시도 × 결정월, 타깃 8열 + 설명변수 47열)를 만들고,
연구와 같은 방법으로 백테스트와 최신 결정월의 3·6개월 예측을 내 결과 파일(JSON·CSV)로 쓴다.
GitHub Actions(`model-forecast.yml`)가 매일 돌려 입력표가 바뀐 날만 학습하고, 결과를 서비스 API(`/ai/forecast/research*`)에 올린다.
화면은 예측 지표(`/forecast`, `web/src/pages/ForecastResearch.tsx`)이고, 2026-12-07부터 홈 · 지역별 동향 · 지역 비교 · 보고서 · 묻기의 예측도 모두 이 결과다.
사이트 소개(About)의 '어떤 자료를 쓰나 › 예측은 어떻게 계산하나'와 '만든 사람과 주소'에 원 연구를 밝힌다.

## 실행

```
pip install -r model/requirements.txt
python -m model.run                               # 운영 API 의 번들 → model-output/
python -m model.run --bundle 번들.json.gz --out 폴더 --decision-month 2026-09
python -m model.run --values 모형입력표.csv        # 입력표를 직접 넣기(연구 입력표로 재현 확인)
```

Windows 는 `PYTHONUTF8=1` 을 붙인다. 12코어 PC 에서 7분 안팎(3·6개월 백테스트 각 60여 결정월 × 매달 재학습).
출력: `forecast.json`(형식 `khmi-research-forecast/1`), `backtest_h3.csv`·`backtest_h6.csv`(지역 × 평가 결정월의 개별·앙상블 예측과 정답),
`inputs.csv`(이번에 쓴 입력표). 입력표 지문(`source.input_sha256`)이 같으면 결과도 같다.

### 운영 (GitHub Actions `model-forecast.yml`, 매일 10:30 KST)

```
python -m model.run --bundle https://API/indicators/bundle?set=all --api https://API     # 토큰: 환경변수 POLICY_ADMIN_TOKEN
python -m model.upload model-output --api https://API                                   # 결과 폴더만 다시 올리기
```

- `--api` 를 주면 입력표를 만든 뒤 `GET /ai/forecast/research/meta` 의 지문과 비교해 **같으면 학습하지 않고 끝낸다**(`skipped.json`, 몇 초).
  다르면 학습·예측하고 `POST /ai/forecast/research/runs` 로 올린다. `--force` 는 지문이 같아도 다시 학습한다.
- 서버는 점검용(`--quick`) 결과, 17개 시도·기간이 맞지 않는 결과, 결정월에 몰랐던 정답이 섞인 백테스트를 거절하고(422),
  화면보다 이른 결정월은 409 로 막는다. 되돌릴 때만 `python -m model.upload 폴더 --api … --force`.
- 비밀값은 지표 수집과 같은 `POLICY_API_BASE_URL`·`POLICY_ADMIN_TOKEN` 뿐이다. DB 에 직접 쓰지 않는다.
- 수동 실행(Actions → Research model forecast → Run workflow): `force`(지문이 같아도 다시 학습), `quick`(나무 100개, 올리지 않고 artifact 만).
  결과 폴더는 매번 artifact(`model-output`, 30일)로 남는다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `features.csv` | 설명변수 47개 명세: 패널 계열, 변환, 공표시차, 보완 자료를 쓰는 끝 달 등. 연구 `docs/전처리결정로그_10차.csv` 의 '결정' 행을 옮긴 것 |
| `panel.py` | 번들(API 주소·저장한 .json/.json.gz)을 읽어 계열을 '기간 × 지역' 표로 꺼낸다 |
| `transforms.py` | 변환 규칙(연구 `variable_card.candidates`, `model_sheet._stepfill_monthly` 중 10차에 쓰인 것) |
| `inputs.py` | 입력표 만들기. `python -m model.inputs [번들] --out 입력표.csv` |
| `rolling.py` | 학습: 결정월마다 정답이 확정된 직전 4년으로 AR·RF·ET·XGB 를 다시 맞추고 E1·E2 를 낸다(연구 `rolling_models.py`) |
| `drivers.py` | 동인별 기여도: E2 변화율 예측을 TreeSHAP(정확한 Shapley 값)으로 6개 동인 · 자기 추세 · 지역 특성으로 나눈다. 과거(백테스트 결정월마다)와 최신 예측, 전국(시도 기여의 가중합). 결과 JSON 의 `drivers` 칸 → `GET /ai/forecast/research/drivers` → 홈 KHMI Insight '부동산 가격 동인' |
| `predict.py` | 백테스트 요약, 공개 규칙, 80% 범위, 경보, 최근값 채우기 → 결과 JSON(연구 `predict_latest.py`) |
| `run.py` | 실행 진입점: 번들 → 입력표 → (`--api`: 지문이 같으면 건너뜀) → 예측 → 결과 파일 → (`--api`: 올리기) |
| `upload.py` | 결과 폴더를 `POST /ai/forecast/research/runs` 로 올린다(5xx·연결 오류는 다시 시도, 4xx 는 바로 실패) |
| `data/supplement.csv` | 패널에 없는 기간·변수(아래). `tools/build_supplement.py` 가 만든다. **손으로 고치지 않는다** |
| `data/v078_ltv_dsti.csv` | LTV·DSTI 규제 변경 달(V078). **사람이 관리한다**(아래) |
| `tools/build_supplement.py` | DFMBA 체크아웃에서 `supplement.csv` 를 다시 만든다. 운영에는 필요 없다 |

## 입력 자료 세 가지

1. **지표 패널** — 47개 중 44개 변수. 2016-01부터이고 Open API 로 받는 변수는 매일 새 달이 붙는다.
2. **`data/supplement.csv`**(고정) — 연구 원자료에서 한 번 뽑아 둔 값.
   - 2016-01 이전(2010-01~2015-12): 2014-01 결정월부터 12개월 변화·공표시차를 연구와 같게 계산하려고.
   - 패널에 없는 변수: V024(서울 구 신축허가 합계, 연), V077(임대주택 공급, 연) — 둘 다 2024년까지.
   - V074(도시 2인 이상 가구 소득) 2019년까지: 패널의 연결 계열은 2019년에 구계열을 써서 연구(2019Q1부터 신계열)와 다르다.
     2020년부터는 패널 값을 겹치는 기간 비율로 맞춰 이어 쓴다(`features.csv` 의 `rescale`).
   - 타깃 V001(월세통합가격지수, 구지수 연결) 2016-01 이전.
3. **`data/v078_ltv_dsti.csv`**(사람이 관리) — 규제 변경 달만 적는다(강화 +1, 완화 −1, LTV·DSTI 따로). 첫 줄 `checked_through` 까지는 적지 않은 달이 0, 그 뒤는 빈칸이다.

## 연구 입력표와 맞춰 본 결과

`tests/model/test_inputs.py` 가 고정 번들(2026-12-06)로 만든 표를 연구 `모형입력표_10차_values.csv` 와 칸마다 비교한다(상대·절대 오차 1e-6).
타깃 8열과 설명변수 33개는 2014-01~2026-09 전 구간이 같다. 나머지 차이는 코드가 아니라 자료 쪽이다.

| 변수 | 다른 결정월 | 이유 |
|---|---|---|
| V021·V022·V023 | 2025-02~ | 주택건설실적 최근 월 개정(12개월 합이라 1년에 걸쳐 번짐) |
| V047 | 2020-05~ | 한국은행 가계신용 소급 개정(최대 0.9%) |
| V069 · V070 · V046 | 2025-10~ · 2026-02~ · 2026-09 | 한국은행·관세청 최근 값 개정 |
| V006 · V007 | 2026-06~ | 실거래 지연 신고분 |
| V012 | 2026-08~ | 연구 원자료의 광주·전남 최근 두 달이 0 |
| V038 | 2026-08 | 연구 원자료 세종 2026-07 미분양이 3716(패널 43) |
| V060 | 2026-09 | 대출태도 2026Q3 갱신(−11 → −17) |
| V066 · V074 | 2016~2021 일부 | 패널에 반올림해 둔 연결 계열(상대오차 0.03% · 0.001% 이하) |

패널이 연구 자료보다 새로워 연구 쪽이 비어 있던 칸(2026-04 결정월 이후)은 서비스 쪽에 값이 있다.

## 연구 결과와 맞춰 본 결과(학습·예측)

- 연구 입력표를 넣으면 DFMBA `predict_latest.py`(`bb127e3`) 결과와 같다: 백테스트 2,193행 모든 열(XGB 만 2e-7 이하), 공개·변화율·범위·확률·경보 모두.
- 서비스 패널(번들 2026-12-06)로 결정월 2026-09 를 돌리면 지역별 변화율이 연구와 평균 0.02%p(3개월)·0.04%p(6개월), 최대 0.09%p 다르다(자료 개정분).
  공개 지역은 같고 6개월 급등 경보만 대전 하나가 다르다(확률 0.525 vs 0.467).
- 2026-07 광주·전남 통합 뒤 두 지역 값이 따로 나오지 않는 변수가 6개(V021~V023, V035, V036, V038)였다.
  - V035·V036·V038(R-ONE)은 수집기가 광주 5개 구 합계와 '통합 − 광주'로 복원해 패널에 두 지역 값이 그대로 있다.
  - V021~V023(KOSIS 주택건설)은 통합값만 나온다. `panel.load_bundle` 이 API 에서 번들과 함께 `GET /indicators/{변수}?regions=전남광주` 를 받아
    `inputs.split_gj` 가 통합 전 12개월(2025-07~2026-06) 두 지역 합계 중 광주 비중으로 나눈다(두 지역 값이 이미 있는 달은 그대로).
    나눈 변수·비중·달은 `forecast.json` 의 `source.gj_split` 에 남는다. 통합값이 아직 없으면 나누지 않고 비워 둔다
    (최근값 채우기 3개월 → 그 뒤는 학습창 중앙값).

## 관리할 것

- **V078**: 금융위 등 규제 발표를 보고 바뀐 달을 한 줄 추가하고, 확인한 달까지 `checked_through` 를 올린다(바뀐 게 없어도 날짜는 올린다).
  올리지 않으면 그 뒤 결정월의 V078 이 비어 예측 단계의 '최근값 유지(최대 3개월)'에 걸린다.
- **V024·V077**: 연 1회 공표. 새해 값이 나오면 DFMBA 원자료를 갱신하고 `supplement.csv` 를 다시 만들거나, 패널 수집에 넣는다(후속 과제).
- **보완 자료 다시 만들기**(DFMBA 체크아웃과 그 requirements 필요):

  ```
  python model/tools/build_supplement.py <DFMBA 경로>
  ```

  출처 커밋은 `supplement.csv` 첫 줄에 남는다. `v078_ltv_dsti.csv` 는 없을 때만 새로 만들고, 있으면 건드리지 않는다.

## 테스트

```
pip install -r model/requirements.txt pytest
python -m pytest tests/model -q
```

- `test_inputs.py`: 입력표 대조(위 표).
- `test_rolling.py`: 연구 입력표를 그대로 넣었을 때 결정월 2023-06·2025-12 의 개별 모형(AR·RF·ET·XGB) 예측과 확률이
  연구 결과(`모형결과_10차/predictions_h3·h6.csv`, 학습창 4년)와 1e-6 안에서 같은지, 공개 규칙·범위·최근값 채우기가 맞는지.
  scikit-learn·xgboost 가 없으면 건너뛴다. 버전이 `requirements.txt` 와 다르면 트리 예측이 달라질 수 있다.
- `test_upload.py`: 올릴 줄 만들기(저장 열만, NaN → null), 다시 시도 규칙, `--api` 의 건너뛰기. 네트워크는 쓰지 않는다.

고정 자료(`tests/model/fixtures/`)는 `python tests/model/make_fixtures.py <번들> <DFMBA 경로>` 로 다시 만든다. 바꾸면 테스트의 `REVISED` 표도 다시 확인한다.
연구 입력표는 파일 글자를 그대로 압축해 둔다 — CSV 를 읽고 다시 쓰면 마지막 자리가 바뀔 수 있고, 그것만으로 트리 분할이 달라진다.
