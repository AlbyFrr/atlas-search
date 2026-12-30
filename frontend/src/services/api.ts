import type {
  AdminSessionInfo,
  AllowedDomainsResponse,
  CrawlErrorList,
  CrawlJob,
  CrawlJobCreate,
  CrawlJobList,
  HealthResponse,
  LoginResponse,
  Mode,
  Ranking,
  RebuildResponse,
  SearchResponse,
  StatsResponse,
  SuggestResponse,
} from "../types/api";

// Empty base URL means same-origin (Vite dev proxy or FastAPI serving the build).
const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers ?? {}),
      },
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(0, "Cannot reach the Atlas Search API. Is the backend running?");
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}.`;
    if (payload && typeof payload === "object" && "detail" in payload) {
      const raw = (payload as { detail: unknown }).detail;
      if (typeof raw === "string" && raw.length > 0) {
        detail = raw;
      }
    }
    throw new ApiError(response.status, detail);
  }
  return payload as T;
}

function queryString(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function authHeaders(token: string): Record<string, string> {
  return { Authorization: `Bearer ${token}` };
}

export interface SearchParams {
  q: string;
  mode: Mode;
  ranking: Ranking;
  page: number;
  pageSize: number;
}

export const api = {
  search(params: SearchParams, signal?: AbortSignal): Promise<SearchResponse> {
    return request<SearchResponse>(
      `/api/search${queryString({
        q: params.q,
        mode: params.mode,
        ranking: params.ranking,
        page: params.page,
        page_size: params.pageSize,
      })}`,
      { signal },
    );
  },

  suggest(q: string, signal?: AbortSignal): Promise<SuggestResponse> {
    return request<SuggestResponse>(`/api/suggest${queryString({ q })}`, { signal });
  },

  stats(signal?: AbortSignal): Promise<StatsResponse> {
    return request<StatsResponse>("/api/stats", { signal });
  },

  health(): Promise<HealthResponse> {
    return request<HealthResponse>("/api/health");
  },

  // --- admin ---
  login(username: string, password: string): Promise<LoginResponse> {
    return request<LoginResponse>("/api/admin/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
  },

  session(token: string, signal?: AbortSignal): Promise<AdminSessionInfo> {
    return request<AdminSessionInfo>("/api/admin/session", { headers: authHeaders(token), signal });
  },

  adminDomains(token: string, signal?: AbortSignal): Promise<AllowedDomainsResponse> {
    return request<AllowedDomainsResponse>("/api/admin/domains", {
      headers: authHeaders(token),
      signal,
    });
  },

  listJobs(limit = 20, offset = 0, signal?: AbortSignal): Promise<CrawlJobList> {
    return request<CrawlJobList>(`/api/crawl/jobs${queryString({ limit, offset })}`, { signal });
  },

  jobErrors(jobId: number, signal?: AbortSignal): Promise<CrawlErrorList> {
    return request<CrawlErrorList>(`/api/crawl/jobs/${jobId}/errors${queryString({ limit: 100 })}`, {
      signal,
    });
  },

  createJob(token: string, payload: CrawlJobCreate): Promise<CrawlJob> {
    return request<CrawlJob>("/api/crawl/jobs", {
      method: "POST",
      headers: authHeaders(token),
      body: JSON.stringify(payload),
    });
  },

  stopJob(token: string, jobId: number): Promise<CrawlJob> {
    return request<CrawlJob>(`/api/crawl/jobs/${jobId}/stop`, {
      method: "POST",
      headers: authHeaders(token),
    });
  },

  rebuildIndex(token: string): Promise<RebuildResponse> {
    return request<RebuildResponse>("/api/admin/index/rebuild", {
      method: "POST",
      headers: authHeaders(token),
    });
  },
};
