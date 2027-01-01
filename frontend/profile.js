/* ========================================
   LUMORA EXCHANGE
   STUDENT PROFILE SYSTEM
======================================== */

const defaultProfile = {
    name: "",
    headline: "",
    education: "",
    location: "",
    bio: "",
    photo: "",
    github: "",
    portfolio: "",
    linkedin: "",
    teachSkills: [],
    learnSkills: [],
    projects: [],
    evidence: [],
    completionPercent: 0
};

let profile = structuredClone(defaultProfile);


/* ========================================
   DOM ELEMENTS
======================================== */

const $ = id => document.getElementById(id);

const fullName = $("fullName");
const headline = $("headline");
const education = $("education");
const locationInput = $("location");
const bio = $("bio");

const githubUrl = $("githubUrl");
const portfolioUrl = $("portfolioUrl");
const linkedinUrl = $("linkedinUrl");

const teachSkillInput = $("teachSkillInput");
const learnSkillInput = $("learnSkillInput");

const projectName = $("projectName");
const projectSkill = $("projectSkill");
const projectUrl = $("projectUrl");
const projectDescription = $("projectDescription");

const photoInput = $("photoInput");
const evidenceInput = $("evidenceInput");

const teachSkillList = $("teachSkillList");
const learnSkillList = $("learnSkillList");
const projectList = $("projectList");
const evidenceList = $("evidenceList");
const previewLinks = $("previewLinks");

const toast = $("toast");


/* ========================================
   TOAST NOTIFICATIONS
======================================== */

let toastTimer;

function showToast(message) {

    toast.textContent = message;

    toast.classList.add("show");

    clearTimeout(toastTimer);

    toastTimer = setTimeout(() => {
        toast.classList.remove("show");
    }, 2800);

}


/* ========================================
   BACKEND PROFILE SYNC
======================================== */

function showApiError(error) {

    console.error("Lumora profile API error:", error);

    showToast(
        error && error.message
            ? error.message
            : "Unable to reach the server."
    );

}


async function refreshProfileData(populate) {

    const user = await LumoraAPI.requireAuth();

    if (!user) return;

    try {

        const data = await LumoraAPI.get("/api/profile/me");

        const serverProfile = data.profile || {};

        profile = {
            ...structuredClone(defaultProfile),
            name: serverProfile.name || user.name || "",
            headline: serverProfile.headline || "",
            education: serverProfile.education || "",
            location: serverProfile.location || "",
            bio: serverProfile.bio || "",
            photo: serverProfile.photoUrl || "",
            github: serverProfile.github || "",
            portfolio: serverProfile.portfolio || "",
            linkedin: serverProfile.linkedin || "",
            teachSkills: serverProfile.teachSkills || [],
            learnSkills: serverProfile.learnSkills || [],
            projects: serverProfile.projects || [],
            evidence: serverProfile.evidence || [],
            completionPercent: serverProfile.completionPercent || 0
        };

        if (populate) populateForm();

        renderAll();

    } catch (error) {

        showApiError(error);

    }

}


async function loadProfile() {

    await refreshProfileData(true);

}


let isSavingProfile = false;

async function saveProfileToServer() {

    if (isSavingProfile) return false;
    isSavingProfile = true;
    collectFormData();

    try {

        const data = await LumoraAPI.put("/api/profile/me", {
            name: profile.name,
            headline: profile.headline,
            education: profile.education,
            location: profile.location,
            bio: profile.bio,
            github: profile.github,
            portfolio: profile.portfolio,
            linkedin: profile.linkedin
        });

        profile.completionPercent =
            data.profile?.completionPercent || 0;

        renderAll();

        showToast("Profile saved successfully! 🧱");

        return true;

    } catch (error) {

        showApiError(error);

        return false;

    } finally {

        isSavingProfile = false;

    }

}


/* ========================================
   FORM POPULATION
======================================== */

function populateForm() {

    fullName.value = profile.name;
    headline.value = profile.headline;
    education.value = profile.education;
    locationInput.value = profile.location;
    bio.value = profile.bio;

    githubUrl.value = profile.github;
    portfolioUrl.value = profile.portfolio;
    linkedinUrl.value = profile.linkedin;

    renderAll();

}


/* ========================================
   PROFILE DATA COLLECTION
======================================== */

function collectFormData() {

    profile.name = fullName.value.trim();
    profile.headline = headline.value.trim();
    profile.education = education.value.trim();
    profile.location = locationInput.value.trim();
    profile.bio = bio.value.trim();

    profile.github = githubUrl.value.trim();
    profile.portfolio = portfolioUrl.value.trim();
    profile.linkedin = linkedinUrl.value.trim();

}


/* ========================================
   SKILLS
======================================== */

