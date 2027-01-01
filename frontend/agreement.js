/* =====================================================
   LUMORA EXCHANGE
   EXCHANGE AGREEMENT MODULE
   Backend-integrated (mutual confirmation + versioning)
===================================================== */

let currentUser = null;
let partnerships = [];
let agreements = [];
let selectedPartnershipId = "";

const $ = id => document.getElementById(id);


/* =========================================
   01. HELPERS
========================================= */

function showToast(message) {

    const toast = $("toast");

    if (!toast) return;

    toast.textContent = message;
    toast.classList.add("show");

    clearTimeout(showToast.timer);

    showToast.timer = setTimeout(() => {
        toast.classList.remove("show");
    }, 3000);

}


function handleApiError(error) {

    console.error("Lumora agreement API error:", error);

    showToast(
        error && error.message
            ? error.message
            : "Unable to reach the server."
    );

}


function getMyPartnerships() {

    return partnerships.filter(partnership =>
        (partnership.students || []).includes(currentUser?.id)
    );

}


function getSelectedPartnership() {

    return getMyPartnerships().find(partnership =>
        partnership.id === selectedPartnershipId
    ) || null;

}


function getAgreement() {

    return agreements.find(agreement =>
        agreement.partnershipId === selectedPartnershipId
    ) || null;

}


function getFormData() {

    return {
        learningGoals: $("learningGoals").value.trim(),
        duration: $("duration").value,
        sessionsPerWeek: Number($("sessionsPerWeek").value),
        sessionLength: $("sessionLength").value,
        rules: [
            ...document.querySelectorAll(".agreement-rule:checked")
        ].map(input => input.value),
        additionalNotes: $("additionalNotes").value.trim()
    };

}


/* =========================================
   02. LIVE DATA LOADING
========================================= */

async function loadAgreementData() {

    try {

        const [partnershipData, agreementData] = await Promise.all([
            LumoraAPI.get("/api/partnerships"),
            LumoraAPI.get("/api/agreements")
        ]);

        partnerships = partnershipData.partnerships || [];
        agreements = agreementData.agreements || [];

    } catch (error) {

        handleApiError(error);

    }

}


/* =========================================
   03. PARTNERSHIP SELECTOR
========================================= */

function renderPartnershipSelector() {

    const select = $("partnershipSelect");
    const list = getMyPartnerships();

    select.innerHTML = "";

    if (list.length === 0) {

        const option = document.createElement("option");
        option.value = "";
        option.textContent = "No accepted partnerships available";
        select.append(option);

        selectedPartnershipId = "";
        $("agreementArea").hidden = true;
        $("emptyPartnership").hidden = false;
        $("partnershipMessage").textContent =
            "Accept an exchange request before creating an agreement.";

        return;

    }

    $("emptyPartnership").hidden = true;
    $("agreementArea").hidden = false;

    list.forEach(partnership => {

        const partner = partnership.partner || {};

        const option = document.createElement("option");
        option.value = partnership.id;
        option.textContent =
            (partner.name || "Learning Partner") +
            " — " +
            (partnership.teachSkill || "Skill exchange") +
            " / " +
            (partnership.learnSkill || "Learning");

        select.append(option);

    });

    if (!list.some(p => p.id === selectedPartnershipId)) {
        selectedPartnershipId = list[0].id;
    }

    select.value = selectedPartnershipId;

    $("partnershipMessage").textContent =
        list.length + " accepted partnership(s) available.";

    renderSelectedPartnership();

}


/* =========================================
   04. DISPLAY SELECTED PARTNERSHIP
========================================= */

function renderSelectedPartnership() {

    const partnership = getSelectedPartnership();

    if (!partnership) return;

    const current = {
        name: currentUser.name,
        initials: (currentUser.name || "L").charAt(0).toUpperCase(),
        color: "blue"
    };

    const partner = partnership.partner || {
        name: "Learning Partner",
        initials: "L",
        color: "red"
    };

    $("currentName").textContent = current.name;
    $("partnerName").textContent = partner.name;
    $("currentAvatar").textContent = current.initials;
    $("partnerAvatar").textContent = (partner.initials || "L").toUpperCase();

    $("currentAvatar").className = "avatar avatar-blue";
    $("partnerAvatar").className = "avatar avatar-red";

    $("teachSkill").value = partnership.teachSkill || "Not specified";
    $("learnSkill").value = partnership.learnSkill || "Not specified";

    $("confirmNameA").textContent =
        partnership.studentA?.name || current.name;

    $("confirmNameB").textContent =
        partnership.studentB?.name || partner.name;

    renderAgreement();

}


