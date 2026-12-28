/* =====================================================
   LUMORA EXCHANGE
   STUDENT MATCHING & EXCHANGE REQUEST SYSTEM
   Backend-integrated (session auth + live REST APIs)
===================================================== */

let currentUser = null;
let searchPreferences = { skill: "", level: "Any" };
let matches = [];
let incoming = [];
let sent = [];
let partnerships = [];
let peopleById = {};

const $ = id => document.getElementById(id);
const tabButtons = document.querySelectorAll(".tab-btn");


/* =========================================
   01. HELPERS
========================================= */

function escapeHTML(value) {

    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);

}


function showToast(message) {

    const toast = $("toast");

    if (!toast) {
        console.warn("Toast element not found:", message);
        return;
    }

    toast.textContent = message;

    toast.classList.add("show");

    clearTimeout(showToast.timer);

    showToast.timer = setTimeout(() => {
        toast.classList.remove("show");
    }, 2800);

}


function handleApiError(error) {

    console.error("Lumora matching API error:", error);

    showToast(
        error && error.message
            ? error.message
            : "Unable to reach the server."
    );

}


function avatarColor(id) {

    const colors = ["blue", "red", "green"];

    let hash = 0;

    for (const char of String(id || "")) {
        hash = (hash * 31 + char.charCodeAt(0)) % 997;
    }

    return colors[hash % colors.length];

}


function cachePerson(person) {

    if (!person || !person.id) return;

    peopleById[person.id] = Object.assign(
        {},
        peopleById[person.id] || {},
        person
    );

}


function getStudent(id, fallbackName) {

    return peopleById[id] || {
        id,
        name: fallbackName || "Lumora Student",
        initials: (fallbackName || "L").charAt(0).toUpperCase(),
        color: avatarColor(id),
        course: "",
        bio: "",
        offered: [],
        wanted: [],
        interests: []
    };

}


function skillTags(skills, wanted = false) {

    if (!skills || skills.length === 0) {
        return '<span class="detail-label">Not specified</span>';
    }

    return skills.map(skill => `

        <span class="skill-tag ${wanted ? "wanted" : ""}">
            ${escapeHTML(typeof skill === "string" ? skill : skill.name)}
        </span>

    `).join("");

}


function emptyState(icon, title, description) {

    return `

        <div class="empty-state">
            <div class="empty-icon">${icon}</div>
            <h3>${escapeHTML(title)}</h3>
            <p>${escapeHTML(description)}</p>
        </div>

    `;

}


/* =========================================
   02. LIVE DATA LOADING
========================================= */

async function loadMatchingData() {

    try {

        const data = await LumoraAPI.get("/api/matches/requests");

        incoming = data.incoming || [];
        sent = data.sent || [];

        for (const req of [...incoming, ...sent]) {
            cachePerson({
                id: req.senderId,
                name: req.senderName,
                initials: (req.senderName || "S").charAt(0).toUpperCase()
            });
            cachePerson({
                id: req.receiverId,
                name: req.receiverName,
                initials: (req.receiverName || "S").charAt(0).toUpperCase()
            });
        }

        const partnerData = await LumoraAPI.get("/api/partnerships");

        partnerships = partnerData.partnerships || [];

        for (const p of partnerships) {
            if (p.studentA) cachePerson(p.studentA);
            if (p.studentB) cachePerson(p.studentB);
        }

        await runDiscover();

        renderAll();

    } catch (error) {

        handleApiError(error);

    }

}


async function runDiscover() {

    if (!searchPreferences.skill) {
        matches = [];
        return;
    }

    try {

        const data = await LumoraAPI.get(
            "/api/matches/discover?" +
            new URLSearchParams({
                skill: searchPreferences.skill,
                level: searchPreferences.level || "Any"
            })
        );

        matches = data.matches || [];

        for (const item of matches) {
            cachePerson(item.student);
        }

    } catch (error) {

        matches = [];
        handleApiError(error);

    }

}


function renderAll() {

    renderStudents();
    renderRequests();
    renderSentRequests();
    renderOutgoingRequests();
    renderPartnerships();
    updateRequestCount();

}


