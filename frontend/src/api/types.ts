export interface DatasetSummary {
  id: string;
  name: string;
  original_filename: string;
  file_size_bytes: number;
  encoding: string;
  delimiter: string;
  row_count: number;
  col_count: number;
  cleaned_row_count: number | null;
  cleaned_col_count: number | null;
  has_cleaned_version: boolean;
  status: string;
  source_type?: string;
  source_file_id?: string | null;
  source_url?: string | null;
  checksum_sha256?: string | null;
  is_default?: boolean;
  last_synced_at?: string | null;
  last_sync_error?: string | null;
  cache_status?: string;
  created_at: string;
  updated_at: string;
}

export interface DefaultDatasetStatus {
  status: 'idle' | 'initializing' | 'ready' | 'degraded' | 'error';
  stage: string;
  stage_index: number;
  stages: string[];
  message: string;
  dataset_id: string | null;
  source_type: string;
  file_id: string;
  source_url: string;
  filename: string | null;
  row_count: number | null;
  col_count: number | null;
  checksum_sha256: string | null;
  cache_status: string;
  stale: boolean;
  error: string | null;
  last_synced_at: string | null;
}

export interface ActiveDatasetResponse {
  active_dataset_id: string | null;
  dataset: DatasetSummary | null;
  status: 'idle' | 'initializing' | 'ready' | 'degraded' | 'error';
  initialization: DefaultDatasetStatus;
}

export interface ColumnProfile {
  name: string;
  raw_dtype: string;
  inferred_dtype: 'numerical' | 'categorical' | 'datetime' | 'text' | 'identifier' | 'constant' | string;
  missing_count: number;
  missing_pct: number;
  unique_count: number;
  uniqueness_ratio: number;
  is_constant: boolean;
  invalid_values_count: number;
  invalid_reasons: string[];
  outlier_iqr_count: number;
  outlier_zscore_count: number;
  sensitive_pii: boolean;
  pii_reason: string;
  numeric_summary: {
    mean: number;
    median: number;
    std: number;
    min: number;
    max: number;
  } | null;
  sample_values: string[];
  top_values: { value: string; count: number }[];
}

export interface DatasetProfile {
  row_count: number;
  col_count: number;
  duplicate_row_count: number;
  duplicate_row_pct: number;
  missing_rows_count: number;
  total_missing_cells: number;
  completeness_pct: number;
  quality_score: number;
  type_groups: Record<string, string[]>;
  constant_columns: string[];
  pii_columns: string[];
  total_outliers_iqr: number;
  total_invalid_values: number;
  columns: ColumnProfile[];
}

export interface ColumnMappingItem {
  column_name: string;
  semantic_role: string;
  confidence: string;
  confirmed: boolean;
  inferred_dtype: string;
  rationale: string;
}

export interface TargetCandidate {
  column_name: string;
  confidence: string;
  score: number;
  inferred_dtype: string;
  unique_count: number;
  rationale: string;
}

export interface DatasetDetailResponse {
  dataset: DatasetSummary;
  profile: DatasetProfile;
  cleaned_profile: DatasetProfile | null;
  mappings: ColumnMappingItem[];
  target_candidates: TargetCandidate[];
}

export interface GlobalFilterParams {
  dataset_version: 'original' | 'cleaned';
  date_column: string | null;
  date_start: string | null;
  date_end: string | null;
  filters: Record<string, string[]>;
  csat_min: number | null;
  csat_max: number | null;
  search_text: string | null;
}

export interface AvailableFiltersResponse {
  date_columns: { column: string; min_date: string; max_date: string }[];
  categorical_filters: {
    column: string;
    role: string;
    label: string;
    options: { value: string; count: number }[];
  }[];
  csat_range: {
    column: string;
    min: number;
    max: number;
    unique_values: number[];
  } | null;
}

export interface CleaningStepItem {
  id: string;
  step_order: number;
  operation: string;
  params: Record<string, unknown>;
  summary: {
    operation: string;
    rows_before: number;
    rows_after: number;
    rows_delta: number;
    cols_before: number;
    cols_after: number;
    cols_delta: number;
    missing_before: number;
    missing_after: number;
    missing_delta: number;
    leakage_safe_for_ml: boolean;
    details: string[];
  };
  leakage_safe_for_ml: boolean;
  created_at: string;
}

export interface CleaningHistoryResponse {
  dataset_id: string;
  original: {
    row_count: number;
    col_count: number;
    completeness_pct: number;
    duplicate_row_count: number;
    quality_score: number;
  };
  cleaned: {
    exists: boolean;
    row_count: number;
    col_count: number;
    completeness_pct: number;
    duplicate_row_count: number;
    quality_score: number;
  };
  steps: CleaningStepItem[];
}

export interface MLModelRun {
  id: string;
  dataset_id: string;
  dataset_version: string;
  algorithm: string;
  display_name: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  progress_pct: number;
  target_column: string;
  target_mapping: {
    mode: 'direct' | 'binned';
    bins?: { label: string; min: number; max: number; include_min: boolean; include_max: boolean }[];
  };
  feature_columns: string[];
  config: Record<string, unknown>;
  leakage_report: Record<string, unknown>;
  metrics: {
    evaluated_on: string;
    train_rows: number;
    test_rows: number;
    split_strategy_used: string;
    accuracy: number;
    precision_macro: number;
    recall_macro: number;
    f1_macro: number;
    precision_weighted: number;
    recall_weighted: number;
    f1_weighted: number;
    roc_auc: number | null;
    class_names: string[];
    confusion_matrix: number[][];
    classification_report: Record<string, { precision: number; recall: number; 'f1-score': number; support: number }>;
    cv: {
      folds: number;
      mean_f1_macro: number | null;
      std_f1_macro: number | null;
      mean_accuracy: number | null;
      fold_f1_scores: number[];
    };
    tuned_params: Record<string, unknown>;
  };
  explainability: {
    native_importance: { feature: string; importance: number }[];
    permutation_importance: { feature: string; importance_mean: number; importance_std: number }[];
    attribution_summary: { feature: string; mean_abs_attribution: number }[];
    attribution_method: string;
    causation_disclaimer: string;
  };
  duration_seconds: number | null;
  is_selected: boolean;
  selection_reason: string;
  error_message: string | null;
  created_at: string;
}
