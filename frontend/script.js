/* =====================================================
   LUMORA EXCHANGE
   INTERACTIVE FRONTEND ENGINE
   ===================================================== */


/* -------------------------
   DOM ELEMENTS
-------------------------- */

const navbar = document.getElementById("navbar");

const menuToggle = document.getElementById("menuToggle");

const navLinks = document.getElementById("navLinks");

const skillSearch = document.getElementById("skillSearch");

const searchClear = document.getElementById("searchClear");

const filterContainer = document.getElementById("filterContainer");

const filterButtons = document.querySelectorAll(".filter-btn");

const skillCards = document.querySelectorAll(".skill-card");

const emptyState = document.getElementById("emptyState");

const resetFilters = document.getElementById("resetFilters");

const toast = document.getElementById("toast");

const toastMessage = document.getElementById("toastMessage");

const yearElement = document.getElementById("year");

const navItems = document.querySelectorAll(".nav-link");

const skillActionButtons = document.querySelectorAll(".skill-action");


/* -------------------------
   STATE
-------------------------- */

let activeFilter = "all";

let searchQuery = "";

let toastTimer;


/* -------------------------
   INITIALIZATION
-------------------------- */

document.addEventListener("DOMContentLoaded", () => {

    initializeYear();

    initializeNavigation();

    initializeSearch();

    initializeFilters();

    initializeRevealAnimations();

    initializeScrollEffects();

    initializeSkillButtons();

    initializeResetButton();

    initializeKeyboardAccessibility();

    initializeAuthNav();

    loadCatalogSkills();

    console.log(
        "🧱 Lumora Exchange initialized successfully!"
    );

});


/* -------------------------
   YEAR
-------------------------- */

function initializeYear() {

    if (yearElement) {

        yearElement.textContent =
            new Date().getFullYear();

    }

}


/* -------------------------
   MOBILE NAVIGATION
-------------------------- */

function initializeNavigation() {

    if (!menuToggle || !navLinks) return;

    menuToggle.addEventListener("click", toggleMenu);

    navItems.forEach(link => {

        link.addEventListener("click", () => {

            closeMenu();

        });

    });

    document.addEventListener("click", (event) => {

        const clickedInsideNavbar =
            navbar.contains(event.target);

        if (!clickedInsideNavbar) {

            closeMenu();

        }

    });

}


function toggleMenu() {

    const isOpen =
        navLinks.classList.contains("open");

    if (isOpen) {

        closeMenu();

    } else {

        openMenu();

    }

}


function openMenu() {

    navLinks.classList.add("open");

    menuToggle.classList.add("active");

    menuToggle.setAttribute(
        "aria-expanded",
        "true"
    );

    document.body.classList.add("menu-open");

}


function closeMenu() {

    if (!navLinks || !menuToggle) return;

    navLinks.classList.remove("open");

    menuToggle.classList.remove("active");

    menuToggle.setAttribute(
        "aria-expanded",
        "false"
    );

    document.body.classList.remove("menu-open");

}


/* -------------------------
   SEARCH
-------------------------- */

function initializeSearch() {

    if (!skillSearch) return;

    skillSearch.addEventListener("input", () => {

        searchQuery =
            skillSearch.value.trim().toLowerCase();

        updateClearButton();

        applyFilters();

    });

    if (searchClear) {

        searchClear.addEventListener("click", () => {

            skillSearch.value = "";

            searchQuery = "";

            updateClearButton();

            applyFilters();

            skillSearch.focus();

        });

    }

}


function updateClearButton() {

    if (!searchClear) return;

    if (skillSearch.value.length > 0) {

        searchClear.classList.add("visible");

    } else {

        searchClear.classList.remove("visible");

    }

}


/* -------------------------
   CATEGORY FILTERS
-------------------------- */

function initializeFilters() {

    if (!filterContainer) return;

    filterContainer.addEventListener("click", event => {

        const button = event.target.closest(".filter-btn");
        if (!button) return;

        activeFilter = button.dataset.filter;

        filterContainer.querySelectorAll(".filter-btn").forEach(btn => {
            btn.classList.remove("active");
        });

        button.classList.add("active");

        applyFilters();

    });

}


/* -------------------------
   SEARCH + FILTER ENGINE
-------------------------- */

function applyFilters() {

    let visibleCount = 0;

    document.querySelectorAll("#skillsGrid .skill-card").forEach(card => {

        const category =
            card.dataset.category;

        const searchableText =
            (
                card.dataset.search +
                " " +
                card.textContent
            ).toLowerCase();

        const matchesCategory =
            activeFilter === "all" ||
            category === activeFilter;

        const matchesSearch =
            searchableText.includes(searchQuery);

        const shouldShow =
            matchesCategory &&
            matchesSearch;

        if (shouldShow) {

            card.classList.remove("hidden");

            visibleCount++;

        } else {

            card.classList.add("hidden");

        }

    });


    updateEmptyState(visibleCount);

}


function updateEmptyState(count) {

    if (!emptyState) return;

    if (count === 0) {

        emptyState.classList.add("visible");

    } else {

        emptyState.classList.remove("visible");

    }

}