/* =========================================
   03. DASHBOARD TABS
========================================= */

function openTab(tabName) {

    const selectedSection = $(tabName);

    if (!selectedSection) {
        console.error("Dashboard tab not found:", tabName);
        return;
    }

    tabButtons.forEach(button => {
        button.classList.toggle("active", button.dataset.tab === tabName);
    });

    document.querySelectorAll(".tab-content").forEach(section => {
        section.classList.toggle("active", section.id === tabName);
    });

    if (tabName === "requests") {
        renderRequests();
        renderOutgoingRequests();
    }

    if (tabName === "sentRequests") {
        renderSentRequests();
    }

    if (tabName === "partnerships") {
        renderPartnerships();
    }

}


tabButtons.forEach(button => {

    button.addEventListener("click", () => {
        openTab(button.dataset.tab);
    });

});


/* =========================================
   04. STUDENT DISCOVERY
========================================= */

const matchForm = $("matchForm");

if (matchForm) {

    matchForm.addEventListener("submit", async event => {

        event.preventDefault();

        const skill = $("skill").value.trim();
        const level = $("level").value;

        if (!skill || !level) {
            showToast("Please complete your search preferences.");
            return;
        }

        searchPreferences = { skill, level };

        await runDiscover();

        renderStudents();

        if ($("studentResults")) {
            $("studentResults").scrollIntoView({
                behavior: "smooth",
                block: "start"
            });
        }

    });

}


function renderStudents() {

    const container = $("studentResults");

    if (!container) return;

    if (!searchPreferences.skill) {
        container.innerHTML = emptyState(
            "🔎",
            "Search for a skill to learn",
            "Use the search above to discover reciprocal learning partners from your profile's teach and learn skills."
        );
        return;
    }

    if (matches.length === 0) {
        container.innerHTML = emptyState(
            "🔎",
            "No reciprocal matches found",
            "No students currently satisfy your skill search, preferred teaching level and reciprocal exchange requirements. Try another skill or choose Any teaching level."
        );
        return;
    }

    container.innerHTML = matches.map(match => {

        const other = match.student;

        let actionText = "Send Exchange Request";
        let disabled = "";

        if (match.hasPendingRequest) {
            actionText = match.pendingDirection === "sent"
                ? "Request Already Sent"
                : "Incoming Request Pending";
            disabled = "disabled";
        } else if (match.isConnected) {
            actionText = "Already Connected";
            disabled = "disabled";
        }

        return `

            <article class="student-card">

                <div class="student-top">

                    <div class="avatar ${escapeHTML(avatarColor(other.id))}">
                        ${escapeHTML(other.initials || (other.name || "S").charAt(0))}
                    </div>

                    <div>

                        <div class="student-name">
                            ${escapeHTML(other.name)}
                        </div>

                        <div class="student-subtitle">
                            ${escapeHTML(other.course || other.education || other.headline || "Lumora Student")}
                        </div>

                    </div>

                </div>

                <span class="status-pill">
                    ✓ RECIPROCAL MATCH
                </span>

                <div class="detail-label">
                    Skill you want to learn
                </div>

                <div class="skill-tags">

                    <span class="skill-tag wanted">
                        ${escapeHTML(match.matchedSkill)}
                    </span>

                </div>

                <div class="detail-label">
                    Partner's teaching proficiency
                </div>

                <span class="status-pill">
                    ${escapeHTML(match.matchedSkillLevel || "Not specified")}
                </span>

                <div class="detail-label">
                    Skills you can teach in return
                </div>

                <div class="skill-tags">
                    ${skillTags(match.reciprocalSkills)}
                </div>

                <div class="detail-label">
                    Partner's other offered skills
                </div>

                <div class="skill-tags">
                    ${skillTags(other.offered)}
                </div>

                <p class="card-description">
                    ${escapeHTML(other.location || "")}
                </p>

                <div class="card-actions">

                    <button
                        class="action-btn view-btn"
                        data-action="profile"
                        data-student="${escapeHTML(other.id)}">
                        View Full Profile
                    </button>

                    <button
                        class="action-btn request-btn"
                        data-action="send"
                        data-student="${escapeHTML(other.id)}"
                        data-offered="${escapeHTML(match.reciprocalSkills[0] || "")}"
                        data-requested="${escapeHTML(match.matchedSkill)}"
                        data-level="${escapeHTML(match.matchedSkillLevel || "")}"
                        ${disabled}>
                        ${actionText}
                    </button>

                </div>

            </article>

        `;

    }).join("");

}