function skillName(item) {

    return typeof item === "string" ? item : (item.name || "");

}


async function addSkill(type) {

    const input = type === "teach"
        ? teachSkillInput
        : learnSkillInput;

    const skill = input.value.trim();

    if (!skill) {

        showToast("Enter a skill first.");

        return;

    }

    const array = type === "teach"
        ? profile.teachSkills
        : profile.learnSkills;

    const exists = array.some(
        item => skillName(item).toLowerCase() === skill.toLowerCase()
    );

    if (exists) {

        showToast("This skill is already added.");

        return;

    }

    try {

        await LumoraAPI.post("/api/profile/skills", {
            name: skill,
            direction: type,
            proficiency: "Intermediate"
        });

        input.value = "";

        await refreshProfileData(false);

        showToast("Skill added successfully! 🧱");

    } catch (error) {

        showApiError(error);

    }

}


async function removeSkill(type, index) {

    const array = type === "teach"
        ? profile.teachSkills
        : profile.learnSkills;

    const item = array[index];

    if (!item) return;

    try {

        if (item.id) {

            await LumoraAPI.delete(
                "/api/profile/skills/" + encodeURIComponent(item.id)
            );

            await refreshProfileData(false);

        } else {

            array.splice(index, 1);

            renderAll();

        }

    } catch (error) {

        showApiError(error);

    }

}


function renderSkillArray(array, container, type) {

    container.innerHTML = "";

    array.forEach((skill, index) => {

        const chip = document.createElement("div");

        chip.className = `skill-chip ${type}`;

        const name = document.createElement("span");

        name.textContent = skillName(skill);

        const remove = document.createElement("button");

        remove.type = "button";

        remove.textContent = "×";

        remove.title = "Remove skill";

        remove.setAttribute("aria-label", `Remove ${skillName(skill)}`);

        remove.addEventListener("click", () => {

            removeSkill(type, index);

        });

        chip.append(name, remove);

        container.appendChild(chip);

    });

}


function renderSkills() {

    renderSkillArray(
        profile.teachSkills,
        teachSkillList,
        "teach"
    );

    renderSkillArray(
        profile.learnSkills,
        learnSkillList,
        "learn"
    );

}


/* ========================================
   PROJECTS
======================================== */

async function addProject() {

    const name = projectName.value.trim();
    const skill = projectSkill.value.trim();
    const url = projectUrl.value.trim();
    const description = projectDescription.value.trim();

    if (!name || !url) {

        showToast("Project name and link are required.");

        return;

    }

    if (!isValidHttpUrl(url)) {

        showToast("Enter a valid HTTP or HTTPS project link.");

        return;

    }

    try {

        await LumoraAPI.post("/api/profile/projects", {
            name,
            skill,
            url,
            description
        });

        projectName.value = "";
        projectSkill.value = "";
        projectUrl.value = "";
        projectDescription.value = "";

        await refreshProfileData(false);

        showToast("Project added to your profile! 🚀");

    } catch (error) {

        showApiError(error);

    }

}


async function removeProject(index) {

    const project = profile.projects[index];

    if (!project) return;

    try {

        if (project.id) {

            await LumoraAPI.delete(
                "/api/profile/projects/" + encodeURIComponent(project.id)
            );

            await refreshProfileData(false);

        } else {

            profile.projects.splice(index, 1);

            renderAll();

        }

    } catch (error) {

        showApiError(error);

    }

}


function renderProjects() {

    projectList.innerHTML = "";

    profile.projects.forEach((project, index) => {

        const card = document.createElement("article");

        card.className = "project-item";

        const top = document.createElement("div");

        top.className = "project-item-top";

        const content = document.createElement("div");

        const name = document.createElement("h3");

        name.textContent = project.name;

        content.appendChild(name);

        if (project.skill) {

            const skillTag = document.createElement("span");

            skillTag.className = "project-skill";

            skillTag.textContent = project.skill;

            content.appendChild(skillTag);

        }

        const link = document.createElement("a");

        link.href = project.url;

        link.target = "_blank";

        link.rel = "noopener noreferrer";

        link.textContent = "View Project ↗";

        content.appendChild(link);

        const description = document.createElement("p");

        description.textContent = project.description ||
            "Project evidence added by the student.";

        content.appendChild(description);

        const remove = document.createElement("button");

        remove.className = "delete-btn";

        remove.type = "button";

        remove.textContent = "Remove";

        remove.addEventListener("click", () => {

            removeProject(index);

        });

        top.append(content, remove);

        card.appendChild(top);

        projectList.appendChild(card);

    });

}


/* ========================================
   PROFILE PHOTO
======================================== */

