
/* =========================================================
   LUMORA EXCHANGE
   EXCHANGE BALANCE MANAGEMENT SYSTEM
   Backend-integrated (atomic double-entry credit ledger)
========================================================= */

"use strict";

let currentUser = null;
let partnerships = [];
let summary = null;
let transactions = [];
let transactionTotal = 0;
let transactionPage = 1;
const TRANSACTION_PER_PAGE = 100;
let toastTimer = null;

const $ = id => document.getElementById(id);


/* =========================================================
   01. HELPERS
========================================================= */

function escapeHTML(value) {

    return String(value ?? "").replace(
        /[&<>"']/g,
        character => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"
        })[character]
    );

}

function formatNumber(number) {

    return new Intl.NumberFormat("en-IN").format(number || 0);

}

function formatDate(date) {

    if (!date) return "—";

    return new Date(date).toLocaleDateString(
        "en-IN",
        {
            day: "2-digit",
            month: "short",
            year: "numeric"
        }
    );

}

function showToast(message) {

    const toast = $("toast");

    if (!toast) return;

    toast.textContent = message;
    toast.classList.add("show");

    clearTimeout(toastTimer);

    toastTimer = setTimeout(() => {
        toast.classList.remove("show");
    }, 3500);

}

function handleApiError(error) {

    console.error("Lumora balance API error:", error);

    showToast(
        error && error.message
            ? error.message
            : "Unable to reach the server."
    );

}

function calculateCredits(duration) {
    const rate = Number(summary?.creditsPer30Min) || 2;
    return Math.floor(Number(duration) / 30) * rate;
}


/* =========================================================
   02. LIVE DATA LOADING
========================================================= */

async function loadBalanceData(options = {}) {

    try {

        const append = Boolean(options && options.append);
        const page = append ? transactionPage + 1 : 1;

        const query = new URLSearchParams({
            search: $("transactionSearch").value.trim(),
            type: $("transactionFilter").value,
            sort: $("transactionSort").value,
            page: String(page),
            perPage: String(TRANSACTION_PER_PAGE)
        });

        const [summaryData, transactionsData, partnershipData] =
            await Promise.all([
                LumoraAPI.get("/api/balance/summary"),
                LumoraAPI.get("/api/balance/transactions?" + query),
                LumoraAPI.get("/api/partnerships")
            ]);

        summary = summaryData.summary || {};
        const incoming = transactionsData.transactions || [];
        transactions = append ? [...transactions, ...incoming] : incoming;
        transactionTotal = Number(transactionsData.total) || transactions.length;
        transactionPage = Number(transactionsData.page) || page;
        partnerships = (partnershipData.partnerships || []).filter(
            partnership => (partnership.students || []).includes(currentUser?.id)
        );

        renderDashboard();

    } catch (error) {
        handleApiError(error);
    }

}


/* =========================================================
   03. PARTNERSHIPS
========================================================= */

function populatePartnerSelect() {

    const select = $("partnerSelect");

    const partners = new Map();

    partnerships.forEach(partnership => {
        if (partnership.status !== "active") return;

        const partner = partnership.partner;
        if (partner && partner.id !== currentUser?.id) {
            partners.set(partner.id, partner.name);
        }
    });

    select.innerHTML = '<option value="">Select a partner</option>';

    partners.forEach((name, id) => {
        const option = document.createElement("option");
        option.value = id;
        option.textContent = name;
        select.append(option);
    });

    const disabled = partners.size === 0;

    if (disabled) {
        select.innerHTML =
            '<option value="">No established partnerships</option>';
    }

    select.disabled = disabled;
    $("exchangeForm").querySelector('button[type="submit"]').disabled = disabled;

}


