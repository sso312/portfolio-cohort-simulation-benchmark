# 코호트 시뮬레이션 SQL 성능 비교 포트폴리오

## 1. 프로젝트 개요
- 개발 목적: 코호트 시뮬레이션 SQL의 인덱스 튜닝 전/후 성능을 정량 비교하고, 재현 가능한 비교 산출물을 제공한다.
- 문제 정의: 코호트 시뮬레이션에서 특정 SQL(`comorbidity_subgroup_sql`)이 전체 응답 시간을 지배하는 병목이었다.
- 해결 방식: 동일 파라미터, 동일 SQL 키 세트, 동일 반복 횟수(`runs=3`)로 전/후 결과를 JSON으로 기록하고 비교 스크립트로 표준화된 비교표를 생성했다.

## 2. 기술 스택
- 사용 언어: Python 3
- DB: Oracle (실측 생성 시)
- 라이브러리: Python 표준 라이브러리(`argparse`, `json`, `statistics`, `time`, `pathlib`, `sys`)
- 기타 환경:
  - 전/후 JSON 비교 모드: DB 불필요
  - 실측 모드(`--after-json` 생략): 원본 `text-to-sql/backend` 모듈 및 Oracle 연결 환경 필요

## 3. 파일 구조
```text
.
├─ compare_cohort_benchmark.py
├─ cohort_benchmark_before.json
├─ cohort_benchmark_after.json
└─ cohort_benchmark_compare.json
```

파일별 역할
- `compare_cohort_benchmark.py`: 전/후 벤치마크 JSON을 읽거나(after JSON 없으면 실측 수행) median 기반 비교표와 비교 JSON 생성.
- `cohort_benchmark_before.json`: 인덱스 적용 전 기준 벤치마크 결과(기준선).
- `cohort_benchmark_after.json`: 인덱스 적용 후 벤치마크 결과.
- `cohort_benchmark_compare.json`: 전/후 결과를 합산/차이/개선율로 정규화한 비교 산출물.

## 4. 주요 로직 설명
1. 입력 파싱
- `--before-json`은 필수.
- `--after-json`이 있으면 파일 비교, 없으면 실측 수행.

2. 실측 경로(`--after-json` 미지정)
- `CohortParams`와 `_cohort_sql_bundle`로 SQL 세트 생성.
- SQL 키(`metrics_sql`, `age_subgroup_sql`, `gender_subgroup_sql`, `comorbidity_subgroup_sql`, `life_table_sql`)를 각 `runs` 횟수만큼 실행.
- 각 SQL의 `timings_ms`, `median_ms`, `mean_ms`, `row_counts`를 수집.

3. 비교 계산
- `delta_ms = after_median_ms - before_median_ms`
- `improvement_pct = ((before - after) / before) * 100`
- SQL별 결과와 전체 합계(총 median)를 함께 계산.

4. 출력
- Markdown 표 출력
- 비교 JSON 출력 및 선택 저장(`--save-compare-json`)

## 5. 실행 방법
사전 준비
- Python 3.x

A. 저장된 전/후 결과만 비교(DB 불필요)
```bash
python compare_cohort_benchmark.py \
  --before-json cohort_benchmark_before.json \
  --after-json cohort_benchmark_after.json \
  --save-compare-json cohort_benchmark_compare.json
```

B. after를 실측으로 새로 생성(원본 백엔드/DB 환경 필요)
```bash
python compare_cohort_benchmark.py \
  --before-json cohort_benchmark_before.json \
  --runs 3 \
  --save-after-json cohort_benchmark_after.json \
  --save-compare-json cohort_benchmark_compare.json
```

## 6. 실행 전/후 결과 비교
실험 조건
- 파라미터: `readmit_days=30`, `age_threshold=65`, `los_threshold=7`, `gender=all`, `icu_only=false`, `entry_filter=all`, `outcome_filter=all`
- 반복 횟수: `runs=3`
- 지표: SQL별 `median_ms`

핵심 상태 변화

| 구분 | 실행 전 | 실행 후 |
|------|--------|--------|
| 비교 대상 SQL 수 | 5개 | 5개 |
| 총 median 시간 | 7220.40 ms | 5963.31 ms |
| 총 시간 차이 | - | -1257.09 ms |
| 총 개선율 | - | 17.41% 개선 |
| 주요 병목 SQL | `comorbidity_subgroup_sql` 4715.80 ms | `comorbidity_subgroup_sql` 3481.84 ms |

SQL별 상세 결과

| SQL Key | Before (ms) | After (ms) | delta_ms | improvement_pct |
|---|---:|---:|---:|---:|
| metrics_sql | 883.60 | 887.15 | 3.55 | -0.40% |
| age_subgroup_sql | 607.70 | 585.09 | -22.61 | 3.72% |
| gender_subgroup_sql | 638.90 | 612.41 | -26.49 | 4.15% |
| comorbidity_subgroup_sql | 4715.80 | 3481.84 | -1233.96 | 26.17% |
| life_table_sql | 374.40 | 396.82 | 22.42 | -5.99% |

## 7. 성능 및 개선 포인트
- 개선 가능 부분:
  - `metrics_sql`, `life_table_sql`은 소폭 악화 구간이 있어 실행계획 고정/통계 갱신 주기/메모리 설정 점검 필요.
  - 동일 조건에서 `runs`를 10 이상으로 늘려 분산(표준편차) 기반 신뢰구간을 추가하면 신뢰도 상승.
- 확장 방향:
  - 비교 리포트를 HTML/PNG로 자동 산출해 배포 문서화.
  - 인덱스 세트별 A/B 실험(인덱스 조합별) 자동화.
  - CI 파이프라인에 성능 회귀 테스트를 연동해 임계치 초과 시 실패 처리.