/* =========================================
   05. FILL AND RESET FORM
========================================= */

function fillForm(agreement) {

    $("agreementForm").reset();
    $("meetingPlatform").value = "Google Meet";

    if (!agreement) return;

    $("learningGoals").value = agreement.learningGoals || "";
    $("duration").value = agreement.duration || "";
    $("sessionsPerWeek").value =
        agreement.sessionsPerWeek ? String(agreement.sessionsPerWeek) : "";
    $("sessionLength").value = agreement.sessionLength || "";
    $("additionalNotes").value = agreement.additionalNotes || "";

    document.querySelectorAll(".agreement-rule").forEach(input => {
        input.checked = (agreement.rules || []).includes(input.value);
    });

}


function resetForm() {

    const agreement = getAgreement();

    if (agreement && agreement.status !== "cancelled") {
        fillForm(agreement);
    } else {
        $("agreementForm").reset();
        $("meetingPlatform").value = "Google Meet";
    }

}


function setFormLocked(locked) {

    const controls = $("agreementForm").querySelectorAll(
        "input:not([readonly]), select, textarea, button"
    );

    controls.forEach(control => {
        control.disabled = locked;
    });

    $("saveAgreement").textContent = locked
        ? "Agreement Locked"
        : getAgreement()
            ? "Update Agreement →"
            : "Create Agreement →";

    $("resetAgreement").disabled = locked;

}


/* =========================================
   06. DISPLAY AGREEMENT STATUS
========================================= */

function renderAgreement() {

    const agreement = getAgreement();

    const badge = $("statusBadge");
    const confirmButton = $("confirmAgreement");
    const cancelButton = $("cancelAgreement");

    if (!agreement) {

        $("agreementStatus").textContent = "Not created yet";
        $("agreementStatusText").textContent =
            "Complete the form and create your agreement.";

        badge.textContent = "NOT STARTED";
        badge.className = "status-badge";

        $("confirmationNote").textContent =
            "Create an agreement before confirming.";

        $("confirmStatusA").textContent = "Waiting";
        $("confirmStatusB").textContent = "Waiting";
        $("confirmStatusA").className = "confirmation-status";
        $("confirmStatusB").className = "confirmation-status";

        confirmButton.disabled = true;
        confirmButton.textContent = "I Agree to These Terms";
        cancelButton.hidden = true;

        fillForm(null);
        setFormLocked(false);

        return;

    }

    fillForm(agreement);

    const students = agreement.students || [];
    const confirmations = agreement.confirmations || {};

    const firstConfirmed = Boolean(confirmations[students[0]]);
    const secondConfirmed = Boolean(confirmations[students[1]]);

    $("confirmStatusA").textContent =
        firstConfirmed ? "Confirmed ✓" : "Waiting";
    $("confirmStatusB").textContent =
        secondConfirmed ? "Confirmed ✓" : "Waiting";
    $("confirmStatusA").className =
        "confirmation-status" + (firstConfirmed ? " confirmed" : "");
    $("confirmStatusB").className =
        "confirmation-status" + (secondConfirmed ? " confirmed" : "");

    const status = agreement.status || "pending";

    if (status === "cancelled") {

        $("agreementStatus").textContent = "Agreement Cancelled";
        $("agreementStatusText").textContent =
            "This agreement is no longer active.";
        badge.textContent = "CANCELLED";
        badge.className = "status-badge cancelled";
        $("confirmationNote").textContent =
            "This agreement has been cancelled. You can create a new agreement.";
        confirmButton.disabled = true;
        confirmButton.textContent = "Agreement Cancelled";
        cancelButton.hidden = true;
        setFormLocked(true);

        return;

    }

    if (status === "active" || status === "completed") {

        $("agreementStatus").textContent = status === "active"
            ? "Agreement Active!"
            : "Agreement Completed";
        $("agreementStatusText").textContent =
            "Both students have confirmed the learning agreement.";
        badge.textContent = status.toUpperCase();
        badge.className = "status-badge active";
        $("confirmationNote").textContent =
            "Excellent! Both students have accepted the same agreement.";
        confirmButton.disabled = true;
        confirmButton.textContent = "Both Students Confirmed ✓";
        setFormLocked(true);

    } else {

        $("agreementStatus").textContent = "Awaiting Confirmation";
        $("agreementStatusText").textContent =
            "The agreement becomes active after both students confirm.";
        badge.textContent = "PENDING";
        badge.className = "status-badge pending";

        $("confirmationNote").textContent =
            (firstConfirmed || secondConfirmed)
                ? "One student has confirmed. The other student must review and agree."
                : "Neither student has confirmed yet.";

        const iConfirmed = Boolean(confirmations[currentUser.id]);

        // isLocked freezes the agreement terms once either student confirms,
        // but the other student must still be able to confirm the same terms.
        confirmButton.disabled = iConfirmed;
        confirmButton.textContent = iConfirmed
            ? "You Have Confirmed ✓"
            : "I Agree to These Terms";

        setFormLocked(Boolean(agreement.isLocked));

    }

    cancelButton.hidden = status === "completed";

}


