
/* =========================================================
   LUMORA EXCHANGE — ADMIN DASHBOARD
   Backend-integrated (strict admin RBAC + audit logging)
========================================================= */

"use strict";

const state = {
    admin: null,
    overview: { kpis: {}, activitySeries: [], recentStudents: [] },
    students: [],
    skills: [],
    matches: [],
    agreements: [],
    sessions: [],
    ai: { activity: [], stats: {} },
    notifications: [],
    balance: { transactions: [], stats: {} },
    reports: { summary: {}, activitySeries: [] },
    feedback: [],
    audit: { logs: [] },
    settings: {},
    studentMap: new Map(),
    partnershipStudents: new Map()
};

const $ = id => document.getElementById(id);

let toastTimer = null;
let modalSubmitHandler = null;
let activityChartInstance;
let statusChartInstance;
let platformChartInstance;


/* =========================================================
   1. HELPERS
========================================================= */

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);
}

function initials(name) {
    return String(name || "Student")
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map(part => part[0] || "")
        .join("")
        .toUpperCase() || "ST";
}

function formatDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return escapeHTML(value);
    return date.toLocaleDateString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric"
    });
}

function getStatusClass(status) {
    return "status-" + String(status || "pending")
        .toLowerCase()
        .replace(/[^a-z0-9-]/g, "");
}

function statusBadge(status) {
    return `<span class="status-pill ${getStatusClass(status)}">${escapeHTML(status || "Pending")}</span>`;
}

function emptyRow(columns, message = "No records found.") {
    return `<tr><td colspan="${columns}"><div class="empty-state"><strong>${escapeHTML(message)}</strong>Try changing your search or filters.</div></td></tr>`;
}

function emptyBlock(message) {
    return `<div class="empty-state"><strong>${escapeHTML(message)}</strong>There are no matching records right now.</div>`;
}

function showToast(message) {
    const toast = $("toast");
    if (!toast) return;

    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("show"), 3200);
}

function handleApiError(error) {
    console.error("Lumora admin API error:", error);
    if (error && error.status === 401) {
        LumoraAPI.logout("index.html");
        return;
    }
    showToast(error && error.message ? error.message : "Unable to reach the server.");
}


/* =========================================================
   2. DATA LOADING
========================================================= */

const endpointMap = {
    overview: "/api/admin/overview",
    students: "/api/admin/students",
    skills: "/api/admin/skills",
    matches: "/api/admin/matches",
    agreements: "/api/admin/agreements",
    sessions: "/api/admin/sessions",
    ai: "/api/admin/ai-activity",
    notifications: "/api/admin/notifications",
    balance: "/api/admin/balance",
    reports: "/api/admin/reports",
    feedback: "/api/admin/feedback",
    audit: "/api/admin/audit-logs",
    settings: "/api/admin/settings"
};

async function refreshAll() {
    const keys = Object.keys(endpointMap);
    const results = await Promise.all(
        keys.map(key => LumoraAPI.get(endpointMap[key]))
    );

    keys.forEach((key, index) => {
        const data = results[index] || {};
        if (key === "students" || key === "skills" || key === "matches" ||
            key === "agreements" || key === "sessions" || key === "notifications" ||
            key === "feedback") {
            state[key] = data[key] || [];
        } else {
            state[key] = data;
        }
    });

    state.skillsData = results[keys.indexOf("skills")] || {};
    state.matchesData = results[keys.indexOf("matches")] || {};
    state.agreementsData = results[keys.indexOf("agreements")] || {};
    state.sessionsData = results[keys.indexOf("sessions")] || {};
    state.feedbackStats = (results[keys.indexOf("feedback")] || {}).stats || {};
    const studentsPayload = results[keys.indexOf("students")] || {};
    state.studentsMeta = {
        total: Number(studentsPayload.total),
        active: Number(studentsPayload.active),
        inactive: Number(studentsPayload.inactive)
    };

    state.studentMap = new Map(state.students.map(student => [student.id, student.name]));
    state.partnershipStudents = new Map();
    state.agreements.forEach(agreement => {
        if (agreement.partnershipId && Array.isArray(agreement.students)) {
            state.partnershipStudents.set(
                agreement.partnershipId,
                agreement.students.map(id => state.studentMap.get(id) || "Student").join(" & ")
            );
        }
    });

    state.admin = state.settings.admin || state.admin;
}


/* =========================================================
   3. NAVIGATION
========================================================= */

const sectionTitles = {
    overview: "Dashboard Overview",
    students: "Student Management",
    skills: "Skill Management",
    matches: "Match Monitoring",
    agreements: "Agreement Monitoring",
    sessions: "Session Monitoring",
    ai: "AI Assistant Monitoring",
    notifications: "Notifications",
    balance: "Exchange Balance",
    reports: "Reports & Analytics",
    feedback: "Feedback Management",
    audit: "Audit Logs",
    settings: "Admin Settings"
};

function navigateTo(sectionName) {
    if (!sectionTitles[sectionName]) return;

    document.querySelectorAll(".dashboard-section").forEach(section => {
        section.classList.toggle("active", section.id === "section-" + sectionName);
    });

    document.querySelectorAll(".nav-link").forEach(button => {
        button.classList.toggle("active", button.dataset.section === sectionName);
    });

    $("pageTitle").textContent = sectionTitles[sectionName];
    $("breadcrumbCurrent").textContent = sectionTitles[sectionName];
    $("sidebar").classList.remove("open");

    renderSection(sectionName);
    window.scrollTo({ top: 0, behavior: "smooth" });
}

