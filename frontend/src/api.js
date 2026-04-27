const API_URL = "http://localhost:8000/api/v1";

function getAuthHeader() {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function parseOrThrow(res) {
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function login(username, password) {
  const res = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const data = await parseOrThrow(res);
  localStorage.setItem("token", data.access_token);
  localStorage.setItem("role", data.role);
  return data;
}

export async function createShipment(reference) {
  const res = await fetch(`${API_URL}/shipments`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeader() },
    body: JSON.stringify({ reference }),
  });
  return parseOrThrow(res);
}

export async function listShipments({ page = 1, pageSize = 20, status = "", q = "" } = {}) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    ...(status ? { status } : {}),
    ...(q ? { q } : {}),
  });
  const res = await fetch(`${API_URL}/shipments?${params.toString()}`, { headers: getAuthHeader() });
  return parseOrThrow(res);
}

export async function uploadDocuments(shipmentId, items, onProgress) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    items.forEach((item) => {
      form.append("doc_types", item.docType);
      form.append("files", item.file);
    });

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/shipments/${shipmentId}/documents`);
    const token = localStorage.getItem("token");
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => {
      if (!onProgress || !e.lengthComputable) return;
      onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve(JSON.parse(xhr.responseText));
      else reject(new Error(xhr.responseText));
    };
    xhr.onerror = () => reject(new Error("Upload failed"));
    xhr.send(form);
  });
}

export async function startAnalysisJob(shipmentId) {
  const res = await fetch(`${API_URL}/shipments/${shipmentId}/analysis-jobs`, {
    method: "POST",
    headers: getAuthHeader(),
  });
  return parseOrThrow(res);
}

export async function getAnalysisJob(jobId) {
  const res = await fetch(`${API_URL}/shipments/analysis-jobs/${jobId}`, { headers: getAuthHeader() });
  return parseOrThrow(res);
}

export async function getAnalysisResult(jobId) {
  const res = await fetch(`${API_URL}/shipments/analysis-jobs/${jobId}/result`, { headers: getAuthHeader() });
  return parseOrThrow(res);
}

export function reportUrl(shipmentId) {
  const token = localStorage.getItem("token");
  return `${API_URL}/shipments/${shipmentId}/report${token ? `?token=${encodeURIComponent(token)}` : ""}`;
}

export async function askChat(shipmentId, question) {
  const res = await fetch(`${API_URL}/shipments/${shipmentId}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeader() },
    body: JSON.stringify({ question }),
  });
  return parseOrThrow(res);
}
