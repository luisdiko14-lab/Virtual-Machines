"use strict";

(() => {
  async function request(url, options = {}) {
    const response = await fetch(url, {
      credentials: "same-origin",
      cache: "no-store",
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
    const payload = response.headers.get("content-type")?.includes("application/json")
      ? await response.json()
      : null;
    if (!response.ok) throw new Error(payload?.error || `Request failed (${response.status}).`);
    return payload;
  }

  window.NESSaves = {
    get(romId) {
      return request(`/api/saves/${encodeURIComponent(romId)}`);
    },
    put(romId, save, kind = "auto") {
      return request(`/api/saves/${encodeURIComponent(romId)}`, {
        method: "PUT",
        body: JSON.stringify({ ...save, kind }),
      });
    },
    preferences() {
      return request("/api/preferences");
    },
    savePreferences(preferences) {
      return request("/api/preferences", { method: "PUT", body: JSON.stringify(preferences) });
    },
    request,
  };
})();