document.querySelectorAll(".nav-link").forEach(button => {
    button.addEventListener("click", () => navigateTo(button.dataset.section));
});

document.querySelectorAll("[data-go]").forEach(button => {
    button.addEventListener("click", () => navigateTo(button.dataset.go));
});

$("menuToggle").addEventListener("click", () => $("sidebar").classList.add("open"));
$("sidebarClose").addEventListener("click", () => $("sidebar").classList.remove("open"));
$("topNotificationButton").addEventListener("click", () => navigateTo("notifications"));
$("logoutBtn").addEventListener("click", () => LumoraAPI.logout("index.html"));
$("resetDemoButton").addEventListener("click", () => LumoraAPI.logout("index.html"));


/* =========================================================
   4. STUDENT MANAGEMENT
========================================================= */

function renderStudentStats() {
    const students = state.students;
    const meta = state.studentsMeta || {};
    const total = Number.isFinite(meta.total) ? meta.total : students.length;
    const active = Number.isFinite(meta.active)
        ? meta.active
        : students.filter(s => s.status === "active").length;
    const inactive = Number.isFinite(meta.inactive) ? meta.inactive : total - active;

    // Overview KPI cards (#totalStudents, #activeStudents) are owned by renderOverviewStats()
    $("studentTotalMini").textContent = total;
    $("studentActiveMini").textContent = active;
    $("studentInactiveMini").textContent = inactive;
    $("studentNavCount").textContent = total;
}

function renderRecentStudents() {
    const students = state.overview.recentStudents || [];
    $("recentStudentsBody").innerHTML = students.length ? students.map(student => `
        <tr>
            <td>
                <div class="student-cell">
                    <span class="student-avatar">${escapeHTML(student.initials || initials(student.name))}</span>
                    <span><strong>${escapeHTML(student.name)}</strong><small>${escapeHTML(student.role || "Student")}</small></span>
                </div>
            </td>
            <td>${escapeHTML(student.email)}</td>
            <td>${statusBadge(student.status)}</td>
            <td>${formatDate(student.joined)}</td>
        </tr>
    `).join("") : emptyRow(4);
}

function renderStudents() {
    const students = state.students;
    const search = $("studentSearch").value.toLowerCase().trim();
    const status = $("studentStatusFilter").value;

    const filtered = students.filter(student => {
        const text = [student.name, student.email, student.department, student.section]
            .join(" ").toLowerCase();
        return text.includes(search) && (status === "all" || student.status === status);
    });

    $("studentsTableBody").innerHTML = filtered.length ? filtered.map(student => `
        <tr>
            <td>
                <div class="student-cell">
                    <span class="student-avatar">${escapeHTML(student.initials || initials(student.name))}</span>
                    <span><strong>${escapeHTML(student.name)}</strong><small>${escapeHTML(student.role || "Student")}</small></span>
                </div>
            </td>
            <td>${escapeHTML(student.email)}</td>
            <td>${escapeHTML(student.department || "—")} ${student.section ? "· " + escapeHTML(student.section) : ""}</td>
            <td>${statusBadge(student.status)}</td>
            <td>${formatDate(student.joined)}</td>
            <td>
                <div class="action-buttons">
                    <button class="action-button" data-edit-student="${escapeHTML(student.id)}">Edit</button>
                    <button class="action-button" data-toggle-student="${escapeHTML(student.id)}">${student.status === "active" ? "Deactivate" : "Activate"}</button>
                    <button class="action-button delete" data-delete-student="${escapeHTML(student.id)}">Delete</button>
                </div>
            </td>
        </tr>
    `).join("") : emptyRow(6, "No students found.");

    $("studentResultCount").textContent =
        `Showing ${filtered.length} of ${students.length} students`;

    renderStudentStats();
    renderRecentStudents();
}

function openStudentForm(student = null) {
    openModal(student ? "Edit Student" : "Add Student", [
        { name: "name", label: "Full name", value: student?.name || "", required: true },
        { name: "email", label: "Email address", type: "email", value: student?.email || "", required: true },
        { name: "department", label: "Department", value: student?.department || "" },
        { name: "section", label: "Section", value: student?.section || "" },
        {
            name: "status",
            label: "Account status",
            type: "select",
            value: student?.status || "active",
            options: ["active", "inactive", "suspended", "banned"]
        }
    ], async values => {
        if (student) {
            await LumoraAPI.patch("/api/admin/students/" + encodeURIComponent(student.id), values);
            showToast("Student details updated.");
        } else {
            const data = await LumoraAPI.post("/api/admin/students", values);
            const hint = data.credentialsEmailed
                ? " Temporary credentials were emailed privately to the student."
                : " Credentials email could not be sent; check the backend console.";
            showToast((data.message || "Student created.") + hint);
        }
        await refreshAll();
        renderStudents();
        refreshDashboard();
        return true;
    });
}

$("addStudentButton").addEventListener("click", () => openStudentForm());