/* =========================================
   05. VIEW STUDENT PROFILE
========================================= */

async function showProfile(studentId, requestId = null) {

    const modal = $("profileModal");
    const content = $("modalContent");

    if (!modal || !content) return;

    content.innerHTML = '<div class="profile-section"><p>Loading profile…</p></div>';
    modal.hidden = false;
    document.body.style.overflow = "hidden";

    try {

        const data = await LumoraAPI.get(
            "/api/profiles/" + encodeURIComponent(studentId)
        );

        const student = Object.assign(
            {},
            getStudent(studentId),
            data.profile
        );

        cachePerson(student);

        content.innerHTML = `

            <div class="profile-modal-top">

                <div class="avatar ${escapeHTML(avatarColor(student.id))}">
                    ${escapeHTML(student.initials || (student.name || "S").charAt(0))}
                </div>

                <h2>${escapeHTML(student.name)}</h2>

                <p class="student-subtitle">
                    ${escapeHTML(student.education || student.headline || "Lumora Student")}
                </p>

                <span class="status-pill">
                    LUMORA STUDENT
                </span>

            </div>

            <div class="profile-section">
                <h4>About Me</h4>
                <p>${escapeHTML(student.bio || "No bio added yet.")}</p>
            </div>

            <div class="profile-section">
                <h4>Education</h4>
                <p>${escapeHTML(student.education || "Not specified")}</p>
                <p>${escapeHTML(student.headline || "")}</p>
            </div>

            <div class="profile-section">
                <h4>Location</h4>
                <p>${escapeHTML(student.location || "Not specified")}</p>
            </div>

            <div class="profile-section">
                <h4>Skills I Can Teach</h4>
                <div class="skill-tags">
                    ${skillTags(student.teachSkills)}
                </div>
            </div>

            <div class="profile-section">
                <h4>Skills I Want To Learn</h4>
                <div class="skill-tags">
                    ${skillTags(student.learnSkills, true)}
                </div>
            </div>

            ${(student.projects || []).length ? `
                <div class="profile-section">
                    <h4>Projects</h4>
                    ${student.projects.map(project => `
                        <p>
                            <a href="${escapeHTML(project.url)}" target="_blank" rel="noopener noreferrer">
                                ${escapeHTML(project.name)} ↗
                            </a>
                        </p>
                    `).join("")}
                </div>
            ` : ""}

            ${requestId ? `

                <button
                    class="modal-primary"
                    data-action="review"
                    data-request="${escapeHTML(requestId)}">
                    Return to Exchange Request
                </button>

            ` : ""}

        `;

    } catch (error) {

        closeModal();
        handleApiError(error);

    }

}


function closeModal() {

    const modal = $("profileModal");

    if (modal) modal.hidden = true;

    document.body.style.overflow = "";

}


if ($("closeModal")) {
    $("closeModal").addEventListener("click", closeModal);
}

if ($("profileModal")) {

    $("profileModal").addEventListener("click", event => {
        if (event.target === $("profileModal")) closeModal();
    });

}

document.addEventListener("keydown", event => {
    if (event.key === "Escape") closeModal();
});


/* =========================================
   06. EXCHANGE REQUEST ACTIONS
========================================= */

async function sendRequest(receiverId, offeredSkill, requestedSkill, requestedLevel) {

    if (!offeredSkill || !requestedSkill) {
        showToast("Search for a reciprocal match before sending a request.");
        return;
    }

    try {

        await LumoraAPI.post("/api/matches/requests", {
            receiverId,
            offeredSkill,
            requestedSkill,
            requestedLevel: requestedLevel || null
        });

        await loadMatchingData();

        showToast("Reciprocal exchange request sent successfully!");

    } catch (error) {

        handleApiError(error);

    }

}


