-- Cohort simulation index tuning for SSO schema.
-- Run as schema owner (SSO) or DBA with sufficient privileges.

-- 1) Main bottleneck: comorbidity_subgroup_sql in cohort simulation
--    Join pattern: DIAGNOSES_ICD d JOIN cohort_hadm ch ON ch.HADM_ID = d.HADM_ID
--    Filter pattern: UPPER(REPLACE(NVL(d.ICD_CODE,''),'.','')) LIKE 'prefix%'
CREATE INDEX SSO.IDX_DIAG_HADM_CODE_NORM
    ON SSO.DIAGNOSES_ICD (HADM_ID, UPPER(REPLACE(NVL(ICD_CODE, ''), '.', '')));

-- 2) Cohort filter pattern on PATIENTS:
--    ANCHOR_AGE >= :age_threshold and optional UPPER(TRIM(GENDER))='M'/'F'
CREATE INDEX SSO.IDX_PAT_AGE_GENDERN_SUBJ
    ON SSO.PATIENTS (ANCHOR_AGE, UPPER(TRIM(GENDER)), SUBJECT_ID);

-- 3) Cohort LOS filter pattern on ADMISSIONS:
--    (CAST(DISCHTIME AS DATE) - CAST(ADMITTIME AS DATE)) >= :los_threshold
CREATE INDEX SSO.IDX_ADM_LOS_EXPR
    ON SSO.ADMISSIONS ((CAST(DISCHTIME AS DATE) - CAST(ADMITTIME AS DATE)));

-- Optional: refresh table/index stats after index creation.
BEGIN
  DBMS_STATS.GATHER_TABLE_STATS(ownname => 'SSO', tabname => 'DIAGNOSES_ICD', cascade => TRUE);
  DBMS_STATS.GATHER_TABLE_STATS(ownname => 'SSO', tabname => 'PATIENTS', cascade => TRUE);
  DBMS_STATS.GATHER_TABLE_STATS(ownname => 'SSO', tabname => 'ADMISSIONS', cascade => TRUE);
END;
/

-- Verification queries
SELECT table_name, index_name, uniqueness
FROM all_indexes
WHERE owner = 'SSO'
  AND index_name IN (
    'IDX_DIAG_HADM_CODE_NORM',
    'IDX_PAT_AGE_GENDERN_SUBJ',
    'IDX_ADM_LOS_EXPR'
  )
ORDER BY table_name, index_name;

SELECT ic.table_name, ic.index_name, ic.column_position, ic.column_name, ie.column_expression
FROM all_ind_columns ic
LEFT JOIN all_ind_expressions ie
  ON ic.index_owner = ie.index_owner
 AND ic.index_name = ie.index_name
 AND ic.table_owner = ie.table_owner
 AND ic.table_name = ie.table_name
 AND ic.column_position = ie.column_position
WHERE ic.index_owner = 'SSO'
  AND ic.index_name IN (
    'IDX_DIAG_HADM_CODE_NORM',
    'IDX_PAT_AGE_GENDERN_SUBJ',
    'IDX_ADM_LOS_EXPR'
  )
ORDER BY ic.index_name, ic.column_position;