$("studentsTableBody").addEventListener("click", async event => {
    const editButton = event.target.closest("[data-edit-student]");
    const toggleButton = event.target.closest("[data-toggle-student]");
    const deleteButton = event.target.closest("[data-delete-student]");

    try {
        if (editButton) {
            const student = state.students.find(s => s.id === editButton.dataset.editStudent);
            if (student) openStudentForm(student);
        }

        if (toggleButton) {
            const student = state.students.find(s => s.id === toggleButton.dataset.toggleStudent);
            if (!student) return;
            await LumoraAPI.patch("/api/admin/students/" + encodeURIComponent(student.id), {
                status: student.status === "active" ? "inactive" : "active"
            });
            await refreshAll();
            renderStudents();
            refreshDashboard();
            showToast("Student status updated.");
        }

        if (deleteButton) {
            const id = deleteButton.dataset.deleteStudent;
            const student = state.students.find(s => s.id === id);
            if (!student) return;
            if (!confirm(`Delete the account for ${student.name}? This cannot be undone.`)) return;
            await LumoraAPI.delete("/api/admin/students/" + encodeURIComponent(id));
            await refreshAll();
            renderStudents();
            refreshDashboard();
            showToast("Student deleted.");
        }
    } catch (error) {
        handleApiError(error);
    }
});

$("studentSearch").addEventListener("input", renderStudents);
$("studentStatusFilter").addEventListener("change", renderStudents);


/* =========================================================
   5. SKILL MANAGEMENT
========================================================= */

function renderSkills() {
    const skills = state.skills;
    const search = $("skillSearch").value.toLowerCase().trim();
    const categorySelect = $("skillCategoryFilter");
    const categories = state.skillsData?.categories ||
        [...new Set(skills.map(s => s.category).filter(Boolean))].sort();
    const previous = categorySelect.value;

    categorySelect.innerHTML = `<option value="all">All categories</option>` +
        categories.map(item => `<option value="${escapeHTML(item)}">${escapeHTML(item)}</option>`).join("");
    categorySelect.value = categories.includes(previous) ? previous : "all";

    const filtered = skills.filter(skill => {
        const text = [skill.name, skill.category, skill.description]
            .join(" ").toLowerCase();
        return text.includes(search) &&
            (categorySelect.value === "all" || skill.category === categorySelect.value);
    });

    $("skillsGrid").innerHTML = filtered.length ? filtered.map(skill => `
        <article class="skill-card">
            <span class="skill-category">${escapeHTML(skill.category)}</span>
            <h3>${escapeHTML(skill.name)}</h3>
            <p>${escapeHTML(skill.description || skill.level || "Catalog skill")}</p>
            <div class="skill-card-footer">
                <span>Community skill</span>
                <button class="action-button delete" data-delete-skill="${escapeHTML(skill.id)}">Remove</button>
            </div>
        </article>
    `).join("") : emptyBlock("No skills found.");

    const stats = state.skillsData?.stats || {};
    $("skillTotal").textContent = stats.total ?? skills.length;
    $("skillCategories").textContent = stats.categories ?? categories.length;
    $("skillOwners").textContent = stats.owners ?? 0;
}

$("skillSearch").addEventListener("input", renderSkills);
$("skillCategoryFilter").addEventListener("change", renderSkills);

$("addSkillButton").addEventListener("click", () => {
    openModal("Add Skill", [
        { name: "name", label: "Skill name", required: true },
        {
            name: "category",
            label: "Category",
            type: "select",
            value: "technology",
            options: ["technology", "design", "programming", "engineering", "business", "languages", "other"]
        },
        { name: "description", label: "Description" }
    ], async values => {
        await LumoraAPI.post("/api/admin/skills", values);
        await refreshAll();
        renderSkills();
        showToast("Skill added successfully.");
        return true;
    });
});

$("skillsGrid").addEventListener("click", async event => {
    const button = event.target.closest("[data-delete-skill]");
    if (!button) return;
    if (!confirm("Remove this skill from the catalog?")) return;

    try {
        await LumoraAPI.delete("/api/admin/skills/" + encodeURIComponent(button.dataset.deleteSkill));
        await refreshAll();
        renderSkills();
        showToast("Skill removed.");
    } catch (error) {
        handleApiError(error);
    }
});


/* =========================================================
   6. MATCH MONITORING
========================================================= */

function renderMatches() {
    const matches = state.matches;
    const search = $("matchSearch").value.toLowerCase().trim();
    const status = $("matchStatusFilter").value;

    const filtered = matches.filter(match => {
        const text = [
            match.senderName,
            match.receiverName,
            match.offeredSkill,
            match.requestedSkill
        ].join(" ").toLowerCase();
        return text.includes(search) && (status === "all" || match.status === status);
    });

    $("matchesTableBody").innerHTML = filtered.length ? filtered.map(match => `
        <tr>
            <td>${escapeHTML(match.senderName)}</td>
            <td>${escapeHTML(match.receiverName)}</td>
            <td>${escapeHTML(match.offeredSkill)} ↔ ${escapeHTML(match.requestedSkill)}</td>
            <td>${statusBadge(match.status)}</td>
            <td>${formatDate(match.createdAt)}</td>
        </tr>
    `).join("") : emptyRow(5);

    const stats = state.matchesData?.stats || {};
    $("matchTotal").textContent = stats.total ?? matches.length;
    $("matchPending").textContent = stats.pending ?? matches.filter(m => m.status === "pending").length;
    $("matchAccepted").textContent = stats.accepted ?? matches.filter(m => m.status === "accepted").length;
}

$("matchSearch").addEventListener("input", renderMatches);
$("matchStatusFilter").addEventListener("change", renderMatches);


/* =========================================================
   7. AGREEMENT MONITORING
========================================================= */

