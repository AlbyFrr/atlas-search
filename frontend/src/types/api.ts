// Types mirror the FastAPI response schemas (backend/app/schemas).

export type Mode = "and" | "or";
export type Ranking = "bm25" | "tfidf" | "semantic" | "hybrid";

export interface TermExplanation {
  term: string;
  df: number;
  idf: number;
  tf_title: number;
  tf_description: number;
  tf_body: number;
  weighted_tf: number;
  contribution: number;
}

export interface RankingExplanation {
  algorithm: Ranking;
  k1: number | null;
  b: number | null;
  title_boost: number;
  description_boost: number;
  phrase_bonus: number;
  matched_phrases: string[];
  semantic_score: number | null;
  semantic_backend: string | null;
  terms: TermExplanation[];
}

export interface SearchResult {
  id: number;
  title: string;
  url: string;
  domain: string;
  description: string;
  snippet: string;
  score: number;
  highlight_terms: string[];
  explanation: RankingExplanation | null;
  content_length: number;
  indexed_at: string | null;
  last_crawled_at: string;
}

export interface PaginationMeta {
  page: number;
  page_size: number;
  total_results: number;
  total_pages: number;
  has_previous: boolean;
  has_next: boolean;
}

export interface SearchResponse {
  query: string;
  mode: Mode;
  ranking: Ranking;
  results: SearchResult[];
  total_results: number;
  page: number;
  page_size: number;
  total_pages: number;
  execution_time_ms: number;
  pagination: PaginationMeta;
  terms: string[];
  warning: string | null;
  semantic_backend: string | null;
  indexed_documents: number;
}

export interface SuggestItem {
  term: string;
  df: number;
}

export interface SuggestResponse {
  query: string;
  suggestions: SuggestItem[];
}

export interface HealthResponse {
  status: string;
  version: string;
  database: string;
  environment: string;
  time: string;
  indexed_documents: number;
  semantic_backend: string;
}

export interface DocumentStats {
  total: number;
  indexed: number;
  duplicates: number;
  domains: number;
  avg_body_tokens: number;
}

export interface IndexStats {
  terms: number;
  postings: number;
  index_version: number;
  avg_weighted_length: number;
  title_boost: number;
  description_boost: number;
}

export interface CrawlerStats {
  total_jobs: number;
  running_jobs: number;
  completed_jobs: number;
  stopped_jobs: number;
  failed_jobs: number;
  pages_fetched: number;
  pages_indexed: number;
  pages_failed: number;
  pages_skipped: number;
  last_crawl_at: string | null;
}

export interface LatencyStats {
  avg_ms: number;
  p50_ms: number;
  p95_ms: number;
  max_ms: number;
  samples: number;
}

export interface TopQuery {
  query: string;
  count: number;
  avg_results: number;
}

export interface RecentSearch {
  query: string;
  result_count: number;
  latency_ms: number;
  mode: string;
  ranking: string;
  created_at: string;
}

export interface SearchStats {
  total_queries: number;
  queries_today: number;
  zero_result_queries: number;
  latency: LatencyStats;
  top_queries: TopQuery[];
  recent_searches: RecentSearch[];
}

export interface DomainDocumentCount {
  domain: string;
  documents: number;
}

export interface RecentDocument {
  id: number;
  title: string;
  url: string;
  domain: string;
  crawl_status: string;
  indexed_at: string | null;
  last_crawled_at: string;
}

export interface RecentJob {
  id: number;
  status: string;
  seed_urls: string[];
  pages_fetched: number;
  pages_indexed: number;
  pages_failed: number;
  created_at: string;
  finished_at: string | null;
}

export interface SemanticStatus {
  enabled: boolean;
  requested_model: string | null;
  backend: string;
  neural: boolean;
}

export interface StatsResponse {
  documents: DocumentStats;
  index: IndexStats;
  crawler: CrawlerStats;
  search: SearchStats;
  domains: DomainDocumentCount[];
  recent_documents: RecentDocument[];
  recent_jobs: RecentJob[];
  semantic: SemanticStatus;
  analytics_enabled: boolean;
  generated_at: string;
}

export interface LoginResponse {
  token: string;
  token_type: string;
  expires_at: number;
  username: string;
}

export interface AdminSessionInfo {
  username: string;
  expires_at: number;
}

export interface AllowedDomainsResponse {
  allowed_domains: string[];
  max_pages_limit: number;
  max_depth_limit: number;
  crawler_user_agent: string;
}

export interface CrawlJobCreate {
  seed_urls: string[];
  allowed_domains?: string[];
  max_depth: number;
  max_pages: number;
  start?: boolean;
}

export interface CrawlJob {
  id: number;
  seed_urls: string[];
  allowed_domains: string[];
  max_depth: number;
  max_pages: number;
  status: string;
  pages_fetched: number;
  pages_indexed: number;
  pages_unchanged: number;
  pages_duplicate: number;
  pages_skipped: number;
  pages_failed: number;
  progress_percent: number;
  current_url: string | null;
  message: string | null;
  created_by: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface CrawlJobList {
  jobs: CrawlJob[];
  total: number;
}

export interface CrawlError {
  id: number;
  job_id: number;
  url: string;
  error_type: string;
  message: string;
  status_code: number | null;
  created_at: string;
}

export interface CrawlErrorList {
  job_id: number;
  errors: CrawlError[];
  total: number;
}

export interface RebuildResponse {
  documents: number;
  indexed: number;
  duplicates: number;
  terms: number;
  postings: number;
  duration_ms: number;
  message: string;
}