function renderPartnerships() {

    const container = $("partnershipList");

    if (partnerships.length === 0) {

        container.innerHTML = `
            <div class="empty-state">
                <div class="empty-icon">🧱</div>
                <h3>No established partnerships yet</h3>
                <p>
                    Visit Find Matches and establish a partnership
                    before recording a completed exchange.
                </p>
            </div>
        `;

        return;

    }

    container.innerHTML = partnerships.map(partnership => {

        const partner = partnership.partner || {};

        const skill =
            partnership.teachSkill ||
            partnership.requestedSkill ||
            "Skill exchange";

        return `
            <article class="partnership-card">

                <div class="partner-avatar">
                    ${escapeHTML((partner.name || "L").charAt(0).toUpperCase())}
                </div>

                <div class="partner-details">

                    <h3>${escapeHTML(partner.name || "Learning Partner")}</h3>

                    <p>${escapeHTML(skill)}</p>

                    <span class="partner-status">
                        ${escapeHTML((partnership.status || "active").toUpperCase())} PARTNERSHIP
                    </span>

                </div>

            </article>
        `;

    }).join("");

}


/* =========================================================
   04. DASHBOARD RENDERING
========================================================= */

function renderDashboard() {

    if (!summary) return;

    $("accountName").textContent = currentUser.name;
    $("accountDescription").textContent = "Your personal exchange wallet";

    $("availableBalance").textContent = formatNumber(summary.available);
    $("totalEarned").textContent = formatNumber(summary.totalEarned);
    $("totalSpent").textContent = formatNumber(summary.totalSpent);
    $("pendingCredits").textContent = formatNumber(summary.pendingCredits);
    $("completedExchanges").textContent = formatNumber(summary.completedExchanges);

    $("balanceStatus").textContent =
        summary.available > 0 ? "Ready to exchange" : "No available credits";

    renderPartnerships();
    populatePartnerSelect();
    renderTransactionHistory();
    renderMonthlyChart();
    renderPerformance();
    updateCreditPreview();

}


/* =========================================================
   05. CREDIT PREVIEW
========================================================= */

function updateCreditPreview() {

    const duration = Number($("sessionDuration").value);
    const type = $("exchangeType").value;
    const credits = calculateCredits(duration);
    const isTeaching = type === "teaching";

    $("creditPreview").textContent =
        (isTeaching ? "+" : "-") + formatNumber(credits) + " LC";

    $("creditPreview").style.color =
        isTeaching ? "var(--green)" : "var(--blue)";

    $("creditPreviewDescription").textContent =
        isTeaching
            ? `You will earn ${credits} credits pending partner confirmation.`
            : `You will spend ${credits} credits pending partner confirmation.`;

}

$("sessionDuration").addEventListener("change", updateCreditPreview);
$("exchangeType").addEventListener("change", updateCreditPreview);


/* =========================================================
   06. RECORD COMPLETED EXCHANGE
========================================================= */

let isSubmittingExchange = false;
let exchangeIdempotencyKey = null;

function generateExchangeKey() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
        return window.crypto.randomUUID().replace(/-/g, "");
    }
    return "idem" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
}

exchangeIdempotencyKey = generateExchangeKey();
$("exchangeForm").addEventListener("input", () => {
    exchangeIdempotencyKey = generateExchangeKey();
});
$("exchangeForm").addEventListener("change", () => {
    exchangeIdempotencyKey = generateExchangeKey();
});

$("exchangeForm").addEventListener("submit", async event => {

    event.preventDefault();
    if (isSubmittingExchange) return;

    const formData = {
        partnerId: $("partnerSelect").value,
        type: $("exchangeType").value,
        skill: $("skillName").value.trim(),
        duration: Number($("sessionDuration").value),
        completionConfirmed: $("completionConfirm").checked
    };

    const submitButton = $("exchangeForm").querySelector('button[type="submit"]');
    isSubmittingExchange = true;
    if (submitButton) submitButton.disabled = true;
    const attemptKey = exchangeIdempotencyKey;

    try {

        const data = await LumoraAPI.post("/api/balance/exchanges", formData, {
            headers: { "Idempotency-Key": attemptKey }
        });

        exchangeIdempotencyKey = generateExchangeKey();
        $("exchangeForm").reset();
        $("sessionDuration").value = "30";
        $("exchangeType").value = "teaching";

        await loadBalanceData();

        $("modalMessage").textContent =
            `Your ${formData.duration}-minute ${formData.skill} exchange with ` +
            `${data.partnerName || "your partner"} is pending confirmation. ` +
            `Credits settle automatically once they confirm.`;

        openConfirmationModal();

    } catch (error) {
        handleApiError(error);
    } finally {
        isSubmittingExchange = false;
        if (submitButton) {
            submitButton.disabled = $("partnerSelect").disabled;
        }
    }

});