function renderAgreements() {
    const agreements = state.agreements;
    const search = $("agreementSearch").value.toLowerCase().trim();
    const status = $("agreementStatusFilter").value;

    const described = agreements.map(item => ({
        ...item,
        displayId: item.id.slice(0, 8),
        studentNames: (item.students || [])
            .map(id => state.studentMap.get(id) || "Student")
            .join(" & "),
        exchange: item.learningGoals || ""
    }));

    const filtered = described.filter(item => {
        const text = [item.displayId, item.studentNames, item.exchange]
            .join(" ").toLowerCase();
        return text.includes(search) && (status === "all" || item.status === status);
    });

    $("agreementsTableBody").innerHTML = filtered.length ? filtered.map(item => `
        <tr>
            <td><strong>${escapeHTML(item.displayId)}</strong></td>
            <td>${escapeHTML(item.studentNames || "—")}</td>
            <td>${escapeHTML(item.exchange || "—")}</td>
            <td>${statusBadge(item.status)}</td>
            <td>${formatDate(item.createdAt)}</td>
        </tr>
    `).join("") : emptyRow(5);

    const stats = state.agreementsData?.stats || {};
    $("agreementTotal").textContent = stats.total ?? agreements.length;
    $("agreementActive").textContent = stats.active ?? agreements.filter(a => a.status === "active").length;
    $("agreementCompleted").textContent = stats.completed ?? agreements.filter(a => a.status === "completed").length;
}

$("agreementSearch").addEventListener("input", renderAgreements);
$("agreementStatusFilter").addEventListener("change", renderAgreements);


/* =========================================================
   8. SESSION MONITORING
========================================================= */

function renderSessions() {
    const sessions = state.sessions;
    const search = $("sessionSearch").value.toLowerCase().trim();
    const status = $("sessionStatusFilter").value;

    const filtered = sessions.filter(item => {
        const students = state.partnershipStudents.get(item.partnershipId) || "Partnership";
        const text = [item.topic, students, item.date].join(" ").toLowerCase();
        return text.includes(search) && (status === "all" || item.status === status);
    });

    $("sessionsTableBody").innerHTML = filtered.length ? filtered.map(item => `
        <tr>
            <td><strong>${escapeHTML(item.topic)}</strong><br><small>${escapeHTML(item.id.slice(0, 8))}</small></td>
            <td>${escapeHTML(state.partnershipStudents.get(item.partnershipId) || "Partnership")}</td>
            <td>${Number(item.durationMinutes) || 0} min</td>
            <td>${statusBadge(item.status)}</td>
            <td>${formatDate(item.date)}</td>
        </tr>
    `).join("") : emptyRow(5);

    const stats = state.sessionsData?.stats || {};
    $("sessionTotal").textContent = stats.total ?? sessions.length;
    $("sessionCompleted").textContent = stats.completed ?? sessions.filter(s => s.status === "completed").length;
    $("sessionUpcoming").textContent = stats.upcoming ?? sessions.filter(s => s.status === "upcoming").length;
}

$("sessionSearch").addEventListener("input", renderSessions);
$("sessionStatusFilter").addEventListener("change", renderSessions);


/* =========================================================
   9. AI ASSISTANT MONITORING
========================================================= */

function renderAI() {
    const activity = state.ai.activity || [];
    const stats = state.ai.stats || {};

    $("aiQuestions").textContent = stats.questions ?? activity.length;
    $("aiUsers").textContent = stats.distinctUsers ?? 0;
    $("aiFeedback").textContent = stats.aiFeedback ?? 0;

    $("aiTableBody").innerHTML = activity.length ? activity.map(item => `
        <tr>
            <td>${escapeHTML(item.student)}</td>
            <td>${escapeHTML(item.topic)}</td>
            <td>${escapeHTML(item.activity)}</td>
            <td>${formatDate(item.date)}</td>
        </tr>
    `).join("") : emptyRow(4, "No AI activity recorded yet.");
}


/* =========================================================
   10. NOTIFICATIONS
========================================================= */

function renderNotifications() {
    const notifications = state.notifications;
    const search = $("notificationSearch").value.toLowerCase().trim();
    const filter = $("notificationFilter").value;

    const filtered = notifications.filter(item => {
        const text = [item.title, item.message].join(" ").toLowerCase();
        const readMatches = filter === "all" ||
            (filter === "read" && item.read) ||
            (filter === "unread" && !item.read);
        return text.includes(search) && readMatches;
    });

    $("notificationList").innerHTML = filtered.length ? filtered.map(item => `
        <article class="notification-item ${item.read ? "" : "unread"}">
            <div class="notification-icon">♧</div>
            <div class="notification-copy">
                <strong>${escapeHTML(item.title)}</strong>
                <p>${escapeHTML(item.message)}</p>
                <small>${formatDate(item.createdAt)}</small>
            </div>
            <div class="action-buttons">
                ${item.read ? "" : `<button class="action-button" data-read-notification="${escapeHTML(item.id)}">Mark read</button>`}
                <button class="action-button delete" data-delete-notification="${escapeHTML(item.id)}">Delete</button>
            </div>
        </article>
    `).join("") : emptyBlock("No notifications found.");
}

$("notificationSearch").addEventListener("input", renderNotifications);
$("notificationFilter").addEventListener("change", renderNotifications);

$("notificationList").addEventListener("click", async event => {
    const readButton = event.target.closest("[data-read-notification]");
    const deleteButton = event.target.closest("[data-delete-notification]");

    try {
        if (readButton) {
            await LumoraAPI.patch(
                "/api/notifications/" + encodeURIComponent(readButton.dataset.readNotification),
                { read: true }
            );
            await refreshAll();
            renderNotifications();
            showToast("Notification marked as read.");
        }

        if (deleteButton) {
            await LumoraAPI.delete(
                "/api/notifications/" + encodeURIComponent(deleteButton.dataset.deleteNotification)
            );
            await refreshAll();
            renderNotifications();
            showToast("Notification deleted.");
        }
    } catch (error) {
        handleApiError(error);
    }
});

