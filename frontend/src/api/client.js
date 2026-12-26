import { API_BASE_URL } from "../config";

export class ApiError extends Error {
  constructor(message, status, data = null, rawText = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
    this.rawText = rawText;
  }
}

function extractErrorMessage(data, rawText, status, statusText) {
  let detailText = "";
  if (data && typeof data === "object") {
    if (typeof data.detail === "string" && data.detail.trim()) {
      detailText = data.detail.trim();
    } else if (Array.isArray(data.detail) && data.detail.length > 0) {
      detailText = data.detail
        .map((item) => {
          if (typeof item === "string") return item;
          const loc = Array.isArray(item.loc)
            ? item.loc.slice(1).join(".")
            : "";
          return loc ? `${loc}: ${item.msg}` : item.msg || JSON.stringify(item);
        })
        .join("; ");
    } else if (typeof data.message === "string" && data.message.trim()) {
      detailText = data.message.trim();
    } else if (typeof data.error === "string" && data.error.trim()) {
      detailText = data.error.trim();
    }
  }

  const body = detailText || (rawText && rawText.trim()) || statusText || "Request failed";
  return status ? `HTTP ${status}: ${body}` : body;
}

async function request(path, options = {}) {
  const { timeoutMs = 0, ...fetchOptions } = options;
  const url = `${API_BASE_URL}${path}`;

  let controller = null;
  let timer = null;
  if (timeoutMs > 0) {
    controller = new AbortController();
    timer = setTimeout(() => controller.abort(), timeoutMs);
  }

  let response;
  try {
    response = await fetch(url, {
      ...fetchOptions,
      credentials: "omit",
      ...(controller ? { signal: controller.signal } : {}),
    });
  } catch (err) {
    if (err.name === "AbortError") {
      throw new ApiError(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s (${API_BASE_URL})`,
        0
      );
    }
    throw new ApiError(
      err.message || `Network error connecting to ${API_BASE_URL}`,
      0
    );
  } finally {
    if (timer) clearTimeout(timer);
  }

  const rawText = await response.text();
  let data = null;

  if (rawText) {
    try {
      data = JSON.parse(rawText);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const message = extractErrorMessage(
      data,
      rawText,
      response.status,
      response.statusText
    );
    throw new ApiError(message, response.status, data, rawText);
  }

  return data;
}

function normalizeEvidenceItem(item) {
  if (!item || typeof item !== "object") return item;
  let score = null;
  if (item.reliability_score !== null && item.reliability_score !== undefined) {
    const parsed = Number(item.reliability_score);
    score = Number.isFinite(parsed) ? parsed : null;
  }
  return {
    ...item,
    reliability_score: score,
  };
}

export async function checkHealth() {
  return request("/health", { method: "GET", timeoutMs: 10000 });
}

export async function listIncidents({ limit = 50, offset = 0 } = {}) {
  const safeLimit = Math.min(Math.max(1, Number(limit) || 50), 100);
  const safeOffset = Math.max(0, Number(offset) || 0);
  const params = new URLSearchParams({
    limit: String(safeLimit),
    offset: String(safeOffset),
  });
  return request(`/api/incidents?${params.toString()}`, { method: "GET" });
}

export async function createIncident(payload) {
  const body = {
    title: payload.title,
    original_text: payload.original_text,
    severity: payload.severity || "UNKNOWN",
  };
  if (payload.affected_service && payload.affected_service.trim()) {
    body.affected_service = payload.affected_service.trim();
  }
  if (payload.started_at) {
    body.started_at = payload.started_at;
  }
  if (payload.ended_at) {
    body.ended_at = payload.ended_at;
  }
  // Never send status
  return request("/api/incidents", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function getIncident(incidentId) {
  return request(`/api/incidents/${encodeURIComponent(incidentId)}`, {
    method: "GET",
  });
}

export async function listEvidence(incidentId, { limit = 100, offset = 0 } = {}) {
  const safeLimit = Math.min(Math.max(1, Number(limit) || 100), 200);
  const safeOffset = Math.max(0, Number(offset) || 0);
  const params = new URLSearchParams({
    limit: String(safeLimit),
    offset: String(safeOffset),
  });
  const items = await request(
    `/api/incidents/${encodeURIComponent(incidentId)}/evidence?${params.toString()}`,
    { method: "GET" }
  );
  return Array.isArray(items) ? items.map(normalizeEvidenceItem) : [];
}

export async function uploadEvidence(
  incidentId,
  files,
  { deduplicate = true, evidenceTypes = null } = {}
) {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  if (Array.isArray(evidenceTypes) && evidenceTypes.length === files.length) {
    for (const fileType of evidenceTypes) {
      formData.append("evidence_types", fileType || "generic");
    }
  }
  const params = new URLSearchParams({
    deduplicate: deduplicate ? "true" : "false",
  });
  const result = await request(
    `/api/incidents/${encodeURIComponent(incidentId)}/evidence?${params.toString()}`,
    {
      method: "POST",
      body: formData,
    }
  );
  return {
    inserted_count: result?.inserted_count ?? 0,
    skipped_count: result?.skipped_count ?? 0,
    items: Array.isArray(result?.items)
      ? result.items.map(normalizeEvidenceItem)
      : [],
  };
}

export async function runInvestigation(incidentId, { background = true } = {}) {
  const params = new URLSearchParams({
    background: background ? "true" : "false",
  });
  return request(
    `/api/incidents/${encodeURIComponent(incidentId)}/investigate?${params.toString()}`,
    { method: "POST" }
  );
}

export async function getInvestigationState(incidentId) {
  return request(`/api/incidents/${encodeURIComponent(incidentId)}/state`, {
    method: "GET",
  });
}