/* -------------------------
   RESET FILTERS
-------------------------- */

function initializeResetButton() {

    if (!resetFilters) return;

    resetFilters.addEventListener("click", resetSearch);

}


function resetSearch() {

    if (skillSearch) {

        skillSearch.value = "";

    }

    searchQuery = "";

    activeFilter = "all";

    if (filterContainer) {

        filterContainer.querySelectorAll(".filter-btn").forEach(button => {

            button.classList.remove("active");

            if (button.dataset.filter === "all") {

                button.classList.add("active");

            }

        });

    }

    updateClearButton();

    applyFilters();

    showToast("All skill bricks restored!");

}


/* -------------------------
   SCROLL REVEAL
-------------------------- */

function initializeRevealAnimations() {

    const revealElements =
        document.querySelectorAll(".reveal");

    if (!("IntersectionObserver" in window)) {

        revealElements.forEach(element => {

            element.classList.add("visible");

        });

        return;

    }


    const revealObserver =
        new IntersectionObserver(
            (entries, observer) => {

                entries.forEach(entry => {

                    if (entry.isIntersecting) {

                        entry.target.classList.add("visible");

                        observer.unobserve(entry.target);

                    }

                });

            },
            {
                threshold: 0.12,
                rootMargin: "0px 0px -40px 0px"
            }
        );


    revealElements.forEach(element => {

        revealObserver.observe(element);

    });

}


/* -------------------------
   SCROLL EFFECTS
-------------------------- */

function initializeScrollEffects() {

    window.addEventListener(
        "scroll",
        handleScroll,
        { passive: true }
    );

}


function handleScroll() {

    const scrollPosition =
        window.scrollY;

    if (scrollPosition > 30) {

        navbar.classList.add("scrolled");

    } else {

        navbar.classList.remove("scrolled");

    }

    updateActiveNavigation();

}


/* -------------------------
   ACTIVE NAVIGATION
-------------------------- */

function updateActiveNavigation() {

    const sections =
        document.querySelectorAll("main section[id]");

    let currentSection = "";

    sections.forEach(section => {

        const sectionTop =
            section.offsetTop - 160;

        const sectionBottom =
            sectionTop + section.offsetHeight;

        if (
            window.scrollY >= sectionTop &&
            window.scrollY < sectionBottom
        ) {

            currentSection = section.id;

        }

    });


    navItems.forEach(link => {

        link.classList.remove("active");

        const linkTarget =
            link.getAttribute("href");

        if (linkTarget === `#${currentSection}`) {

            link.classList.add("active");

        }

    });

}


/* -------------------------
   SKILL BUTTONS
-------------------------- */

function initializeSkillButtons() {

    const grid = document.getElementById("skillsGrid");
    if (!grid) return;

    grid.addEventListener("click", event => {

        const button = event.target.closest(".skill-action");
        if (!button) return;

        const skillName = button.dataset.skill;

        window.location.href =
            "matches.html?skill=" + encodeURIComponent(skillName);

    });

}


/* -------------------------
   TOAST NOTIFICATIONS
-------------------------- */

function showToast(message) {

    if (!toast || !toastMessage) return;

    toastMessage.textContent = message;

    toast.classList.add("show");

    clearTimeout(toastTimer);

    toastTimer = setTimeout(() => {

        toast.classList.remove("show");

    }, 3000);

}


/* -------------------------
   KEYBOARD ACCESSIBILITY
-------------------------- */

function initializeKeyboardAccessibility() {

    document.addEventListener("keydown", (event) => {

        if (event.key === "Escape") {

            closeMenu();

            if (toast) {

                toast.classList.remove("show");

            }

        }

    });

}


/* -------------------------
   SESSION-AWARE NAVIGATION
-------------------------- */

async function initializeAuthNav() {

    const loginLink = document.getElementById("navLoginLink");
    const signupLink = document.getElementById("navSignupLink");
    const profileLink = document.getElementById("navProfileLink");
    const logoutBtn = document.getElementById("navLogoutBtn");

    if (!loginLink || !profileLink) return;

    const user = await window.LumoraAPI.getCurrentUser();

    loginLink.hidden = Boolean(user);
    signupLink.hidden = Boolean(user);
    profileLink.hidden = !user;
    logoutBtn.hidden = !user;

    if (user) {
        profileLink.textContent = user.name + " ↗";
        profileLink.href = user.role === "admin" ? "admin.html" : "profile.html";
        logoutBtn.addEventListener("click", () => window.LumoraAPI.logout("index.html"));
    }

}


/* -------------------------
   LIVE SKILL CATALOG (DATABASE)
-------------------------- */

const CATEGORY_STYLES = {

    design: { category: "category-blue", brick: "brick-icon-blue", icon: "icon-design", symbol: "✦" },
    technology: { category: "category-yellow", brick: "brick-icon-yellow", icon: "icon-python", symbol: "⌘" },
    programming: { category: "category-yellow", brick: "brick-icon-yellow", icon: "icon-js", symbol: "⌘" },
    creative: { category: "category-red", brick: "brick-icon-red", icon: "icon-photo", symbol: "◈" },
    business: { category: "category-green", brick: "brick-icon-green", icon: "icon-business", symbol: "★" },
    engineering: { category: "category-blue", brick: "brick-icon-blue", icon: "icon-web", symbol: "⚙" },
    languages: { category: "category-green", brick: "brick-icon-green", icon: "icon-speaking", symbol: "✉" },
    other: { category: "category-yellow", brick: "brick-icon-yellow", icon: "icon-design", symbol: "✦" }

};