async function acceptRequest(requestId) {

    try {

        const data = await LumoraAPI.post(
            "/api/matches/requests/" + encodeURIComponent(requestId) + "/accept",
            {}
        );

        await loadMatchingData();

        showToast("Partnership successfully created!");

        if (data && data.partnership && data.partnership.id) {
            openTab("partnerships");
        }

    } catch (error) {

        handleApiError(error);

    }

}


async function declineRequest(requestId) {

    try {

        await LumoraAPI.post(
            "/api/matches/requests/" + encodeURIComponent(requestId) + "/decline",
            {}
        );

        await loadMatchingData();

        showToast("Exchange request declined.");

    } catch (error) {

        handleApiError(error);

    }

}


async function cancelRequest(requestId) {

    try {

        await LumoraAPI.post(
            "/api/matches/requests/" + encodeURIComponent(requestId) + "/cancel",
            {}
        );

        await loadMatchingData();

        showToast("Exchange request cancelled successfully.");

    } catch (error) {

        handleApiError(error);

    }

}


/* =========================================
   07. INCOMING REQUESTS
========================================= */

function renderRequests() {

    const container = $("incomingRequests");

    if (!container) return;

    const pending = incoming.filter(request => request.status === "pending");

    if (pending.length === 0) {

        container.innerHTML = emptyState(
            "📨",
            "No incoming requests yet",
            "When another student sends you an exchange request, it will appear here."
        );

        updateRequestCount();

        return;

    }

    container.innerHTML = pending.map(request => {

        const sender = getStudent(
            request.senderId,
            request.senderName
        );

        return `

            <article class="request-card">

                <div class="student-top">

                    <div class="avatar ${escapeHTML(avatarColor(sender.id))}">
                        ${escapeHTML(sender.initials)}
                    </div>

                    <div>

                        <h3>${escapeHTML(request.senderName || sender.name)}</h3>

                        <p>
                            Wants to connect with you for a skill exchange.
                        </p>

                    </div>

                </div>

                <div class="detail-label">
                    Proposed Exchange
                </div>

                <div class="skill-tags">

                    <span class="skill-tag">
                        Teaches: ${escapeHTML(request.offeredSkill)}
                    </span>

                    <span class="skill-tag wanted">
                        Wants: ${escapeHTML(request.requestedSkill)}
                    </span>

                </div>

                <span class="status-pill">
                    PENDING REVIEW
                </span>

                <div class="request-actions">

                    <button
                        class="action-btn view-btn"
                        data-action="profile"
                        data-student="${escapeHTML(request.senderId)}"
                        data-request="${escapeHTML(request.id)}">
                        View Sender Profile
                    </button>

                    <button
                        class="action-btn accept-btn"
                        data-action="accept"
                        data-request="${escapeHTML(request.id)}">
                        Accept
                    </button>

                    <button
                        class="action-btn decline-btn"
                        data-action="decline"
                        data-request="${escapeHTML(request.id)}">
                        Decline
                    </button>

                </div>

            </article>

        `;

    }).join("");

    updateRequestCount();

}


/* =========================================
   08. SENT REQUESTS & REQUEST HISTORY
========================================= */

