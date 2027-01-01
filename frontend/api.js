/* ==========================================
   LUMORA EXCHANGE
   SHARED BACKEND API CLIENT
   Same-origin session cookies + CSRF double-submit,
   matching backend/app.py and backend/config.py.
========================================== */

window.LumoraAPI = (function () {
    "use strict";

    const BASE = window.LUMORA_API_BASE || "";
    const CSRF_COOKIE = "lumora_csrf";
    const USER_EVENT = "lumora:auth";
    let currentUser = undefined;

    class ApiError extends Error {
        constructor(message, status, details) {
            super(message || "Something went wrong. Please try again.");
            this.name = "ApiError";
            this.status = status || 0;
            this.details = details || null;
        }
    }

    function getCsrfToken() {
        const match = document.cookie
            .split(";")
            .map(part => part.trim())
            .find(part => part.startsWith(CSRF_COOKIE + "="));
        return match ? decodeURIComponent(match.slice(CSRF_COOKIE.length + 1)) : "";
    }

    async function request(path, options = {}) {
        const method = (options.method || "GET").toUpperCase();
        const headers = Object.assign({ Accept: "application/json" }, options.headers || {});

        if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
            let csrf = getCsrfToken();
            if (!csrf) {
                // Ensure the backend has issued the CSRF cookie before a mutating request
                await fetch(BASE + "/api/health", { credentials: "include" });
                csrf = getCsrfToken();
            }
            if (csrf) headers["X-CSRF-Token"] = csrf;
        }

        let body = options.body;
        if (body !== undefined && body !== null && !(body instanceof FormData) && typeof body !== "string") {
            headers["Content-Type"] = "application/json";
            body = JSON.stringify(body);
        }

        let response;
        try {
            response = await fetch(BASE + path, {
                method,
                headers,
                body,
                credentials: "include",
                signal: options.signal
            });
        } catch (err) {
            if (err && err.name === "AbortError") throw err;
            throw new ApiError("Cannot reach the Lumora server. Please check your connection.", 0);
        }

        const contentType = response.headers.get("content-type") || "";
        const payload = contentType.includes("application/json")
            ? await response.json().catch(() => ({}))
            : null;

        if (!response.ok || (payload && payload.ok === false)) {
            throw new ApiError(
                payload && payload.error ? payload.error : "Request failed (" + response.status + ").",
                response.status,
                payload && payload.details ? payload.details : null
            );
        }

        if (payload && payload.data !== undefined) {
            // Preserve the top-level `message` for callers that display server feedback
            if (payload.data && typeof payload.data === "object" && payload.message && !("message" in payload.data)) {
                payload.data.message = payload.message;
            }
            return payload.data;
        }
        return payload;
    }

    function setUser(user) {
        currentUser = user || null;
        window.dispatchEvent(new CustomEvent(USER_EVENT, { detail: currentUser }));
        return currentUser;
    }

    function apiUrl(path) {
        return BASE + path;
    }

    return {
        ApiError,
        USER_EVENT,
        apiUrl,
        getCsrfToken,
        request,
        get: (path, options) => request(path, Object.assign({}, options, { method: "GET" })),
        post: (path, body, options) => request(path, Object.assign({}, options, { method: "POST", body })),
        put: (path, body, options) => request(path, Object.assign({}, options, { method: "PUT", body })),
        patch: (path, body, options) => request(path, Object.assign({}, options, { method: "PATCH", body })),
        delete: (path, options) => request(path, Object.assign({}, options, { method: "DELETE" })),
        upload: (path, formData, options) => request(path, Object.assign({}, options, { method: "POST", body: formData })),

        async getCurrentUser(forceRefresh) {
            if (currentUser !== undefined && !forceRefresh) return currentUser;
            try {
                const data = await this.get("/api/auth/me");
                return setUser(data.authenticated ? data.user : null);
            } catch (_err) {
                return setUser(null);
            }
        },

        async requireAuth(options = {}) {
            const user = await this.getCurrentUser(options.forceRefresh);
            if (!user || (options.admin && user.role !== "admin")) {
                const target = options.redirect || "auth.html?mode=login";
                window.location.replace(target);
                return null;
            }
            return user;
        },

        isAdmin() {
            return Boolean(currentUser && currentUser.role === "admin");
        },

        async logout(redirect) {
            try {
                await this.post("/api/auth/logout", {});
            } finally {
                setUser(null);
                if (redirect !== false) window.location.replace(redirect || "index.html");
            }
        }
    };
})();