$("markAllReadButton").addEventListener("click", async () => {
    try {
        await LumoraAPI.post("/api/notifications/read-all", {});
        await refreshAll();
        renderNotifications();
        showToast("All notifications marked as read.");
    } catch (error) {
        handleApiError(error);
    }
});

$("broadcastButton").addEventListener("click", () => {
    openModal("Send Broadcast", [
        { name: "title", label: "Announcement title", required: true },
        { name: "message", label: "Message", type: "textarea", required: true }
    ], async values => {
        const data = await LumoraAPI.post("/api/admin/notifications/broadcast", values);
        await refreshAll();
        renderNotifications();
        showToast(`Broadcast sent to ${data.recipients ?? 0} active student${data.recipients === 1 ? "" : "s"}.`);
        return true;
    });
});


/* =========================================================
   11. EXCHANGE BALANCE MONITORING
========================================================= */

function renderBalance() {
    const transactions = state.balance.transactions || [];
    const stats = state.balance.stats || {};
    const search = $("balanceSearch").value.toLowerCase().trim();
    const type = $("balanceTypeFilter").value;
    const statusTypes = ["pending", "completed", "disputed", "cancelled"];
    const seenDisputeGroups = new Set();

    const filtered = transactions.filter(item => {
        const text = [item.studentName, item.description, item.skill]
            .join(" ").toLowerCase();
        const typeMatch = type === "all" ||
            (statusTypes.includes(type) ? item.status === type : item.type === type);
        return text.includes(search) && typeMatch;
    });

    $("balanceTableBody").innerHTML = filtered.length ? filtered.map(item => {
        let disputeAction = "";
        if (item.status === "disputed" && !seenDisputeGroups.has(item.exchangeId)) {
            seenDisputeGroups.add(item.exchangeId);
            disputeAction = `
                <button type="button" class="secondary-button" data-resolve-dispute="${escapeHTML(item.exchangeId)}">Resolve</button>
            `;
        }
        return `
        <tr>
            <td>${escapeHTML(item.studentName)}</td>
            <td>${escapeHTML(item.description || item.skill || "Credit transaction")}</td>
            <td>${statusBadge(item.type)}</td>
            <td>${statusBadge(item.status || "completed")}</td>
            <td><strong>${item.type === "spent" ? "−" : "+"}${Number(item.credits) || 0}</strong></td>
            <td>${formatDate(item.createdAt)}</td>
            <td>${disputeAction || "—"}</td>
        </tr>
    `;
    }).join("") : emptyRow(7);

    $("balanceTransactions").textContent = stats.count ?? transactions.length;
    $("balanceEarned").textContent = stats.earned ?? 0;
    $("balanceSpent").textContent = stats.spent ?? 0;
    $("balanceDisputed").textContent = stats.disputedGroups ?? seenDisputeGroups.size;
}

document.addEventListener("click", event => {
    const button = event.target.closest("[data-resolve-dispute]");
    if (!button) return;

    const groupId = button.dataset.resolveDispute;
    openModal("Resolve Credit Dispute", [
        {
            name: "action",
            label: "Decision",
            type: "select",
            value: "cancel",
            options: [
                { value: "cancel", label: "Cancel exchange (no credits move)" },
                { value: "complete", label: "Complete exchange (transfer credits)" }
            ]
        },
        { name: "reason", label: "Reason (shared with both students)", type: "textarea", required: true }
    ], async values => {
        const reason = (values.reason || "").trim();
        if (reason.length < 3) {
            showToast("Please enter a brief reason (at least 3 characters).");
            return false;
        }
        await LumoraAPI.post(
            "/api/admin/balance/disputes/" + encodeURIComponent(groupId) + "/resolve",
            { action: values.action, reason }
        );
        await refreshAll();
        renderBalance();
        showToast("Dispute resolved and both students notified.");
        return true;
    });
});

$("balanceSearch").addEventListener("input", renderBalance);
$("balanceTypeFilter").addEventListener("change", renderBalance);

$("adjustBalanceButton").addEventListener("click", () => {
    const studentOptions = state.students.map(student => ({
        value: student.id,
        label: `${student.name} (${student.email})`
    }));
    if (!studentOptions.length) {
        showToast("Add a student before adjusting credits.");
        return;
    }
    openModal("Adjust Student Credits", [
        { name: "userId", label: "Student", type: "select", options: studentOptions, required: true },
        { name: "direction", label: "Transaction type", type: "select", value: "bonus", options: ["bonus", "adjustment", "refund"] },
        { name: "credits", label: "Credits", type: "number", value: "2", required: true },
        { name: "reason", label: "Reason", required: true }
    ], async values => {
        const credits = Number(values.credits);
        if (!Number.isInteger(credits) || credits <= 0) {
            showToast("Credits must be a positive whole number.");
            return false;
        }
        await LumoraAPI.post("/api/admin/balance/adjust", {
            userId: values.userId,
            direction: values.direction,
            credits,
            reason: values.reason.trim()
        });
        await refreshAll();
        renderBalance();
        showToast("Credit adjustment recorded.");
        return true;
    });
});