/* =========================================
   07. CREATE OR UPDATE AGREEMENT
========================================= */

$("agreementForm").addEventListener("submit", async event => {

    event.preventDefault();

    const partnership = getSelectedPartnership();

    if (!partnership) {
        showToast("Please select an accepted partnership.");
        return;
    }

    const formData = getFormData();

    if (!formData.learningGoals) {
        showToast("Please enter your shared learning goals.");
        $("learningGoals").focus();
        return;
    }

    if (
        !formData.duration ||
        !formData.sessionsPerWeek ||
        !formData.sessionLength
    ) {
        showToast("Please complete all commitment fields.");
        return;
    }

    if (formData.rules.length !== 5) {
        showToast("Please accept all five partnership expectations.");
        return;
    }

    let agreement = getAgreement();

    try {

        if (!agreement || agreement.status === "cancelled") {

            await LumoraAPI.post(
                "/api/partnerships/" +
                encodeURIComponent(partnership.id) +
                "/agreements",
                formData
            );

        } else {

            if (agreement.isLocked) {
                showToast("This agreement is locked after confirmation.");
                return;
            }

            await LumoraAPI.put(
                "/api/agreements/" + encodeURIComponent(agreement.id),
                formData
            );

        }

        await loadAgreementData();
        renderSelectedPartnership();

        showToast("Agreement saved! Both students can now review it.");

    } catch (error) {

        handleApiError(error);

    }

});


/* =========================================
   08. MUTUAL CONFIRMATION
========================================= */

$("confirmAgreement").addEventListener("click", async () => {

    const agreement = getAgreement();

    if (!agreement) {
        showToast("Create an agreement before confirming.");
        return;
    }

    try {

        const data = await LumoraAPI.post(
            "/api/agreements/" +
            encodeURIComponent(agreement.id) +
            "/confirm",
            {}
        );

        await loadAgreementData();
        renderSelectedPartnership();

        showToast(
            data.agreement?.status === "active"
                ? "Success! Your partnership agreement is now active."
                : "Your confirmation has been recorded successfully."
        );

    } catch (error) {

        handleApiError(error);

    }

});


/* =========================================
   09. CANCEL AGREEMENT
========================================= */

$("cancelAgreement").addEventListener("click", async () => {

    const agreement = getAgreement();

    if (!agreement || agreement.status === "cancelled") return;

    if (!window.confirm(
        "Are you sure you want to cancel this agreement? Both students will see the cancelled status."
    )) return;

    try {

        await LumoraAPI.post(
            "/api/agreements/" +
            encodeURIComponent(agreement.id) +
            "/cancel",
            { reason: "" }
        );

        await loadAgreementData();
        renderSelectedPartnership();

        showToast("Agreement cancelled successfully.");

    } catch (error) {

        handleApiError(error);

    }

});


/* =========================================
   10. EVENTS AND INITIALIZATION
========================================= */

$("partnershipSelect").addEventListener("change", event => {
    selectedPartnershipId = event.target.value;
    renderSelectedPartnership();
});


$("resetAgreement").addEventListener("click", () => {
    resetForm();
    showToast("Form restored to its saved values.");
});


async function initializeAgreementModule() {

    currentUser = await LumoraAPI.requireAuth();

    if (!currentUser) return;

    if ($("activeAccount")) {
        $("activeAccount").textContent =
            "Signed in as " + currentUser.name;
    }

    if ($("logoutBtn")) {
        $("logoutBtn").addEventListener(
            "click",
            () => LumoraAPI.logout("index.html")
        );
    }

    selectedPartnershipId =
        new URLSearchParams(window.location.search).get("partnershipId") || "";

    await loadAgreementData();

    renderPartnershipSelector();

    console.log("Lumora Exchange Agreement module initialized successfully.");

}


initializeAgreementModule();