photoInput.addEventListener("change", async () => {

    const file = photoInput.files[0];

    if (!file) return;

    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {

        showToast("Please select a PNG, JPG, or WEBP image.");

        photoInput.value = "";

        return;

    }

    if (file.size > 2 * 1024 * 1024) {

        showToast("Photo must be under 2 MB.");

        photoInput.value = "";

        return;

    }

    try {

        const formData = new FormData();

        formData.append("photo", file);

        const data = await LumoraAPI.upload(
            "/api/profile/photo",
            formData
        );

        profile.photo = data.photoUrl || "";

        renderPhoto();

        updateCompletion();

        showToast("Profile photo updated! 📸");

    } catch (error) {

        showApiError(error);

    }

});


function renderPhoto() {

    const avatar = $("avatar");

    avatar.innerHTML = "";

    if (profile.photo) {

        const image = document.createElement("img");

        image.src = profile.photo;

        image.alt = "Student profile photo";

        avatar.appendChild(image);

    } else {

        const initial = document.createElement("span");

        initial.id = "avatarInitial";

        initial.textContent =
            profile.name.charAt(0).toUpperCase() || "U";

        avatar.appendChild(initial);

    }

}


/* ========================================
   EVIDENCE UPLOAD
======================================== */

evidenceInput.addEventListener("change", async () => {

    const files = Array.from(evidenceInput.files);

    if (!files.length) return;

    const maxSize = 1024 * 1024;

    const accepted = [];

    for (const file of files) {

        const allowed = [
            "application/pdf",
            "image/png",
            "image/jpeg",
            "image/webp"
        ];

        if (!allowed.includes(file.type)) {

            showToast(`${file.name}: Unsupported file type.`);

            continue;

        }

        if (file.size > maxSize) {

            showToast(`${file.name}: File must be under 1 MB.`);

            continue;

        }

        accepted.push(file);

    }

    try {

        for (const file of accepted) {

            const formData = new FormData();

            formData.append("file", file);

            await LumoraAPI.upload(
                "/api/profile/evidence",
                formData
            );

        }

        if (accepted.length) {

            await refreshProfileData(false);

            showToast("Evidence added successfully! 🏆");

        }

    } catch (error) {

        showApiError(error);

    }

    evidenceInput.value = "";

});


function renderEvidence() {

    evidenceList.innerHTML = "";

    profile.evidence.forEach((item, index) => {

        const row = document.createElement("div");

        row.className = "evidence-item";

        const info = document.createElement("div");

        info.className = "evidence-name";

        const icon = document.createElement("span");

        icon.textContent = item.type === "application/pdf"
            ? "📄"
            : "🖼️";

        const name = document.createElement("span");

        name.textContent = item.name;

        info.append(icon, name);

        const remove = document.createElement("button");

        remove.className = "delete-btn";

        remove.type = "button";

        remove.textContent = "Remove";

        remove.addEventListener("click", async () => {

            const target = profile.evidence[index];

            if (!target) return;

            try {

                if (target.id) {

                    await LumoraAPI.delete(
                        "/api/profile/evidence/" +
                        encodeURIComponent(target.id)
                    );

                    await refreshProfileData(false);

                } else {

                    profile.evidence.splice(index, 1);

                    renderAll();

                }

            } catch (error) {

                showApiError(error);

            }

        });

        row.append(info, remove);

        evidenceList.appendChild(row);

    });

}


/* ========================================
   PUBLIC LINK PREVIEW
======================================== */

function isValidHttpUrl(value) {

    try {

        const url = new URL(value);

        return url.protocol === "https:" ||
            url.protocol === "http:";

    } catch {

        return false;

    }

}


function createPreviewLink(label, url, emoji) {

    if (!url || !isValidHttpUrl(url)) return null;

    const link = document.createElement("a");

    link.className = "preview-link";

    link.href = url;

    link.target = "_blank";

    link.rel = "noopener noreferrer";

    link.textContent = `${emoji} ${label} ↗`;

    return link;

}


function renderPreviewLinks() {

    previewLinks.innerHTML = "";

    const links = [
        createPreviewLink("GitHub", profile.github, "💻"),
        createPreviewLink("Portfolio", profile.portfolio, "🌐"),
        createPreviewLink("LinkedIn", profile.linkedin, "🔗")
    ].filter(Boolean);

    profile.projects.forEach(project => {

        const link = createPreviewLink(
            project.name,
            project.url,
            "🚀"
        );

        if (link) links.push(link);

    });

    if (!links.length) {

        const empty = document.createElement("p");

        empty.className = "helper-text";

        empty.textContent =
            "Add GitHub, portfolio or project links to display them here.";

        previewLinks.appendChild(empty);

        return;

    }

    links.forEach(link => {

        previewLinks.appendChild(link);

    });

}


