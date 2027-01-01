
/* =====================================================
   LUMORA EXCHANGE
   EXCHANGE & GROW — BACKEND-INTEGRATED WORKSPACE
   ===================================================== */

let currentUser = null;
let partnerships = [];
let selectedPartnershipId = "";
let editingJournalId = null;
let workspace = {
    goals: [],
    tasks: [],
    sessions: [],
    resources: [],
    journal: []
};

const getElement = id => document.getElementById(id);


/* -------------------------
   01. HELPERS
-------------------------- */

function showToast(message) {

    const toast = getElement("toast");

    if (!toast) {
        console.warn("Toast element not found:", message);
        return;
    }

    toast.textContent = message;
    toast.classList.add("show");

    clearTimeout(showToast.timer);

    showToast.timer = setTimeout(() => {
        toast.classList.remove("show");
    }, 3000);

}


function handleApiError(error) {

    console.error("Lumora workspace API error:", error);

    showToast(
        error && error.message
            ? error.message
            : "Unable to reach the server."
    );

}


function createElement(tag, className, text) {
    const element = document.createElement(tag);

    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;

    return element;
}


function createEmptyState(icon, message) {
    const wrapper = createElement("div", "empty-state");

    wrapper.append(
        createElement("span", "", icon),
        createElement("p", "", message)
    );

    return wrapper;
}


function createActionButton(text, className, callback) {
    const button = createElement("button", className, text);

    button.type = "button";
    button.addEventListener("click", callback);

    return button;
}


function createListItem(title, description, actions = []) {
    const item = createElement("div", "list-item");
    const main = createElement("div", "item-main");

    main.append(
        createElement("strong", "", title),
        createElement("small", "", description)
    );

    const actionContainer = createElement("div", "item-actions");

    actions.forEach(action => {
        actionContainer.append(action);
    });

    item.append(main, actionContainer);

    return item;
}


function formatDate(date) {
    if (!date) return "Date unavailable";

    return new Date(date + "T00:00:00").toLocaleDateString(
        "en-IN",
        {
            day: "numeric",
            month: "short",
            year: "numeric"
        }
    );
}


function workspaceUrl(path = "") {
    return "/api/partnerships/" +
        encodeURIComponent(selectedPartnershipId) +
        path;
}


function setFormsDisabled(disabled) {

    [
        "goalForm",
        "taskForm",
        "sessionForm",
        "resourceForm",
        "journalForm",
        "journalEditForm"
    ].forEach(id => {
        const form = getElement(id);
        if (!form) return;

        form.querySelectorAll("input, textarea, button").forEach(control => {
            control.disabled = disabled;
        });
    });

}


const browserTimezone = (() => {
    try {
        return Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata";
    } catch {
        return "Asia/Kolkata";
    }
})();


function getLocalToday(timeZone = browserTimezone) {
    try {
        const parts = new Intl.DateTimeFormat("en-US", {
            timeZone,
            year: "numeric",
            month: "2-digit",
            day: "2-digit"
        }).formatToParts(new Date());

        const value = type => parts.find(part => part.type === type)?.value;

        return value("year") + "-" + value("month") + "-" + value("day");
    } catch {
        const today = new Date();
        return today.getFullYear() + "-" +
            String(today.getMonth() + 1).padStart(2, "0") + "-" +
            String(today.getDate()).padStart(2, "0");
    }
}

const localToday = getLocalToday();
getElement("sessionDate").min = localToday;


/* -------------------------
   02. LIVE DATA LOADING
-------------------------- */

async function loadPartnerships() {

    const data = await LumoraAPI.get("/api/partnerships");

    partnerships = (data.partnerships || []).filter(partnership =>
        (partnership.students || []).includes(currentUser?.id)
    );

    const select = getElement("partnershipSelect");

    select.innerHTML = "";

    if (partnerships.length === 0) {
        const option = document.createElement("option");
        option.value = "";
        option.textContent = "No accepted partnerships";
        select.append(option);

        selectedPartnershipId = "";
        select.disabled = true;
        setFormsDisabled(true);

        getElement("partnerName").textContent = "No partnership yet";
        getElement("activeAccount").textContent =
            "Signed in as " + (currentUser?.name || "Student");
        getElement("partnerInitial").textContent = "L";
        getElement("partnerSummary").textContent =
            "Accept a reciprocal exchange request on Find Matches to unlock this workspace.";

        workspace = { goals: [], tasks: [], sessions: [], resources: [], journal: [] };
        renderAll();

        return;
    }

    select.disabled = false;
    setFormsDisabled(false);

    partnerships.forEach(partnership => {
        const option = document.createElement("option");
        option.value = partnership.id;
        option.textContent = (partnership.partner?.name || "Learning Partner") +
            " — " + (partnership.teachSkill || "Skill exchange");
        select.append(option);
    });

    const wanted = new URLSearchParams(window.location.search).get("partnershipId");

    selectedPartnershipId = partnerships.some(p => p.id === wanted)
        ? wanted
        : (partnerships.some(p => p.id === selectedPartnershipId)
            ? selectedPartnershipId
            : partnerships[0].id);

    select.value = selectedPartnershipId;

    await loadWorkspace();

}


