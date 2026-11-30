export type Channel = "organic" | "sponsored";
export type QueryId = "cells" | "observations" | "known_products" | "source_attempts";
export type CellState =
  | "complete"
  | "partial"
  | "missing"
  | "soft_fail_resolved"
  | "genuine_empty";
export type Depth = "first_screen" | "full_search";

export interface Ratio {
  value: number | null;
  numerator: number;
  denominator: number;
}

export interface QueryRef {
  id: "cells" | "observations" | "known_products" | "source_attempts";
  sql: string;
  params: Array<string | number | boolean | null>;
}

export interface QueryPage extends QueryRef {
  rows: Array<Record<string, string | number | boolean | null>>;
  total_rows: number;
  offset: number;
  limit: number;
  next_offset: number | null;
}

export interface EvidenceResponse {
  scope: Scope;
  query: QueryPage;
  warnings: string[];
}

export interface Scope {
  start: string;
  end: string;
  city: string | null;
  stores: string[];
  keywords: string[];
  depth: Depth;
}

export interface Filters {
  start?: string;
  end?: string;
  city?: string;
  stores?: string[];
  keywords?: string[];
  depth?: Depth;
}

export interface StoreOption {
  store_id: string;
  canonical_id: string;
  name: string;
  city: string;
}

export interface KeywordOption {
  keyword: string;
  monthly_searches: number;
}

export interface Catalogs {
  dataset_start: string;
  dataset_end: string;
  cities: string[];
  stores: StoreOption[];
  keywords: KeywordOption[];
}

export interface ChannelMetrics {
  slot_share: Ratio;
  presence: Ratio;
  eligible_cells: number;
  evidence: QueryRef;
}

export interface Visibility {
  organic: ChannelMetrics;
  sponsored: ChannelMetrics;
}

export interface Coverage {
  expected: number;
  states: Partial<Record<CellState, number>>;
  first_screen_cells: number;
  full_search_cells: number;
  first_screen_weight: Ratio;
  full_search_weight: Ratio;
}

export interface DayMetrics {
  day: string;
  visibility: Visibility;
  coverage: Coverage;
}

export interface Comparison {
  start: string;
  end: string;
  matched_cells: number;
  previous: Visibility;
  current: Visibility;
  organic: { slot_share_delta: number | null; presence_delta: number | null };
  sponsored: { slot_share_delta: number | null; presence_delta: number | null };
}

export interface Loss {
  store_id: string;
  keyword: string;
  channel: Channel;
  previous: Ratio;
  current: Ratio;
  previous_count: number;
  current_count: number;
  count_delta: number;
  previous_presence: number;
  current_presence: number;
  presence_delta: number;
  weighted_slot_loss: number;
  evidence: QueryRef;
}

export interface Observation {
  cell_id: number;
  store_id: string;
  keyword: string;
  day: string;
  status: CellState;
  first_screen: number;
  full_search: number;
  monthly_searches: number;
  page: number;
  position: number;
  product_id: string;
  title: string;
  brand: string;
  price: number;
  mrp: number;
  in_stock: number;
  sponsored: number;
  attempt_id: number;
}

export interface Stock {
  store_id: string;
  day: string;
  product_id: string;
  title: string;
  state: "conflict" | "in_stock" | "out_of_stock" | "unknown";
  observations: Observation[];
}

export interface Competitor {
  brand: string;
  channel: Channel;
  previous: Ratio;
  current: Ratio;
  weighted_slot_gain: number;
  slot_changes: Array<{
    store_id: string;
    keyword: string;
    position: number;
    from_day: string;
    to_day: string;
    previous_brand: string | null;
    current_brand: string | null;
    previous_attempt_id: number | null;
    current_attempt_id: number | null;
  }>;
  slot_share_delta: number | null;
  evidence: QueryRef;
}

export interface Dashboard {
  scope: Scope;
  catalogs: Catalogs;
  coverage: Coverage;
  visibility: Visibility;
  daily_trend: DayMetrics[];
  comparison: Comparison;
  losses: Loss[];
  stock: Stock[];
  competitor_movement: Competitor[];
  evidence: QueryRef[];
  formulas: Record<string, string>;
  warnings: string[];
}

export interface QuestionIntent {
  intent: string;
  period: string;
  start: string | null;
  end: string | null;
  city_mode: string;
  stores_mode: string;
  keywords_mode: string;
  city: string | null;
  stores: string[];
  keywords: string[];
  depth: Depth | null;
  channel: "both" | Channel;
  grouping: string;
  metric: "slot_share" | "presence";
  clarification: string | null;
}

export interface AnswerResult {
  group: string;
  scope: Scope;
  coverage: Coverage;
  visibility: Visibility | null;
  comparison: Comparison | null;
  losses: Loss[] | null;
  stock: Stock[] | null;
  competitor_movement: Competitor[] | null;
  total_rows: number | null;
  truncated: boolean;
}

export interface AskResponse {
  status: "answered" | "clarification";
  answer: string;
  scope: Scope;
  intent: QuestionIntent | null;
  results: AnswerResult[];
  evidence: QueryPage[];
  source_attempt_ids: number[];
  source_attempts_total: number;
  formulas: Record<string, string>;
  warnings: string[];
}

export interface ApiError {
  error?: { code?: string; message?: string; fields?: string[] };
}