/* =========================================================
   12. REPORTS AND CHARTS
========================================================= */

function createOrUpdateChart(canvasId, existingChart, config) {
    const canvas = $(canvasId);
    if (!canvas || typeof Chart === "undefined") return existingChart;
    if (existingChart) existingChart.destroy();
    return new Chart(canvas, config);
}

function renderReports() {
    const summary = state.reports.summary || {};
    const students = state.students;
    const active = students.filter(s => s.status === "active").length;
    const inactive = students.length - active;

    $("reportStudents").textContent = summary.totalStudents ?? students.length;
    $("reportPartnerships").textContent = summary.acceptedPartnerships ?? 0;
    $("reportSkills").textContent = summary.totalSkills ?? 0;

    $("reportSummary").innerHTML = [
        ["Registered students", summary.totalStudents ?? 0],
        ["Active students", summary.activeStudents ?? active],
        ["Inactive students", students.length - (summary.activeStudents ?? active)],
        ["Skills listed", summary.totalSkills ?? 0],
        ["Match requests", summary.matchRequests ?? 0],
        ["Accepted partnerships", summary.acceptedPartnerships ?? 0],
        ["Agreements", summary.agreements ?? 0],
        ["Learning sessions", summary.sessions ?? 0],
        ["Pending feedback", summary.pendingFeedback ?? 0]
    ].map(([label, value]) => `
        <div class="report-line"><span>${escapeHTML(label)}</span><strong>${value}</strong></div>
    `).join("");

    statusChartInstance = createOrUpdateChart("statusChart", statusChartInstance, {
        type: "doughnut",
        data: {
            labels: ["Active", "Inactive"],
            datasets: [{
                data: [summary.activeStudents ?? active, inactive],
                backgroundColor: ["#4DAB73", "#E64B3C"],
                borderWidth: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { position: "bottom" } }
        }
    });

    platformChartInstance = createOrUpdateChart("platformChart", platformChartInstance, {
        type: "bar",
        data: {
            labels: ["Skills", "Matches", "Agreements", "Sessions"],
            datasets: [{
                label: "Records",
                data: [
                    summary.totalSkills ?? 0,
                    summary.matchRequests ?? 0,
                    summary.agreements ?? 0,
                    summary.sessions ?? 0
                ],
                backgroundColor: ["#F4C542", "#3478D4", "#4DAB73", "#E64B3C"],
                borderRadius: 7
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } }
        }
    });
}

function renderActivityChart() {
    const series = state.overview.activitySeries || [];
    activityChartInstance = createOrUpdateChart("activityChart", activityChartInstance, {
        type: "line",
        data: {
            labels: series.map(item => item.label),
            datasets: [
                {
                    label: "New students",
                    data: series.map(item => item.students),
                    borderColor: "#3478D4",
                    backgroundColor: "rgba(52,120,212,.12)",
                    fill: true,
                    tension: .4,
                    pointRadius: 4
                },
                {
                    label: "Match requests",
                    data: series.map(item => item.matches),
                    borderColor: "#F4C542",
                    tension: .4,
                    pointRadius: 3
                },
                {
                    label: "Sessions",
                    data: series.map(item => item.sessions),
                    borderColor: "#4DAB73",
                    tension: .4,
                    pointRadius: 3
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { position: "bottom" } },
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } }
        }
    });
}


/* =========================================================
   13. FEEDBACK MANAGEMENT
========================================================= */

function renderFeedback() {
    const feedback = state.feedback;
    const stats = state.feedbackStats || {};
    const search = $("feedbackSearch").value.toLowerCase().trim();
    const filter = $("feedbackFilter").value;

    const filtered = feedback.filter(item => {
        const text = [item.student, item.message].join(" ").toLowerCase();
        return text.includes(search) && (filter === "all" || item.status === filter);
    });

    $("feedbackList").innerHTML = filtered.length ? filtered.map(item => {
        const rating = Math.max(0, Math.min(5, Number(item.rating) || 0));
        return `
            <article class="feedback-card">
                <h3>${escapeHTML(item.student)}</h3>
                <div class="feedback-stars">${"★".repeat(rating)}${"☆".repeat(5 - rating)}</div>
                <p>${escapeHTML(item.message)}</p>
                ${item.adminNote ? `<p class="info-note">Admin note: ${escapeHTML(item.adminNote)}</p>` : ""}
                <div class="feedback-meta">
                    <span>${formatDate(item.date)} · ${escapeHTML(item.category || "platform")}</span>
                    ${statusBadge(item.status)}
                    <button class="action-button" data-review-feedback="${escapeHTML(item.id)}">${item.status === "pending" ? "Review with note" : "Add note"}</button>
                    ${item.status !== "resolved" ? `<button class="action-button" data-resolve-feedback="${escapeHTML(item.id)}">Resolve</button>` : ""}
                </div>
            </article>
        `;
    }).join("") : emptyBlock("No feedback found.");

    $("feedbackTotal").textContent = stats.total ?? feedback.length;
    $("feedbackAverage").textContent = stats.average ? Number(stats.average).toFixed(1) + "/5" : "—";
    $("feedbackPending").textContent = stats.pending ?? feedback.filter(f => f.status === "pending").length;
}

$("feedbackSearch").addEventListener("input", renderFeedback);
$("feedbackFilter").addEventListener("change", renderFeedback);