function renderSentRequests() {

    const container = $("sentRequestsList");

    if (!container) return;

    if (sent.length === 0) {

        container.innerHTML = emptyState(
            "📤",
            "No sent requests yet",
            "Requests you send to other students will appear here. You can track their status from this section."
        );

        updateRequestCount();

        return;

    }

    container.innerHTML = sent.map(request => {

        const receiver = getStudent(
            request.receiverId,
            request.receiverName
        );

        const status = request.status || "pending";
        const statusClass = status.toLowerCase();

        const createdDate = request.createdAt
            ? new Date(request.createdAt).toLocaleString()
            : "Date unavailable";

        const updatedDate = request.updatedAt
            ? new Date(request.updatedAt).toLocaleString()
            : "";

        return `

            <article class="request-card sent-request-card">

                <div class="student-top">

                    <div class="avatar ${escapeHTML(avatarColor(receiver.id))}">
                        ${escapeHTML(receiver.initials)}
                    </div>

                    <div>

                        <h3>${escapeHTML(request.receiverName || receiver.name)}</h3>

                        <p>
                            You sent an exchange request to this student.
                        </p>

                    </div>

                </div>

                <div class="detail-label">
                    Proposed Exchange
                </div>

                <div class="skill-tags">

                    <span class="skill-tag">
                        You teach: ${escapeHTML(request.offeredSkill)}
                    </span>

                    <span class="skill-tag wanted">
                        You want to learn: ${escapeHTML(request.requestedSkill)}
                    </span>

                </div>

                <div class="sent-request-details">

                    <p>
                        <strong>Request status:</strong>

                        <span class="request-status status-${escapeHTML(statusClass)}">
                            ${escapeHTML(status.toUpperCase())}
                        </span>
                    </p>

                    <p>
                        <strong>Sent on:</strong>
                        ${escapeHTML(createdDate)}
                    </p>

                    ${updatedDate ? `

                        <p>
                            <strong>Last updated:</strong>
                            ${escapeHTML(updatedDate)}
                        </p>

                    ` : ""}

                </div>

                <div class="request-actions">

                    <button
                        class="action-btn view-btn"
                        data-action="profile"
                        data-student="${escapeHTML(request.receiverId)}">
                        View Student Profile
                    </button>

                    ${status === "pending" ? `

                        <button
                            class="action-btn decline-btn"
                            data-action="cancel"
                            data-request="${escapeHTML(request.id)}">
                            Cancel Request
                        </button>

                    ` : ""}

                </div>

            </article>

        `;

    }).join("");

    updateRequestCount();

}


/* =========================================
   09. OUTGOING REQUEST DISPLAY
========================================= */

function renderOutgoingRequests() {

    const container = $("outgoingRequests");

    if (!container) return;

    if (sent.length === 0) {

        container.innerHTML = emptyState(
            "📤",
            "No sent requests yet",
            "Requests you send to other students will appear here."
        );

        return;

    }

    container.innerHTML = sent.map(request => {

        const receiver = getStudent(
            request.receiverId,
            request.receiverName
        );

        const status = request.status || "pending";
        const statusClass = status.toLowerCase();

        return `

            <article class="request-card">

                <div class="student-top">

                    <div class="avatar ${escapeHTML(avatarColor(receiver.id))}">
                        ${escapeHTML(receiver.initials)}
                    </div>

                    <div>

                        <h3>${escapeHTML(request.receiverName || receiver.name)}</h3>

                        <p>
                            Your exchange request to this student.
                        </p>

                    </div>

                </div>

                <div class="skill-tags">

                    <span class="skill-tag">
                        Teaching: ${escapeHTML(request.offeredSkill)}
                    </span>

                    <span class="skill-tag wanted">
                        Learning: ${escapeHTML(request.requestedSkill)}
                    </span>

                </div>

                <span class="status-pill ${escapeHTML(statusClass)}">
                    ${escapeHTML(status.toUpperCase())}
                </span>

                <div class="request-actions">

                    <button
                        class="action-btn view-btn"
                        data-action="profile"
                        data-student="${escapeHTML(request.receiverId)}">
                        View Profile
                    </button>

                    ${status === "pending" ? `

                        <button
                            class="action-btn decline-btn"
                            data-action="cancel"
                            data-request="${escapeHTML(request.id)}">
                            Cancel Request
                        </button>

                    ` : ""}

                </div>

            </article>

        `;

    }).join("");

}


/* =========================================
   10. MY PARTNERSHIPS
========================================= */