/* =========================================================
   07. TRANSACTION HISTORY & CONFIRMATION ACTIONS
========================================================= */

function renderTransactionHistory() {

    const body = $("transactionBody");
    const empty = $("transactionEmpty");

    if (!transactions.length) {

        body.innerHTML = "";
        empty.style.display = "block";
        $("transactionCount").textContent = "0 transactions";
        $("loadMoreTransactions").hidden = true;
        return;

    }

    empty.style.display = "none";

    body.innerHTML = transactions.map(transaction => {

        const isEarned = transaction.type !== "spent";
        const amount = isEarned
            ? "+" + formatNumber(transaction.credits)
            : "-" + formatNumber(transaction.credits);
        const icon = isEarned ? "↗" : "↙";

        const canReview = transaction.status === "pending" &&
            transaction.initiatedBy !== currentUser?.id;
        const canCancel = transaction.status === "pending" &&
            transaction.initiatedBy === currentUser?.id;

        const reviewActions = canReview ? `
                <button type="button"
                        style="border:none;background:none;color:var(--green);font-size:10px;font-weight:800;cursor:pointer"
                        data-balance-action="confirm"
                        data-exchange="${escapeHTML(transaction.exchangeId)}">
                    Confirm
                </button>
                <button type="button"
                        style="border:none;background:none;color:var(--red);font-size:10px;font-weight:800;cursor:pointer"
                        data-balance-action="dispute"
                        data-exchange="${escapeHTML(transaction.exchangeId)}">
                    Dispute
                </button>
        ` : "";

        const cancelAction = canCancel ? `
                <button type="button"
                        style="border:none;background:none;color:var(--red);font-size:10px;font-weight:800;cursor:pointer"
                        data-balance-action="cancel"
                        data-exchange="${escapeHTML(transaction.exchangeId)}">
                    Cancel
                </button>
        ` : "";

        const actionsBlock = (canReview || canCancel) ? `
            <div class="item-actions" style="justify-content:flex-end;gap:8px;flex-wrap:wrap">
                ${reviewActions}
                ${cancelAction}
            </div>
        ` : "";

        return `
            <tr>

                <td>
                    <div class="transaction-main">

                        <span class="transaction-symbol ${escapeHTML(transaction.type)}">
                            ${icon}
                        </span>

                        <div>
                            <div class="transaction-title">
                                ${escapeHTML(transaction.skill || transaction.description)}
                            </div>

                            <div class="transaction-subtitle">
                                ${escapeHTML(transaction.id)}
                            </div>
                        </div>

                    </div>
                </td>

                <td>${escapeHTML(transaction.partnerName)}</td>

                <td>${formatDate(transaction.createdAt)}</td>

                <td>${formatNumber(transaction.duration)} min</td>

                <td class="${isEarned ? "credit-positive" : "credit-negative"}">
                    ${amount} LC
                </td>

                <td>
                    <span class="completed-pill">
                        ${escapeHTML(transaction.status.toUpperCase())}
                    </span>
                    ${actionsBlock}
                </td>

            </tr>
        `;

    }).join("");

    $("transactionCount").textContent =
        `${transactions.length} of ${Math.max(transactionTotal, transactions.length)} transaction${transactionTotal === 1 ? "" : "s"}`;

    $("loadMoreTransactions").hidden =
        transactions.length >= Math.max(transactionTotal, transactions.length);

}


document.addEventListener("click", async event => {

    const button = event.target.closest("[data-balance-action]");

    if (!button) return;

    const action = button.dataset.balanceAction;
    const exchangeId = button.dataset.exchange;

    try {

        if (action === "confirm") {
            await LumoraAPI.post(
                "/api/balance/exchanges/" + encodeURIComponent(exchangeId) + "/confirm",
                {}
            );
            showToast("Exchange confirmed. Credits have been settled.");
        } else if (action === "dispute") {
            await LumoraAPI.post(
                "/api/balance/exchanges/" + encodeURIComponent(exchangeId) + "/dispute",
                {}
            );
            showToast("Exchange marked as disputed.");
        } else if (action === "cancel") {
            await LumoraAPI.post(
                "/api/balance/exchanges/" + encodeURIComponent(exchangeId) + "/cancel",
                {}
            );
            showToast("Pending exchange cancelled. Reserved credits were released.");
        }

        await loadBalanceData();

    } catch (error) {
        handleApiError(error);
    }

});