function escapeHtml(value) {

    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[char]);

}

function skillStyles(category) {

    return CATEGORY_STYLES[String(category || "").toLowerCase()] ||
        CATEGORY_STYLES.other;

}

async function loadCatalogSkills() {

    const grid = document.getElementById("skillsGrid");
    if (!grid || !window.LumoraAPI) return;

    try {

        const [catalogData, categoryData] = await Promise.all([
            window.LumoraAPI.get("/api/skills"),
            window.LumoraAPI.get("/api/skills/categories")
        ]);

        const skills = catalogData.skills || [];
        const categories = (categoryData.categories || []).map(item => item.name);
        if (!skills.length) return;

        if (categories.length && filterContainer) {

            filterContainer.innerHTML =
                `<button class="filter-btn active" data-filter="all">All skills</button>` +
                categories.map(name =>
                    `<button class="filter-btn" data-filter="${escapeHtml(name)}">${escapeHtml(name.charAt(0).toUpperCase() + name.slice(1))}</button>`
                ).join("");

            if (!categories.includes(activeFilter)) activeFilter = "all";

        }

        grid.innerHTML = skills.map(skill => {

            const style = skillStyles(skill.category);
            const tags = Array.isArray(skill.tags) ? skill.tags : [];
            const searchText = [
                skill.name,
                skill.category,
                skill.searchKeywords,
                tags.join(" ")
            ].join(" ").toLowerCase();

            return `
                <article class="skill-card glass reveal"
                         data-category="${escapeHtml(skill.category)}"
                         data-search="${escapeHtml(searchText)}">

                    <div class="skill-card-top">
                        <span class="skill-category ${style.category}">
                            ${escapeHtml(String(skill.category || "Skill").toUpperCase())}
                        </span>
                        <div class="skill-brick ${style.brick}">
                            <span></span><span></span>
                        </div>
                    </div>

                    <div class="skill-icon ${style.icon}">${style.symbol}</div>

                    <h3>${escapeHtml(skill.name)}</h3>
                    <p>${escapeHtml(skill.description || "Learn and share this skill with the Lumora community.")}</p>

                    <div class="skill-meta">
                        ${tags.slice(0, 3).map(tag => `<span>${escapeHtml(tag)}</span>`).join("")}
                    </div>

                    <div class="skill-card-bottom">
                        <span class="skill-level">
                            <span class="level-dot"></span>
                            ${escapeHtml(skill.level || "Beginner friendly")}
                        </span>
                        <button class="skill-action"
                                data-skill="${escapeHtml(skill.name)}"
                                aria-label="Explore ${escapeHtml(skill.name)}">↗</button>
                    </div>

                </article>
            `;

        }).join("");

        grid.querySelectorAll(".reveal").forEach(element => {
            element.classList.add("visible");
        });

        applyFilters();

    } catch (error) {

        console.warn("Skill catalog unavailable; showing built-in cards.", error);

    }

}


/* -------------------------
   DEVELOPMENT DIAGNOSTICS
-------------------------- */

function runDiagnostics() {

    const results = {

        navbar:
            Boolean(navbar),

        search:
            Boolean(skillSearch),

        skillCards:
            document.querySelectorAll("#skillsGrid .skill-card").length,

        filters:
            filterContainer ? filterContainer.querySelectorAll(".filter-btn").length : 0,

        revealElements:
            document.querySelectorAll(".reveal").length,

        menu:
            Boolean(menuToggle),

        toast:
            Boolean(toast)

    };

    console.table(results);

    return results;

}


/* -------------------------
   OPTIONAL DEBUG ACCESS
-------------------------- */

window.Lumora = {

    reset: resetSearch,

    filter: applyFilters,

    toast: showToast,

    diagnostics: runDiagnostics

};

document.querySelectorAll(".step-card").forEach(card => {
    if (card.querySelector("h3")?.textContent.trim() === "Build your profile") {
        card.style.cursor = "pointer";

        card.addEventListener("click", () => {
            window.location.href = "profile.html";
        });
    }
});


document.querySelectorAll(".step-card").forEach(card => {
    const heading = card.querySelector("h3");

    if (heading && heading.textContent.trim() === "Find your match") {
        card.style.cursor = "pointer";

        card.addEventListener("click", () => {
            window.location.href = "matches.html";
        });
    }
});


/* -------------------------
   EXCHANGE & GROW NAVIGATION
-------------------------- */

document.querySelectorAll(".step-card").forEach(card => {

    const heading = card.querySelector("h3");

    if (
        heading &&
        heading.textContent.trim().toLowerCase() === "exchange & grow"
    ) {

        card.style.cursor = "pointer";

        card.addEventListener("click", () => {
            window.location.href = "exchange.html";
        });

    }

});