async function loadWorkspace() {

    if (!selectedPartnershipId) return;

    try {
        const data = await LumoraAPI.get(workspaceUrl("/workspace"));

        const partnership = data.partnership || {};
        const partner = partnership.partner || {};

        getElement("partnerName").textContent = partner.name || "Learning Partner";
        getElement("partnerInitial").textContent =
            (partner.name || "L").charAt(0).toUpperCase();

        getElement("partnerSummary").textContent =
            "Teaching: " + (partnership.teachSkill || "Not specified") +
            " • Learning: " + (partnership.learnSkill || "Not specified");

        getElement("activeAccount").textContent =
            "Signed in as " + currentUser.name;

        workspace = {
            goals: data.goals || [],
            tasks: data.tasks || [],
            sessions: data.sessions || [],
            resources: data.resources || [],
            journal: data.journal || []
        };

        renderAll();

    } catch (error) {
        handleApiError(error);
    }

}


function renderAll() {
    renderGoals();
    renderTasks();
    renderSessions();
    renderResources();
    renderJournal();
    updateDashboard();
}


/* -------------------------
   03. LEARNING GOALS
-------------------------- */

getElement("goalForm").addEventListener("submit", async event => {

    event.preventDefault();

    const input = getElement("goalInput");
    const title = input.value.trim();

    if (!title) return;

    try {
        await LumoraAPI.post(workspaceUrl("/goals"), { title });
        input.value = "";
        await loadWorkspace();
        showToast("Learning goal added.");
    } catch (error) {
        handleApiError(error);
    }

});


function renderGoals() {

    const list = getElement("goalList");

    list.replaceChildren();

    if (workspace.goals.length === 0) {
        list.append(
            createEmptyState("🎯", "Your learning goals will appear here.")
        );
        return;
    }

    workspace.goals.forEach(goal => {

        const deleteButton = createActionButton(
            "Delete",
            "delete-button",
            async () => {
                try {
                    await LumoraAPI.delete(
                        workspaceUrl("/goals/" + encodeURIComponent(goal.id))
                    );
                    await loadWorkspace();
                    showToast("Goal deleted.");
                } catch (error) {
                    handleApiError(error);
                }
            }
        );

        list.append(
            createListItem(
                goal.title,
                "Learning goal",
                [deleteButton]
            )
        );
    });
}


/* -------------------------
   04. TASK MANAGEMENT
-------------------------- */

getElement("taskForm").addEventListener("submit", async event => {

    event.preventDefault();

    const title = getElement("taskInput").value.trim();
    const assignee = getElement("taskAssignee").value.trim() || "You";

    if (!title) return;

    try {
        await LumoraAPI.post(workspaceUrl("/tasks"), { title, assignee });
        getElement("taskForm").reset();
        await loadWorkspace();
        showToast("Task added.");
    } catch (error) {
        handleApiError(error);
    }

});


function renderTasks() {

    const list = getElement("taskList");

    list.replaceChildren();

    if (workspace.tasks.length === 0) {
        list.append(
            createEmptyState("🧱", "No tasks yet. Add your first task!")
        );
        updateProgress();
        return;
    }

    workspace.tasks.forEach(task => {

        const toggleButton = createActionButton(
            task.completed ? "Undo" : "Complete",
            "complete-button",
            async () => {
                try {
                    await LumoraAPI.patch(
                        workspaceUrl("/tasks/" + encodeURIComponent(task.id)),
                        { completed: !task.completed }
                    );
                    await loadWorkspace();
                } catch (error) {
                    handleApiError(error);
                }
            }
        );

        const deleteButton = createActionButton(
            "Delete",
            "delete-button",
            async () => {
                try {
                    await LumoraAPI.delete(
                        workspaceUrl("/tasks/" + encodeURIComponent(task.id))
                    );
                    await loadWorkspace();
                    showToast("Task deleted.");
                } catch (error) {
                    handleApiError(error);
                }
            }
        );

        const item = createListItem(
            task.title,
            "Assigned to: " + (task.assignee || "You"),
            [toggleButton, deleteButton]
        );

        if (task.completed) {
            item.classList.add("completed");
        }

        list.append(item);
    });

    updateProgress();
}