/* ========================================
   PROFILE CARD PREVIEW
======================================== */

function updateProfileCard() {

    $("displayName").textContent =
        profile.name || "Your Name";

    $("displayHeadline").textContent =
        profile.headline || "Add your professional headline";

    $("displayEducation").textContent =
        "🎓 " + (profile.education || "Add education");

    $("displayLocation").textContent =
        "📍 " + (profile.location || "Add location");

    renderPhoto();

}


/* ========================================
   PROFILE COMPLETION
======================================== */

function updateCompletion() {

    const checks = [
        Boolean(profile.name),
        Boolean(profile.headline),
        Boolean(profile.education),
        Boolean(profile.location),
        Boolean(profile.bio),
        Boolean(profile.photo),
        profile.teachSkills.length > 0,
        profile.learnSkills.length > 0,
        Boolean(profile.github || profile.portfolio || profile.linkedin),
        profile.projects.length > 0,
        profile.evidence.length > 0
    ];

    const percentage = Math.round(
        checks.filter(Boolean).length / checks.length * 100
    );

    $("completionPercent").textContent =
        percentage + "%";

    document.querySelector(".completion-circle")
        .style.setProperty("--completion", percentage + "%");

}


/* ========================================
   RENDER ALL
======================================== */

function renderAll() {

    renderSkills();

    renderProjects();

    renderEvidence();

    renderPreviewLinks();

    updateProfileCard();

    updateCompletion();

}


/* ========================================
   SAVE BUTTON
======================================== */

$("saveProfile").addEventListener("click", async () => {

    await saveProfileToServer();

});

$("profileForm").addEventListener("submit", async event => {

    event.preventDefault();

    await saveProfileToServer();

});


/* ========================================
   SKILL BUTTONS
======================================== */

$("addTeachSkill").addEventListener("click", () => {

    addSkill("teach");

});


$("addLearnSkill").addEventListener("click", () => {

    addSkill("learn");

});


teachSkillInput.addEventListener("keydown", event => {

    if (event.key === "Enter") {

        event.preventDefault();

        addSkill("teach");

    }

});


learnSkillInput.addEventListener("keydown", event => {

    if (event.key === "Enter") {

        event.preventDefault();

        addSkill("learn");

    }

});


/* ========================================
   PROJECT BUTTON
======================================== */

$("addProject").addEventListener("click", addProject);


/* ========================================
   LIVE PROFILE PREVIEW
======================================== */

[
    fullName,
    headline,
    education,
    locationInput,
    bio,
    githubUrl,
    portfolioUrl,
    linkedinUrl
].forEach(element => {

    element.addEventListener("input", () => {

        collectFormData();

        updateProfileCard();

        renderPreviewLinks();

        updateCompletion();

    });

});


/* ========================================
   ACCOUNT SECURITY — CHANGE PASSWORD
======================================== */

$("changePasswordForm").addEventListener("submit", async event => {

    event.preventDefault();

    const currentPassword = $("currentPassword").value;
    const newPassword = $("newPassword").value;
    const confirmPassword = $("confirmNewPassword").value;
    const button = $("changePasswordButton");

    if (newPassword !== confirmPassword) {

        showToast("New passwords do not match.");
        return;

    }

    const strong = newPassword.length >= 8 &&
        /[A-Z]/.test(newPassword) &&
        /[a-z]/.test(newPassword) &&
        /[0-9]/.test(newPassword) &&
        /[^A-Za-z0-9]/.test(newPassword);

    if (!strong) {

        showToast("Password must be 8+ characters with upper, lower, number and symbol.");
        return;

    }

    button.disabled = true;

    try {

        await LumoraAPI.post("/api/auth/change-password", {
            currentPassword,
            newPassword
        });

        event.currentTarget.reset();
        showToast("Password changed successfully. 🔒");

    } catch (error) {

        showApiError(error);

    } finally {

        button.disabled = false;

    }

});


/* ========================================
   STUDENT FEEDBACK
======================================== */

$("feedbackForm").addEventListener("submit", async event => {

    event.preventDefault();

    const button = $("feedbackSubmitButton");

    button.disabled = true;

    try {

        await LumoraAPI.post("/api/feedback", {
            category: $("feedbackCategory").value,
            rating: Number($("feedbackRating").value),
            message: $("feedbackMessage").value.trim()
        });

        $("feedbackMessage").value = "";
        showToast("Thank you for your feedback! ✉");

    } catch (error) {

        showApiError(error);

    } finally {

        button.disabled = false;

    }

});


/* ========================================
   INITIALIZATION
======================================== */

const logoutButton = document.getElementById("logoutBtn");
if (logoutButton) {
    logoutButton.addEventListener("click", () => LumoraAPI.logout("index.html"));
}

loadProfile();