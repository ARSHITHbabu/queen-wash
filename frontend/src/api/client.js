/** Thin fetch wrapper: same-origin cookie session, CSRF header, RFC 9457 problem errors. */
export const API = "/api/v1";
export class ApiError extends Error {
    status;
    code;
    details;
    constructor(status, title, code, details) {
        super(title);
        this.status = status;
        this.code = code;
        this.details = details;
    }
}
export function qs(params) {
    if (!params)
        return "";
    const sp = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
        if (v === undefined || v === null || v === "")
            continue;
        if (Array.isArray(v))
            v.forEach((x) => sp.append(k, String(x)));
        else
            sp.set(k, String(v));
    }
    const s = sp.toString();
    return s ? `?${s}` : "";
}
let onUnauthorized = null;
export function setUnauthorizedHandler(fn) {
    onUnauthorized = fn;
}
async function request(method, path, body, init) {
    const headers = { "X-Requested-With": "queen-wash" };
    let payload;
    if (body instanceof FormData)
        payload = body;
    else if (body !== undefined) {
        headers["Content-Type"] = "application/json";
        payload = JSON.stringify(body);
    }
    const res = await fetch(`${API}${path}`, { method, headers, body: payload, credentials: "same-origin", ...init });
    if (!res.ok) {
        let title = res.statusText || "Request failed";
        let code = "http_error";
        let details;
        try {
            const p = await res.json();
            title = p.title || title;
            code = p.code || code;
            details = p.details;
        }
        catch {
            /* not JSON */
        }
        if (res.status === 401 && !path.startsWith("/auth/login"))
            onUnauthorized?.();
        throw new ApiError(res.status, title, code, details);
    }
    if (res.status === 204)
        return undefined;
    const ct = res.headers.get("content-type") || "";
    return (ct.includes("json") ? res.json() : res.blob());
}
export const api = {
    get: (path, params) => request("GET", path + qs(params)),
    post: (path, body) => request("POST", path, body ?? {}),
    put: (path, body) => request("PUT", path, body ?? {}),
    patch: (path, body) => request("PATCH", path, body ?? {}),
    upload: (path, form) => request("POST", path, form),
};
/** Upload with progress (fetch has no upload progress events). */
export function uploadWithProgress(path, form, onProgress) {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${API}${path}`);
        xhr.withCredentials = true;
        xhr.setRequestHeader("X-Requested-With", "queen-wash");
        xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((100 * e.loaded) / e.total));
        xhr.onload = () => {
            let data = null;
            try {
                data = JSON.parse(xhr.responseText);
            }
            catch {
                /* ignore */
            }
            if (xhr.status >= 200 && xhr.status < 300)
                resolve(data);
            else
                reject(new ApiError(xhr.status, data?.title || "Upload failed", data?.code || "http_error", data?.details));
        };
        xhr.onerror = () => reject(new ApiError(0, "Network error during upload", "network"));
        xhr.send(form);
    });
}
export function errorMessage(e) {
    if (e instanceof ApiError)
        return e.message;
    if (e instanceof Error)
        return e.message;
    return String(e);
}