function updateProgress() {

    const total = workspace.tasks.length;
    const completed = workspace.tasks.filter(task => task.completed).length;
    const percentage = total === 0 ? 0 : Math.round((completed / total) * 100);

    getElement("progressText").textContent = percentage + "%";
    getElement("progressFill").style.width = percentage + "%";
}


/* -------------------------
   05. SESSION SCHEDULING (Google Meet only)
-------------------------- */

getElement("sessionForm").addEventListener("submit", async event => {

    event.preventDefault();

    const topic = getElement("sessionTopic").value.trim();
    const date = getElement("sessionDate").value;
    const time = getElement("sessionTime").value;
    const meetLink = getElement("meetLink").value.trim();
    const durationMinutes = Number(getElement("sessionDuration")?.value || 60);

    if (!topic || !date || !time) return;

    if (date < localToday) {
        showToast("Please select today or a future date.");
        return;
    }

    try {
        await LumoraAPI.post(workspaceUrl("/sessions"), {
            topic,
            date,
            time,
            timezone: browserTimezone,
            meetLink,
            durationMinutes
        });

        getElement("sessionForm").reset();
        getElement("sessionDate").min = localToday;
        await loadWorkspace();
        showToast("Learning session scheduled.");
    } catch (error) {
        handleApiError(error);
    }

});


function renderSessions() {

    const list = getElement("sessionList");

    list.replaceChildren();

    if (workspace.sessions.length === 0) {
        list.append(
            createEmptyState("📅", "Your scheduled sessions will appear here.")
        );
        return;
    }

    const sortedSessions = [...workspace.sessions].sort(
        (a, b) => String(a.scheduledAt || "").localeCompare(String(b.scheduledAt || ""))
    );

    sortedSessions.forEach(session => {

        const actions = [];

        if (session.meetLink) {
            const joinButton = createActionButton(
                "Join Meeting ↗",
                "complete-button",
                () => window.open(session.meetLink, "_blank", "noopener,noreferrer")
            );
            actions.push(joinButton);
        }

        if (session.status === "upcoming") {
            ["completed", "cancelled"].forEach(status => {
                actions.push(
                    createActionButton(
                        status === "completed" ? "Complete" : "Cancel",
                        status === "completed" ? "complete-button" : "delete-button",
                        async () => {
                            try {
                                await LumoraAPI.patch(
                                    workspaceUrl("/sessions/" + encodeURIComponent(session.id)),
                                    { status }
                                );
                                await loadWorkspace();
                                showToast(
                                    status === "completed"
                                        ? "Session marked as completed."
                                        : "Session cancelled."
                                );
                            } catch (error) {
                                handleApiError(error);
                            }
                        }
                    )
                );
            });
        }

        actions.push(
            createActionButton(
                "Delete",
                "delete-button",
                async () => {
                    try {
                        await LumoraAPI.delete(
                            workspaceUrl("/sessions/" + encodeURIComponent(session.id))
                        );
                        await loadWorkspace();
                        showToast("Session deleted.");
                    } catch (error) {
                        handleApiError(error);
                    }
                }
            )
        );

        const details = formatDate(session.date) + " • " + (session.time || "") +
            " (" + (session.timezone || browserTimezone) + ")" +
            (session.status && session.status !== "upcoming"
                ? " • " + session.status.toUpperCase()
                : "");

        list.append(
            createListItem(
                session.topic,
                details,
                actions
            )
        );
    });
}


/* -------------------------
   06. SHARED RESOURCES
-------------------------- */

getElement("resourceForm").addEventListener("submit", async event => {

    event.preventDefault();

    const title = getElement("resourceTitle").value.trim();
    const link = getElement("resourceLink").value.trim();

    if (!title || !link) return;

    try {
        await LumoraAPI.post(workspaceUrl("/resources"), { title, link });
        getElement("resourceForm").reset();
        await loadWorkspace();
        showToast("Resource shared.");
    } catch (error) {
        handleApiError(error);
    }

});