$("feedbackList").addEventListener("click", event => {
    const reviewButton = event.target.closest("[data-review-feedback]");
    const resolveButton = event.target.closest("[data-resolve-feedback]");

    const findFeedback = id => state.feedback.find(item => item.id === id);

    if (reviewButton) {
        const item = findFeedback(reviewButton.dataset.reviewFeedback);
        if (!item) return;
        openModal("Review Feedback", [
            { name: "status", label: "Status", type: "select", value: item.status === "pending" ? "reviewed" : item.status, options: ["reviewed", "resolved", "pending"] },
            { name: "adminNote", label: "Admin note", type: "textarea", value: item.adminNote || "" }
        ], async values => {
            await LumoraAPI.patch(
                "/api/admin/feedback/" + encodeURIComponent(item.id),
                { status: values.status, adminNote: values.adminNote.trim() }
            );
            await refreshAll();
            renderFeedback();
            showToast("Feedback updated.");
            return true;
        });
    }

    if (resolveButton) {
        const item = findFeedback(resolveButton.dataset.resolveFeedback);
        if (!item) return;
        LumoraAPI.patch(
            "/api/admin/feedback/" + encodeURIComponent(item.id),
            { status: "resolved" }
        ).then(async () => {
            await refreshAll();
            renderFeedback();
            showToast("Feedback marked as resolved.");
        }).catch(handleApiError);
    }
});


/* =========================================================
   13B. AUDIT LOGS
========================================================= */

function renderAuditLogs() {
    const logs = state.audit.logs || [];
    const search = $("auditSearch").value.toLowerCase().trim();
    const filter = $("auditActionFilter").value;

    const filtered = logs.filter(item => {
        const details = typeof item.details === "string"
            ? item.details
            : JSON.stringify(item.details || {});
        const text = [item.action, item.adminName, item.targetType, item.targetId, details]
            .join(" ").toLowerCase();
        const actionMatches = filter === "all" ||
            (filter === "student" ? String(item.action).startsWith("student.") : item.action === filter);
        return text.includes(search) && actionMatches;
    });

    $("auditLogsBody").innerHTML = filtered.length ? filtered.map(item => `
        <tr>
            <td><strong>${escapeHTML(item.action)}</strong><br><small>${escapeHTML(item.adminName || "System")}</small></td>
            <td>${escapeHTML(item.targetType || "—")}<br><small>${escapeHTML(item.targetId || "")}</small></td>
            <td><small>${escapeHTML(JSON.stringify(item.details || {}))}</small></td>
            <td>${formatDate(item.createdAt)}</td>
        </tr>
    `).join("") : emptyRow(4, "No audit records found.");

    $("auditTotal").textContent = logs.length;
    $("auditBroadcasts").textContent = logs.filter(item => item.action === "notification.broadcast").length;
    $("auditAdjustments").textContent = logs.filter(item => item.action === "balance.adjust").length;
}

$("auditSearch").addEventListener("input", renderAuditLogs);
$("auditActionFilter").addEventListener("change", renderAuditLogs);
$("refreshAuditButton").addEventListener("click", async () => {
    try {
        state.audit = await LumoraAPI.get("/api/admin/audit-logs");
        renderAuditLogs();
        showToast("Audit logs refreshed.");
    } catch (error) {
        handleApiError(error);
    }
});


/* =========================================================
   14. REUSABLE MODAL SYSTEM
========================================================= */

function openModal(title, fields, onSubmit) {
    $("modalTitle").textContent = title;
    $("modalFields").innerHTML = fields.map(field => {
        const value = field.value ?? "";
        const required = field.required ? "required" : "";

        if (field.type === "select") {
            const options = (field.options || []).map(option =>
                typeof option === "object"
                    ? { value: option.value, label: option.label }
                    : { value: option, label: option }
            );
            return `
                <div class="modal-field">
                    <label for="modal-${escapeHTML(field.name)}">${escapeHTML(field.label)}</label>
                    <select id="modal-${escapeHTML(field.name)}" name="${escapeHTML(field.name)}" ${required}>
                        ${options.map(option =>
                            `<option value="${escapeHTML(option.value)}" ${option.value === value ? "selected" : ""}>${escapeHTML(option.label)}</option>`
                        ).join("")}
                    </select>
                </div>
            `;
        }

        if (field.type === "textarea") {
            return `
                <div class="modal-field">
                    <label for="modal-${escapeHTML(field.name)}">${escapeHTML(field.label)}</label>
                    <textarea id="modal-${escapeHTML(field.name)}" name="${escapeHTML(field.name)}" ${required}>${escapeHTML(value)}</textarea>
                </div>
            `;
        }

        return `
            <div class="modal-field">
                <label for="modal-${escapeHTML(field.name)}">${escapeHTML(field.label)}</label>
                <input id="modal-${escapeHTML(field.name)}" name="${escapeHTML(field.name)}"
                    type="${escapeHTML(field.type || "text")}"
                    ${field.type === "number" ? 'min="1" step="1"' : ""}
                    value="${escapeHTML(value)}" ${required}>
            </div>
        `;
    }).join("");

    modalSubmitHandler = onSubmit;
    $("modalOverlay").classList.add("show");
    $("modalOverlay").setAttribute("aria-hidden", "false");
    $("modalSubmit").disabled = false;

    const firstInput = $("modalFields").querySelector("input, select, textarea");
    if (firstInput) firstInput.focus();
}

function closeModal() {
    $("modalOverlay").classList.remove("show");
    $("modalOverlay").setAttribute("aria-hidden", "true");
    $("modalForm").reset();
    modalSubmitHandler = null;
}