function renderPartnerships() {

    const container = $("partnershipList");

    if (!container) return;

    if (partnerships.length === 0) {

        container.innerHTML = emptyState(
            "🤝",
            "No partnerships yet",
            "Once you accept an exchange request, your partnership will appear here."
        );

        return;

    }

    container.innerHTML = partnerships.map(partnership => {

        const partner = partnership.partner ||
            getStudent(
                (partnership.students || []).find(id => id !== currentUser?.id),
                "Lumora Student"
            );

        return `

            <article class="partnership-card">

                <div class="student-top">

                    <div class="avatar ${escapeHTML(avatarColor(partner.id))}">
                        ${escapeHTML(partner.initials || (partner.name || "L").charAt(0))}
                    </div>

                    <div>

                        <h3>${escapeHTML(partner.name)}</h3>

                        <span class="status-pill">
                            ${escapeHTML((partnership.status || "active").toUpperCase())} PARTNERSHIP
                        </span>

                    </div>

                </div>

                <p>
                    You and ${escapeHTML(partner.name)}
                    have successfully established a learning partnership.
                </p>

                <div class="skill-tags">

                    <span class="skill-tag">
                        Your teaching: ${escapeHTML(partnership.teachSkill || "")}
                    </span>

                    <span class="skill-tag wanted">
                        Your learning: ${escapeHTML(partnership.learnSkill || "")}
                    </span>

                </div>

                <button
                    class="action-btn view-btn"
                    data-action="profile"
                    data-student="${escapeHTML(partner.id)}">
                    View Partner Profile
                </button>

                <a
                    href="agreement.html?partnershipId=${encodeURIComponent(partnership.id)}"
                    class="action-btn view-btn">
                    Create / View Agreement →
                </a>

                <a
                    href="exchange.html?partnershipId=${encodeURIComponent(partnership.id)}"
                    class="action-btn view-btn">
                    Open Learning Workspace →
                </a>

            </article>

        `;

    }).join("");

}


/* =========================================
   11. NOTIFICATION COUNTERS
========================================= */

function updateRequestCount() {

    const incomingCount = incoming.filter(r => r.status === "pending").length;
    const sentCount = sent.filter(r => r.status === "pending").length;

    if ($("requestCount")) {
        $("requestCount").textContent = incomingCount;
    }

    if ($("sentRequestCount")) {
        $("sentRequestCount").textContent = sentCount;
    }

}


/* =========================================
   12. CENTRAL BUTTON HANDLER
========================================= */

document.addEventListener("click", event => {

    const button = event.target.closest("[data-action]");

    if (!button) return;

    const action = button.dataset.action;

    if (action === "profile") {
        showProfile(button.dataset.student, button.dataset.request || null);
    }

    else if (action === "send") {
        sendRequest(
            button.dataset.student,
            button.dataset.offered,
            button.dataset.requested,
            button.dataset.level
        );
    }

    else if (action === "accept") {
        acceptRequest(button.dataset.request);
    }

    else if (action === "decline") {
        declineRequest(button.dataset.request);
    }

    else if (action === "cancel") {
        cancelRequest(button.dataset.request);
    }

    else if (action === "review") {
        closeModal();
        openTab("requests");
    }

});


/* =========================================
   13. INITIALIZE APPLICATION
========================================= */

async function initializeLumoraMatching() {

    currentUser = await LumoraAPI.requireAuth();

    if (!currentUser) return;

    const activeAccount = $("activeAccount");

    if (activeAccount) {
        activeAccount.textContent =
            "Signed in as " + currentUser.name +
            " — " + (currentUser.department || "Lumora Member");
    }

    // Pre-fill discovery from the URL or the first skill the user wants to learn
    const requestedSkill = new URLSearchParams(window.location.search).get("skill");
    if (requestedSkill) {
        searchPreferences.skill = requestedSkill.trim();
        if ($("skill")) $("skill").value = searchPreferences.skill;
    } else {
        try {
            const profileData = await LumoraAPI.get("/api/profile/me");
            const firstWant = (profileData.profile?.learnSkills || [])[0];
            if (firstWant) {
                const name = typeof firstWant === "string" ? firstWant : firstWant.name;
                if (name) {
                    searchPreferences.skill = name;
                    if ($("skill")) $("skill").value = name;
                }
            }
        } catch (error) {
            handleApiError(error);
        }
    }

    if ($("logoutBtn")) {
        $("logoutBtn").addEventListener("click", () => LumoraAPI.logout("index.html"));
    }

    openTab("discover");

    await loadMatchingData();

    console.log("Lumora Exchange matching system initialized successfully.");

}


initializeLumoraMatching();
