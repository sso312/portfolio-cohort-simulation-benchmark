# 코호트 시뮬레이션 SQL 성능 비교 포트폴리오

## 1. 프로젝트 개요
- 개발 목적: 코호트 시뮬레이션 SQL의 인덱스 튜닝 전/후 성능을 정량 비교하고 재현 가능한 증거(쿼리, JSON, 비교 리포트)를 남긴다.
- 문제 정의: 코호트 시뮬레이션 SQL 중 `comorbidity_subgroup_sql`이 전체 실행 시간의 대부분을 차지했다.
- 해결 방식:
1. 기본 파라미터의 코호트 SQL 번들을 추출해 보관
2. 병목 조건(`JOIN/WHERE`) 기반 인덱스 설계
3. 동일 조건 `runs=3` median 기준 전/후 비교 자동화

## 2. 기술 스택
- 사용 언어: Python 3
- DB: Oracle
- 라이브러리: Python 표준 라이브러리(`argparse`, `json`, `statistics`, `time`, `pathlib`, `sys`)
- 기타 환경:
1. 파일 비교 모드: DB 연결 없이 JSON 비교 가능
2. 실측 모드: 원본 `text-to-sql/backend` 모듈 + Oracle 연결 필요

## 3. 파일 구조
```text
.
├─ compare_cohort_benchmark.py
├─ cohort_simulation_sql_default.sql
├─ cohort_index_tuning_sso.sql
├─ cohort_benchmark_before.json
├─ cohort_benchmark_after.json
└─ cohort_benchmark_compare.json
```

파일별 역할
- `compare_cohort_benchmark.py`: 전/후 벤치마크 JSON 비교 또는 after 실측 실행 후 비교표 생성
- `cohort_simulation_sql_default.sql`: 코호트 시뮬레이션 SQL 번들(기본 파라미터, 실제 코드 생성본)
- `cohort_index_tuning_sso.sql`: 병목 완화를 위한 인덱스 생성/검증 SQL
- `cohort_benchmark_before.json`: 인덱스 적용 전 기준값
- `cohort_benchmark_after.json`: 인덱스 적용 후 실측값
- `cohort_benchmark_compare.json`: 전/후 차이 및 개선율 결과

## 4. 주요 로직 설명
### 4.1 코호트 시뮬레이션 SQL 번들
- 파일: `cohort_simulation_sql_default.sql`
- 포함 쿼리:
1. `metrics_sql`
2. `age_subgroup_sql`
3. `gender_subgroup_sql`
4. `comorbidity_subgroup_sql`
5. `life_table_sql`
- 생성 기준 파라미터: `readmit_days=30`, `age_threshold=65`, `los_threshold=7`, `gender=all`, `icu_only=false`, `entry_filter=all`, `outcome_filter=all`

### 4.2 병목 지점과 인덱스 적용 이유
- 병목 SQL: `comorbidity_subgroup_sql`
- 병목 구간(핵심):
1. `DIAGNOSES_ICD d JOIN (SELECT DISTINCT HADM_ID FROM cohort) ch ON ch.HADM_ID = d.HADM_ID`
2. `UPPER(REPLACE(NVL(d.ICD_CODE, ''), '.', '')) LIKE 'prefix%'` 패턴의 다중 플래그 계산
- 병목 원인:
1. 대용량 `DIAGNOSES_ICD` 스캔 + 그룹화 비용
2. 문자열 정규화 함수가 포함된 조건으로 일반 인덱스 활용 제한

적용한 인덱스 (파일: `cohort_index_tuning_sso.sql`)
```sql
CREATE INDEX SSO.IDX_DIAG_HADM_CODE_NORM
    ON SSO.DIAGNOSES_ICD (HADM_ID, UPPER(REPLACE(NVL(ICD_CODE, ''), '.', '')));

CREATE INDEX SSO.IDX_PAT_AGE_GENDERN_SUBJ
    ON SSO.PATIENTS (ANCHOR_AGE, UPPER(TRIM(GENDER)), SUBJECT_ID);

CREATE INDEX SSO.IDX_ADM_LOS_EXPR
    ON SSO.ADMISSIONS ((CAST(DISCHTIME AS DATE) - CAST(ADMITTIME AS DATE)));
```

실행계획 근거(적용 후 관측)
1. `INDEX FAST FULL SCAN | IDX_DIAG_HADM_CODE_NORM`
2. `INDEX RANGE SCAN | IDX_PAT_AGE_GENDERN_SUBJ`

## 5. 실행 방법
사전 준비
- Python 3.x

A. 저장된 전/후 결과만 비교 (DB 불필요)
```bash
python compare_cohort_benchmark.py \
  --before-json cohort_benchmark_before.json \
  --after-json cohort_benchmark_after.json \
  --save-compare-json cohort_benchmark_compare.json
```

B. after 결과를 실측으로 재생성 (DB 필요)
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
- 반복: `runs=3`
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
1. `metrics_sql`, `life_table_sql`은 변동성이 있어 통계 갱신 주기/플랜 안정화 점검 필요
2. `runs` 확장(예: 10회 이상)과 p95 지표 추가로 신뢰도 향상
- 확장 방향:
1. 인덱스 조합별 A/B 자동 실험 파이프라인
2. 실행계획(`DBMS_XPLAN`)과 성능 지표를 함께 버전 관리
3. CI에 성능 회귀 테스트 임계치 적용