$("modalForm").addEventListener("submit", async event => {
    event.preventDefault();
    if (!modalSubmitHandler) return;

    const values = Object.fromEntries(new FormData(event.currentTarget).entries());
    $("modalSubmit").disabled = true;

    try {
        const result = await modalSubmitHandler(values);
        if (result !== false) closeModal();
    } catch (error) {
        handleApiError(error);
    } finally {
        $("modalSubmit").disabled = false;
    }
});

$("modalClose").addEventListener("click", closeModal);
$("modalCancel").addEventListener("click", closeModal);
$("modalOverlay").addEventListener("click", event => {
    if (event.target.id === "modalOverlay") closeModal();
});
document.addEventListener("keydown", event => {
    if (event.key === "Escape") closeModal();
});


/* =========================================================
   15. SAFE SERVER CSV EXPORTS
========================================================= */

$("exportStudentsButton").addEventListener("click", () => {
    window.location.assign(LumoraAPI.apiUrl("/api/admin/exports/students"));
});
$("exportBalanceButton").addEventListener("click", () => {
    window.location.assign(LumoraAPI.apiUrl("/api/admin/exports/transactions"));
});
$("exportReportButton").addEventListener("click", () => {
    window.location.assign(LumoraAPI.apiUrl("/api/admin/exports/report"));
});


/* =========================================================
   16. ADMIN SETTINGS
========================================================= */

function loadSettings() {
    const admin = state.admin || {};
    const settings = state.settings.settings || {};

    $("adminName").value = admin.name || "";
    $("adminEmail").value = admin.email || "";
    $("welcomeToggle").checked = settings.showWelcome !== false;
    $("compactToggle").checked = settings.compactTables === true;

    document.querySelector(".welcome-banner").style.display =
        settings.showWelcome === false ? "none" : "flex";
    document.body.classList.toggle("compact-tables", settings.compactTables === true);

    if (admin.name) {
        $("sidebarAdminName").textContent = admin.name;
        $("topAdminName").textContent = admin.name;
        const letters = initials(admin.name);
        $("sidebarAdminAvatar").textContent = letters;
        $("topAdminAvatar").textContent = letters;
    }
}

$("saveProfileButton").addEventListener("click", async () => {
    const name = $("adminName").value.trim();
    if (name.length < 2) {
        showToast("Enter a valid display name.");
        return;
    }

    try {
        await LumoraAPI.put("/api/admin/settings", { adminName: name });
        await refreshAll();
        loadSettings();
        showToast("Administrator profile saved.");
    } catch (error) {
        handleApiError(error);
    }
});

$("saveSettingsButton").addEventListener("click", async () => {
    try {
        await LumoraAPI.put("/api/admin/settings", {
            settings: {
                showWelcome: $("welcomeToggle").checked,
                compactTables: $("compactToggle").checked
            }
        });
        await refreshAll();
        loadSettings();
        showToast("Dashboard preferences saved.");
    } catch (error) {
        handleApiError(error);
    }
});


/* =========================================================
   17. DASHBOARD OVERVIEW
========================================================= */

function renderOverviewStats() {
    const kpis = state.overview.kpis || {};
    $("totalStudents").textContent = kpis.totalStudents ?? 0;
    $("activeStudents").textContent = kpis.activeStudents ?? 0;
    $("totalPartnerships").textContent = kpis.totalPartnerships ?? 0;
    $("totalSessions").textContent = kpis.totalSessions ?? 0;
}

function refreshDashboard() {
    renderOverviewStats();
    renderStudentStats();
    renderRecentStudents();
    renderActivityChart();
    renderReports();
    updateNotificationIndicator();
}

function updateNotificationIndicator() {
    const unread = state.notifications.filter(n => !n.read).length;
    const indicator = document.querySelector(".notification-indicator");
    if (indicator) indicator.style.display = unread ? "block" : "none";
}

function renderSection(section) {
    const renderers = {
        overview: refreshDashboard,
        students: renderStudents,
        skills: renderSkills,
        matches: renderMatches,
        agreements: renderAgreements,
        sessions: renderSessions,
        ai: renderAI,
        notifications: renderNotifications,
        balance: renderBalance,
        reports: renderReports,
        feedback: renderFeedback,
        audit: renderAuditLogs,
        settings: loadSettings
    };
    if (renderers[section]) renderers[section]();
}


/* =========================================================
   18. REFRESH BUTTON AND DATE
========================================================= */

function updateDate() {
    $("currentDate").textContent = new Date().toLocaleDateString("en-IN", {
        weekday: "short",
        day: "numeric",
        month: "short",
        year: "numeric"
    });
}

$("refreshButton").addEventListener("click", async () => {
    try {
        await refreshAll();
        refreshDashboard();
        const activeSection = document.querySelector(".dashboard-section.active");
        if (activeSection) renderSection(activeSection.id.replace("section-", ""));
        showToast("Dashboard refreshed.");
    } catch (error) {
        handleApiError(error);
    }
});


/* =========================================================
   19. INITIALIZE ADMIN DASHBOARD
========================================================= */

async function initializeAdminDashboard() {
    const user = await LumoraAPI.requireAuth({ admin: true });
    if (!user) return;

    state.admin = user;
    updateDate();
    loadSettings();

    try {
        await refreshAll();
        loadSettings();
        refreshDashboard();
        renderAI();
        navigateTo("overview");
        console.log("Lumora Exchange Admin Dashboard initialized.");
    } catch (error) {
        handleApiError(error);
    }
}

initializeAdminDashboard();