function renderResources() {

    const list = getElement("resourceList");

    list.replaceChildren();

    if (workspace.resources.length === 0) {
        list.append(
            createEmptyState("📚", "Shared resources will appear here.")
        );
        return;
    }

    workspace.resources.forEach(resource => {

        const openButton = createActionButton(
            "Open ↗",
            "complete-button",
            () => window.open(resource.link, "_blank", "noopener,noreferrer")
        );

        const deleteButton = createActionButton(
            "Delete",
            "delete-button",
            async () => {
                try {
                    await LumoraAPI.delete(
                        workspaceUrl("/resources/" + encodeURIComponent(resource.id))
                    );
                    await loadWorkspace();
                    showToast("Resource deleted.");
                } catch (error) {
                    handleApiError(error);
                }
            }
        );

        list.append(
            createListItem(
                resource.title,
                resource.link,
                [openButton, deleteButton]
            )
        );
    });
}


/* -------------------------
   07. LEARNING JOURNAL
-------------------------- */

getElement("journalForm").addEventListener("submit", async event => {

    event.preventDefault();

    const title = getElement("journalTitle").value.trim();
    const content = getElement("journalContent").value.trim();

    if (!title || !content) return;

    try {
        await LumoraAPI.post(workspaceUrl("/journal"), { title, content });
        getElement("journalForm").reset();
        await loadWorkspace();
        showToast("Journal entry saved.");
    } catch (error) {
        handleApiError(error);
    }

});


function renderJournal() {

    const list = getElement("journalList");

    list.replaceChildren();

    if (workspace.journal.length === 0) {
        list.append(
            createEmptyState("✍️", "Your learning reflections will appear here.")
        );
        return;
    }

    workspace.journal.forEach(entry => {

        const card = createElement("article", "journal-card");
        const main = createElement("div", "item-main");

        main.append(
            createElement("strong", "", entry.title),
            createElement(
                "small",
                "",
                (entry.authorName ? entry.authorName + " • " : "") +
                    (entry.createdAt
                        ? new Date(entry.createdAt).toLocaleDateString("en-IN")
                        : "")
            ),
            createElement("p", "", entry.content)
        );

        const actions = createElement("div", "item-actions");

        if (entry.authorId === currentUser?.id) {
            actions.append(
                createActionButton(
                    "Edit",
                    "complete-button",
                    () => {
                        editingJournalId = entry.id;
                        getElement("journalEditTitle").value = entry.title || "";
                        getElement("journalEditContent").value = entry.content || "";
                        const form = getElement("journalEditForm");
                        form.hidden = false;
                        form.scrollIntoView({ behavior: "smooth", block: "nearest" });
                    }
                ),
                createActionButton(
                    "Delete",
                    "delete-button",
                    async () => {
                        try {
                            await LumoraAPI.delete(
                                workspaceUrl("/journal/" + encodeURIComponent(entry.id))
                            );
                            await loadWorkspace();
                            showToast("Journal entry deleted.");
                        } catch (error) {
                            handleApiError(error);
                        }
                    }
                )
            );
        }

        card.append(main, actions);
        list.append(card);
    });
}


function cancelJournalEdit() {
    editingJournalId = null;
    const form = getElement("journalEditForm");
    if (!form) return;
    form.hidden = true;
    form.reset();
}

getElement("journalEditCancel").addEventListener("click", cancelJournalEdit);

getElement("journalEditForm").addEventListener("submit", async event => {

    event.preventDefault();

    if (!editingJournalId) return;

    try {
        await LumoraAPI.patch(
            workspaceUrl("/journal/" + encodeURIComponent(editingJournalId)),
            {
                title: getElement("journalEditTitle").value.trim(),
                content: getElement("journalEditContent").value.trim()
            }
        );
        cancelJournalEdit();
        await loadWorkspace();
        showToast("Journal entry updated.");
    } catch (error) {
        handleApiError(error);
    }

});


/* -------------------------
   08. DASHBOARD STATISTICS
-------------------------- */

function updateDashboard() {

    getElement("goalCount").textContent = workspace.goals.length;
    getElement("taskCount").textContent = workspace.tasks.length;
    getElement("completedCount").textContent =
        workspace.tasks.filter(task => task.completed).length;
    getElement("journalCount").textContent = workspace.journal.length;

    updateProgress();
}


/* -------------------------
   09. INITIALIZE WORKSPACE
-------------------------- */

getElement("partnershipSelect").addEventListener("change", async event => {
    cancelJournalEdit();
    selectedPartnershipId = event.target.value;
    await loadWorkspace();
});


async function initializeWorkspace() {

    try {
        currentUser = await LumoraAPI.requireAuth();

        if (!currentUser) return;

        if (getElement("logoutBtn")) {
            getElement("logoutBtn").addEventListener(
                "click",
                () => LumoraAPI.logout("index.html")
            );
        }

        await loadPartnerships();

        console.log("Lumora Exchange workspace initialized successfully.");
    } catch (error) {
        handleApiError(error);
    }

}

initializeWorkspace();