/* =========================================================
   08. TRANSACTION FILTER EVENTS
========================================================= */

let searchTimer = null;

$("transactionSearch").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadBalanceData, 300);
});

$("transactionFilter").addEventListener("change", loadBalanceData);
$("transactionSort").addEventListener("change", loadBalanceData);

$("loadMoreTransactions").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
        await loadBalanceData({ append: true });
    } finally {
        button.disabled = false;
    }
});

$("clearSearchButton").addEventListener("click", () => {

    $("transactionSearch").value = "";
    $("transactionFilter").value = "all";
    $("transactionSort").value = "newest";

    loadBalanceData();

});


/* =========================================================
   09. MONTHLY ANALYTICS
========================================================= */

function renderMonthlyChart() {

    const container = $("monthlyChart");
    const months = summary?.monthlyActivity || [];

    const maxValue = Math.max(
        1,
        ...months.map(month => Math.max(month.earned, month.spent))
    );

    container.innerHTML = months.map(month => {

        const earnedHeight = month.earned / maxValue * 100;
        const spentHeight = month.spent / maxValue * 100;

        return `
            <div class="chart-month">

                <div class="chart-bars">

                    <div
                        class="chart-bar earned"
                        style="height:${earnedHeight}%"
                        title="Earned: ${month.earned}"
                    ></div>

                    <div
                        class="chart-bar spent"
                        style="height:${spentHeight}%"
                        title="Spent: ${month.spent}"
                    ></div>

                </div>

                <span>${escapeHTML(month.label)}</span>

            </div>
        `;

    }).join("");

}


/* =========================================================
   10. PERFORMANCE ANALYTICS
========================================================= */

function renderPerformance() {

    const percentage = Number(summary?.teachingShare || 0);
    const degrees = percentage * 3.6;

    $("teachingPercentage").textContent = percentage + "%";

    $("performanceCircle").style.background =
        `conic-gradient(
            var(--green) 0deg ${degrees}deg,
            #E6E7E4 ${degrees}deg 360deg
        )`;

    $("teachingShare").textContent =
        formatNumber(summary?.totalEarned) + " LC";

    $("learningShare").textContent =
        formatNumber(summary?.totalSpent) + " LC";

}


/* =========================================================
   11. CSV EXPORT (server-generated)
========================================================= */

$("exportButton").addEventListener("click", () => {

    const query = new URLSearchParams({
        search: $("transactionSearch").value.trim(),
        type: $("transactionFilter").value,
        sort: $("transactionSort").value
    });

    window.location.assign(LumoraAPI.apiUrl("/api/balance/export?" + query));

});


/* =========================================================
   12. SUCCESS MODAL
========================================================= */

function openConfirmationModal() {

    const modal = $("confirmationModal");
    modal.classList.add("show");
    modal.setAttribute("aria-hidden", "false");
    $("closeModal").focus();

}

function closeConfirmationModal() {

    const modal = $("confirmationModal");
    modal.classList.remove("show");
    modal.setAttribute("aria-hidden", "true");

}

$("closeModal").addEventListener("click", closeConfirmationModal);

$("confirmationModal").addEventListener("click", event => {
    if (event.target === $("confirmationModal")) closeConfirmationModal();
});

document.addEventListener("keydown", event => {
    if (event.key === "Escape") closeConfirmationModal();
});


/* =========================================================
   13. INITIALIZATION
========================================================= */

async function initializeBalance() {

    currentUser = await LumoraAPI.requireAuth();

    if (!currentUser) return;

    if ($("logoutBtn")) {
        $("logoutBtn").addEventListener(
            "click",
            () => LumoraAPI.logout("index.html")
        );
    }

    $("sessionDuration").value = "30";
    $("exchangeType").value = "teaching";

    await loadBalanceData();

    console.log("Lumora Exchange Balance initialized successfully.");

}

initializeBalance();
