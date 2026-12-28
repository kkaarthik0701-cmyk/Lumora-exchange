
/* =========================================================
   LUMORA EXCHANGE
   NOTIFICATION MANAGEMENT SYSTEM
   Backend-integrated (event-driven server notifications)
========================================================= */

(() => {

    "use strict";

    const state = {
        notifications: [],
        preferences: {},
        filter: "all",
        search: "",
        sort: "newest"
    };

    let toastTimer = null;
    const $ = id => document.getElementById(id);


    /* =====================================================
       01. HELPERS
    ===================================================== */

    function showToast(message) {

        const toast = $("notificationToast");
        if (!toast) return;

        toast.textContent = message;
        toast.classList.add("show");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => toast.classList.remove("show"), 3500);

    }

    function handleApiError(error) {
        console.error("Lumora notifications API error:", error);
        showToast(
            error && error.message
                ? error.message
                : "Unable to reach the server. Please try again."
        );
    }

    function timeAgo(value) {

        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return "Recently";

        const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));

        if (seconds < 60) return "Just now";
        if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
        if (seconds < 86400) return `${Math.floor(seconds / 3600)} hr ago`;
        if (seconds < 604800) return `${Math.floor(seconds / 86400)} days ago`;

        return date.toLocaleDateString("en-IN", {
            day: "numeric",
            month: "short",
            year: date.getFullYear() !== new Date().getFullYear() ? "numeric" : undefined
        });

    }

    function formatFullDate(value) {

        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return "Date unavailable";

        return date.toLocaleString("en-IN", {
            day: "numeric",
            month: "short",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit"
        });

    }

    function iconFor(type) {

        const icons = {
            requests: "📩",
            partnerships: "🤝",
            agreements: "📝",
            sessions: "📅",
            balance: "🪙",
            system: "✨"
        };

        return icons[type] || "🔔";

    }

    function safeActionUrl(rawUrl) {

        if (!rawUrl) return "";

        const allowedPages = new Set([
            "matches.html",
            "profile.html",
            "exchange.html",
            "doubt.html",
            "balance.html",
            "agreement.html"
        ]);

        try {
            const parsed = new URL(rawUrl, window.location.href);

            if (parsed.origin !== window.location.origin) return "";
            if (!allowedPages.has(parsed.pathname.split("/").pop())) return "";

            for (const key of parsed.searchParams.keys()) {
                if (key !== "partnershipId") return "";
            }

            return parsed.pathname.split("/").pop() + parsed.search;
        } catch (_) {
            return "";
        }

    }


    /* =====================================================
       02. SERVER DATA LOADING
    ===================================================== */

    async function loadNotifications() {
        const data = await LumoraAPI.get("/api/notifications");
        state.notifications = data.notifications || [];
    }

    async function loadPreferences() {
        const data = await LumoraAPI.get("/api/notifications/preferences");
        state.preferences = data.preferences || {};
    }

    async function refreshAll() {
        await Promise.all([loadNotifications(), loadPreferences()]);
        render();
        renderPreferences();
    }


    /* =====================================================
       03. FILTER NOTIFICATIONS
    ===================================================== */

    function getVisibleNotifications() {

        let items = [...state.notifications];

        if (state.filter === "unread") {
            items = items.filter(item => !item.read);
        } else if (state.filter === "system") {
            // "Other" covers system broadcasts, agreement updates, and credit exchanges
            items = items.filter(item =>
                ["system", "agreements", "balance"].includes(item.type)
            );
        } else if (state.filter !== "all") {
            items = items.filter(item => item.type === state.filter);
        }

        if (state.search) {
            const query = state.search.toLowerCase();
            items = items.filter(item => [
                item.title,
                item.message,
                item.actor,
                item.type
            ].join(" ").toLowerCase().includes(query));
        }

        items.sort((a, b) => {
            const dateA = new Date(a.createdAt).getTime();
            const dateB = new Date(b.createdAt).getTime();
            return state.sort === "oldest" ? dateA - dateB : dateB - dateA;
        });

        return items;

    }


    /* =====================================================
       04. CREATE NOTIFICATION ELEMENT
    ===================================================== */

    function createNotificationElement(item) {

        const article = document.createElement("article");
        article.className = `notification-item${item.read ? "" : " unread"}`;

        const icon = document.createElement("div");
        icon.className = `notification-symbol symbol-${item.type}`;
        icon.textContent = iconFor(item.type);
        icon.setAttribute("aria-hidden", "true");

        const content = document.createElement("div");
        content.className = "notification-content";

        const titleRow = document.createElement("div");
        titleRow.className = "notification-title-row";

        const title = document.createElement("h3");
        title.className = "notification-title";
        title.textContent = item.title;
        titleRow.appendChild(title);

        if (!item.read) {
            const badge = document.createElement("span");
            badge.className = "unread-pill";
            badge.textContent = "NEW";
            titleRow.appendChild(badge);
        }

        const message = document.createElement("p");
        message.className = "notification-message";
        message.textContent = item.message;

        content.append(titleRow, message);

        const actionUrl = safeActionUrl(item.actionUrl);
        if (actionUrl) {
            const actionLink = document.createElement("a");
            actionLink.href = actionUrl;
            actionLink.className = "notification-link";
            actionLink.textContent = `${item.actionLabel || "View Details"} ↗`;
            content.appendChild(actionLink);
        }

        const meta = document.createElement("div");
        meta.className = "notification-meta";

        const time = document.createElement("span");
        time.textContent = timeAgo(item.createdAt);
        time.title = formatFullDate(item.createdAt);

        const separator = document.createElement("span");
        separator.textContent = "·";

        const actor = document.createElement("span");
        actor.textContent = item.actor || "Lumora Exchange";

        const category = document.createElement("span");
        category.className = "notification-category";
        category.textContent = item.type;

        meta.append(time, separator, actor, category);
        content.appendChild(meta);

        const actions = document.createElement("div");
        actions.className = "notification-actions";

        const readButton = document.createElement("button");
        readButton.type = "button";
        readButton.className = "icon-action";
        readButton.dataset.action = item.read ? "unread" : "read";
        readButton.dataset.id = item.id;
        readButton.title = item.read ? "Mark as unread" : "Mark as read";
        readButton.setAttribute("aria-label", readButton.title);
        readButton.textContent = item.read ? "↶" : "✓";

        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "icon-action delete";
        deleteButton.dataset.action = "delete";
        deleteButton.dataset.id = item.id;
        deleteButton.title = "Delete notification";
        deleteButton.setAttribute("aria-label", "Delete notification");
        deleteButton.textContent = "×";

        actions.append(readButton, deleteButton);
        article.append(icon, content, actions);

        return article;

    }


    /* =====================================================
       05. UPDATE DASHBOARD
    ===================================================== */

    function render() {

        const total = state.notifications.length;
        const unread = state.notifications.filter(item => !item.read).length;
        const relationships = state.notifications.filter(
            item => item.type === "requests" || item.type === "partnerships"
        ).length;

        $("totalCount").textContent = total;
        $("unreadCount").textContent = unread;
        $("relationshipCount").textContent = relationships;

        $("navUnreadCount").textContent = unread;
        $("navUnreadCount").hidden = unread === 0;

        $("allFilterCount").textContent = total;
        $("unreadFilterCount").textContent = unread;
        $("markAllReadBtn").disabled = unread === 0;

        const items = getVisibleNotifications();
        $("feedResultCount").textContent =
            `${items.length} ${items.length === 1 ? "update" : "updates"}`;

        const list = $("notificationList");
        list.replaceChildren();
        items.forEach(item => list.appendChild(createNotificationElement(item)));

        const empty = items.length === 0;
        $("emptyState").hidden = !empty;
        list.hidden = empty;

        if (empty) {
            const hasNotifications = total > 0;
            $("emptyTitle").textContent = hasNotifications
                ? "No matching notifications"
                : "You're all caught up!";
            $("emptyDescription").textContent = hasNotifications
                ? "Try changing your filters or search term."
                : "New updates will appear here when something happens in your account.";
        }

    }

    function renderPreferences() {
        document.querySelectorAll("[data-preference]").forEach(input => {
            input.checked = Boolean(state.preferences[input.dataset.preference]);
        });
    }


    /* =====================================================
       06. SERVER ACTIONS
    ===================================================== */

    async function markOne(id, read) {
        try {
            await LumoraAPI.patch(
                "/api/notifications/" + encodeURIComponent(id),
                { read }
            );
            await loadNotifications();
            render();
        } catch (error) {
            handleApiError(error);
        }
    }

    async function deleteOne(id) {
        try {
            await LumoraAPI.delete("/api/notifications/" + encodeURIComponent(id));
            await loadNotifications();
            render();
            showToast("Notification removed.");
        } catch (error) {
            handleApiError(error);
        }
    }

    async function markAllRead() {
        try {
            await LumoraAPI.post("/api/notifications/read-all", {});
            await loadNotifications();
            render();
            showToast("All notifications marked as read.");
        } catch (error) {
            handleApiError(error);
        }
    }

    async function clearHistory() {
        try {
            await LumoraAPI.delete("/api/notifications");
            await loadNotifications();
            render();
            showToast("Notification history cleared.");
        } catch (error) {
            handleApiError(error);
        }
    }

    function exportHistory() {
        window.location.assign(LumoraAPI.apiUrl("/api/notifications/export"));
    }


    /* =====================================================
       07. BROWSER NOTIFICATION PERMISSION
    ===================================================== */

    async function enableBrowserNotifications() {

        const status = $("browserPermissionStatus");

        if (!("Notification" in window)) {
            status.textContent = "Your browser does not support desktop notifications.";
            return;
        }

        if (Notification.permission === "granted") {
            status.textContent = "Browser notifications are enabled.";
            showToast("Browser notifications are already enabled.");
            return;
        }

        if (Notification.permission === "denied") {
            status.textContent =
                "Notifications are blocked. Change this site's permission in your browser settings.";
            return;
        }

        try {
            const permission = await Notification.requestPermission();
            status.textContent = permission === "granted"
                ? "Browser notifications are enabled."
                : "Browser notification permission was not granted.";
            if (permission === "granted") showToast("Browser notifications enabled.");
        } catch (error) {
            console.error(error);
            status.textContent = "Could not request browser notification permission.";
        }

    }

    function updatePermissionStatus() {

        const status = $("browserPermissionStatus");

        if (!("Notification" in window)) {
            status.textContent = "Desktop notifications are not supported by this browser.";
            return;
        }

        if (Notification.permission === "granted") {
            status.textContent = "Browser notifications are enabled.";
        } else if (Notification.permission === "denied") {
            status.textContent = "Browser notifications are blocked in browser settings.";
        } else {
            status.textContent = "Browser alerts are optional and require your permission.";
        }

    }


    /* =====================================================
       08. EVENT LISTENERS
    ===================================================== */

    function setupFilters() {

        $("filterTabs").addEventListener("click", event => {
            const button = event.target.closest("[data-filter]");
            if (!button) return;

            state.filter = button.dataset.filter;
            document.querySelectorAll(".filter-btn").forEach(item => {
                item.classList.toggle("active", item === button);
            });
            render();
        });

        $("notificationSearch").addEventListener("input", event => {
            state.search = event.target.value.trim();
            render();
        });

        $("sortNotifications").addEventListener("change", event => {
            state.sort = event.target.value;
            render();
        });

    }

    function setupNotificationActions() {

        $("notificationList").addEventListener("click", event => {
            const button = event.target.closest("[data-action]");
            if (!button) return;

            const { action, id } = button.dataset;
            if (action === "read") markOne(id, true);
            else if (action === "unread") markOne(id, false);
            else if (action === "delete") deleteOne(id);
        });

        $("markAllReadBtn").addEventListener("click", markAllRead);

        $("clearHistoryBtn").addEventListener("click", () => {
            const dialog = $("clearConfirmDialog");
            if (typeof dialog.showModal === "function") {
                dialog.showModal();
            } else if (window.confirm("Clear your notification history from the server?")) {
                clearHistory();
            }
        });

        $("confirmClearBtn").addEventListener("click", () => {
            clearHistory();
            $("clearConfirmDialog").close();
        });

        $("cancelClearBtn").addEventListener("click", () => {
            $("clearConfirmDialog").close();
        });

        $("exportNotificationsBtn").addEventListener("click", exportHistory);
        $("browserPermissionBtn").addEventListener("click", enableBrowserNotifications);

    }

    function setupPreferences() {

        document.querySelectorAll("[data-preference]").forEach(input => {
            input.addEventListener("change", async () => {
                const preference = input.dataset.preference;
                const next = { ...state.preferences, [preference]: input.checked };
                try {
                    const data = await LumoraAPI.put("/api/notifications/preferences", next);
                    state.preferences = data.preferences || next;
                    renderPreferences();
                    showToast("Notification preferences saved.");
                } catch (error) {
                    renderPreferences();
                    handleApiError(error);
                }
            });
        });

    }

    function setupMobileNavigation() {

        const button = $("mobileMenuBtn");
        const navigation = $("mainNavigation");

        button.addEventListener("click", () => {
            const isOpen = navigation.classList.toggle("open");
            button.setAttribute("aria-expanded", String(isOpen));
            button.textContent = isOpen ? "✕" : "☰";
        });

        navigation.querySelectorAll("a").forEach(link => {
            link.addEventListener("click", () => {
                navigation.classList.remove("open");
                button.setAttribute("aria-expanded", "false");
                button.textContent = "☰";
            });
        });

    }


    /* =====================================================
       09. INITIALIZATION
    ===================================================== */

    async function init() {

        try {
            const user = await LumoraAPI.requireAuth();
            if (!user) return;

            if ($("sessionUserName")) {
                $("sessionUserName").textContent = user.name;
            }
            if ($("logoutBtn")) {
                $("logoutBtn").addEventListener("click", () => LumoraAPI.logout("index.html"));
            }

            setupFilters();
            setupNotificationActions();
            setupPreferences();
            setupMobileNavigation();
            updatePermissionStatus();

            await refreshAll();

            window.addEventListener("focus", async () => {
                try {
                    await loadNotifications();
                    render();
                } catch (error) {
                    console.error(error);
                }
            });
        } catch (error) {
            handleApiError(error);
        }

    }

    init();

})();
