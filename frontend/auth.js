/* ==========================================
   LUMORA EXCHANGE
   ENHANCED AUTHENTICATION INTERFACE
========================================== */


/* ==========================================
   ELEMENT REFERENCES
========================================== */

const signupTab = document.getElementById("signupTab");
const loginTab = document.getElementById("loginTab");

const signupForm = document.getElementById("signupForm");
const loginForm = document.getElementById("loginForm");
const forgotForm = document.getElementById("forgotForm");
const otpForm = document.getElementById("otpForm");
const newPasswordForm = document.getElementById("newPasswordForm");

const authTabs = document.getElementById("authTabs");

const authTitle = document.getElementById("authTitle");
const authSubtitle = document.getElementById("authSubtitle");

const signupPassword = document.getElementById("signupPassword");
const confirmPassword = document.getElementById("confirmPassword");

const passwordMatch = document.getElementById("passwordMatch");
const strengthText = document.getElementById("strengthText");

const toast = document.getElementById("toast");
const toastMessage = document.getElementById("toastMessage");

const otpEntry = document.getElementById("otpEntry");
const otpEmail = document.getElementById("otpEmail");
const otpCode = document.getElementById("otpCode");

let toastTimer;
let otpPurpose = "login";

function handleApiError(error) {

    console.error("Lumora API error:", error);

    showToast(
        error && error.message
            ? error.message
            : "Something went wrong. Please try again."
    );

}

function redirectAfterAuth() {

    const rawNext =
        new URLSearchParams(window.location.search).get("next");

    let safeTarget = "index.html";

    if (rawNext && !rawNext.startsWith("//")) {
        try {
            const parsed = new URL(rawNext, window.location.origin);
            if (
                parsed.origin === window.location.origin &&
                (parsed.protocol === "http:" || parsed.protocol === "https:")
            ) {
                safeTarget = parsed.pathname + parsed.search + parsed.hash;
            }
        } catch (_err) {
            safeTarget = "index.html";
        }
    }

    window.location.replace(safeTarget);

}

function setBusy(target, busy) {

    const button = target?.matches?.("button")
        ? target
        : target?.querySelector('button[type="submit"]');

    if (button) button.disabled = busy;

}


/* ==========================================
   UTILITY FUNCTIONS
========================================== */

function showToast(message) {

    if (!toast || !toastMessage) return;

    toastMessage.textContent = message;
    toast.classList.add("show");

    clearTimeout(toastTimer);

    toastTimer = setTimeout(() => {
        toast.classList.remove("show");
    }, 3500);

}


function isValidEmail(email) {

    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);

}


function hideAllForms() {

    [
        signupForm,
        loginForm,
        forgotForm,
        otpForm,
        newPasswordForm
    ].forEach(form => {

        if (form) form.classList.add("hidden");

    });

}


/* ==========================================
   FORM SWITCHING
========================================== */

function showSignup() {

    hideAllForms();

    if (signupForm)
        signupForm.classList.remove("hidden");

    if (authTabs)
        authTabs.classList.remove("hidden");

    if (signupTab)
        signupTab.classList.add("active");

    if (loginTab)
        loginTab.classList.remove("active");

    if (authTitle)
        authTitle.textContent = "Create your account";

    if (authSubtitle)
        authSubtitle.textContent =
            "Start your journey of learning and sharing.";

}


function showLogin() {

    hideAllForms();

    if (loginForm)
        loginForm.classList.remove("hidden");

    if (authTabs)
        authTabs.classList.remove("hidden");

    if (signupTab)
        signupTab.classList.remove("active");

    if (loginTab)
        loginTab.classList.add("active");

    if (authTitle)
        authTitle.textContent = "Welcome back!";

    if (authSubtitle)
        authSubtitle.textContent =
            "Continue building your skills with Lumora.";

}


function showForgotPassword() {

    hideAllForms();

    if (forgotForm)
        forgotForm.classList.remove("hidden");

    if (authTabs)
        authTabs.classList.add("hidden");

    if (authTitle)
        authTitle.textContent = "Password recovery";

    if (authSubtitle)
        authSubtitle.textContent =
            "Let's help you get back into your account.";

}


function showOTP() {

    hideAllForms();

    if (otpForm)
        otpForm.classList.remove("hidden");

    if (authTabs)
        authTabs.classList.add("hidden");

    if (otpEntry)
        otpEntry.classList.add("hidden");

    if (authTitle)
        authTitle.textContent = "OTP verification";

    if (authSubtitle)
        authSubtitle.textContent =
            "Verify your identity through the OTP interface.";

}


function showNewPassword() {

    hideAllForms();

    if (newPasswordForm)
        newPasswordForm.classList.remove("hidden");

    if (authTabs)
        authTabs.classList.add("hidden");

    if (authTitle)
        authTitle.textContent = "Password update";

    if (authSubtitle)
        authSubtitle.textContent =
            "Create your new password.";

}


/* ==========================================
   TAB & NAVIGATION EVENTS
========================================== */

if (signupTab)
    signupTab.addEventListener("click", showSignup);

if (loginTab)
    loginTab.addEventListener("click", showLogin);


const switchToLogin = document.getElementById("switchToLogin");

if (switchToLogin)
    switchToLogin.addEventListener("click", showLogin);


const switchToSignup = document.getElementById("switchToSignup");

if (switchToSignup)
    switchToSignup.addEventListener("click", showSignup);


const forgotPasswordButton =
    document.getElementById("forgotPasswordButton");

if (forgotPasswordButton)
    forgotPasswordButton.addEventListener(
        "click",
        showForgotPassword
    );


const backToLogin = document.getElementById("backToLogin");

if (backToLogin)
    backToLogin.addEventListener("click", showLogin);


const backFromOtp = document.getElementById("backFromOtp");

if (backFromOtp)
    backFromOtp.addEventListener("click", showLogin);


/* ==========================================
   PASSWORD VISIBILITY
========================================== */

document.querySelectorAll(".password-toggle")
    .forEach(button => {

        button.addEventListener("click", () => {

            const target =
                document.getElementById(button.dataset.target);

            if (!target) return;

            target.type =
                target.type === "password"
                    ? "text"
                    : "password";

            button.textContent =
                target.type === "text"
                    ? "◎"
                    : "◉";

        });

    });


/* ==========================================
   PASSWORD REQUIREMENTS
========================================== */

const rules = {

    length: document.getElementById("ruleLength"),

    upper: document.getElementById("ruleUpper"),

    lower: document.getElementById("ruleLower"),

    number: document.getElementById("ruleNumber"),

    special: document.getElementById("ruleSpecial")

};


function evaluatePassword(password) {

    const results = {

        length: password.length >= 8,

        upper: /[A-Z]/.test(password),

        lower: /[a-z]/.test(password),

        number: /[0-9]/.test(password),

        special: /[^A-Za-z0-9]/.test(password)

    };

    Object.keys(results).forEach(key => {

        if (rules[key]) {

            rules[key].classList.toggle(
                "valid",
                results[key]
            );

        }

    });

    const score =
        Object.values(results).filter(Boolean).length;

    updateStrength(score);

    return results;

}


function updateStrength(score) {

    const bars =
        document.querySelectorAll(".strength-bars span");

    bars.forEach((bar, index) => {

        bar.style.background = "#D9DDE2";

        if (index < score) {

            if (score <= 2) {

                bar.style.background = "#E64B3C";

            } else if (score <= 4) {

                bar.style.background = "#F4C542";

            } else {

                bar.style.background = "#4DAB73";

            }

        }

    });

    const labels = [
        "Very weak",
        "Weak",
        "Fair",
        "Good",
        "Strong",
        "Excellent"
    ];

    if (strengthText) {

        strengthText.textContent =
            labels[score] || "Password strength";

    }

}


if (signupPassword) {

    signupPassword.addEventListener("input", () => {

        evaluatePassword(signupPassword.value);

        checkPasswordMatch();

    });

}


/* ==========================================
   CONFIRM PASSWORD
========================================== */

function checkPasswordMatch() {

    if (!signupPassword || !confirmPassword || !passwordMatch)
        return false;

    const first = signupPassword.value;
    const second = confirmPassword.value;

    if (!second) {

        passwordMatch.textContent = "";

        passwordMatch.className =
            "validation-message";

        return false;

    }

    if (first === second) {

        passwordMatch.textContent =
            "✓ Passwords match";

        passwordMatch.className =
            "validation-message success";

        return true;

    }

    passwordMatch.textContent =
        "Passwords do not match";

    passwordMatch.className =
        "validation-message error";

    return false;

}


if (confirmPassword)
    confirmPassword.addEventListener(
        "input",
        checkPasswordMatch
    );


/* ==========================================
   SIGN UP
========================================== */

if (signupForm) {

    signupForm.addEventListener("submit", event => {

        event.preventDefault();

        const name =
            document.getElementById("signupName")?.value.trim();

        const email =
            document.getElementById("signupEmail")?.value.trim();

        const password =
            signupPassword?.value || "";

        const confirmation =
            confirmPassword?.value || "";

        const terms =
            document.getElementById("termsCheckbox")?.checked;

        if (!name || name.length < 2) {

            showToast("Please enter your full name.");

            return;

        }

        if (!email || !isValidEmail(email)) {

            showToast("Please enter a valid email address.");

            return;

        }

        const passwordResults =
            evaluatePassword(password);

        const isStrong =
            Object.values(passwordResults).every(Boolean);

        if (!isStrong) {

            showToast(
                "Please meet all password requirements."
            );

            return;

        }

        if (password !== confirmation) {

            showToast("Your passwords do not match.");

            return;

        }

        if (!terms) {

            showToast(
                "Please accept the terms and conditions."
            );

            return;

        }

        setBusy(signupForm, true);

        LumoraAPI.post("/api/auth/signup", {
            name,
            email,
            password,
            confirmPassword: confirmation,
            acceptedTerms: Boolean(terms)
        })
            .then(() => {

                showToast("Account created! Welcome to Lumora Exchange.");

                redirectAfterAuth();

            })
            .catch(handleApiError)
            .finally(() => setBusy(signupForm, false));

    });

}


/* ==========================================
   LOGIN
========================================== */

if (loginForm) {

    loginForm.addEventListener("submit", event => {

        event.preventDefault();

        const email =
            document.getElementById("loginEmail")
                ?.value.trim();

        const password =
            document.getElementById("loginPassword")
                ?.value;

        if (!email || !isValidEmail(email)) {

            showToast("Please enter a valid email address.");

            return;

        }

        if (!password) {

            showToast("Please enter your password.");

            return;

        }

        setBusy(loginForm, true);

        LumoraAPI.post("/api/auth/login", {
            email,
            password,
            rememberMe: Boolean(
                document.getElementById("rememberMe")?.checked
            )
        })
            .then(() => {

                showToast("Welcome back!");

                redirectAfterAuth();

            })
            .catch(handleApiError)
            .finally(() => setBusy(loginForm, false));

    });

}


/* ==========================================
   FORGOT PASSWORD
========================================== */

if (forgotForm) {

    forgotForm.addEventListener("submit", event => {

        event.preventDefault();

        const email =
            document.getElementById("resetEmail")
                ?.value.trim();

        if (!email || !isValidEmail(email)) {

            showToast(
                "Please enter a valid email address."
            );

            return;

        }

        setBusy(forgotForm, true);

        LumoraAPI.post("/api/auth/forgot-password", { email })
            .then(data => {

                showToast(
                    data?.message ||
                    "If an account matches that email, a password reset link has been sent."
                );

            })
            .catch(handleApiError)
            .finally(() => setBusy(forgotForm, false));

    });

}


/* ==========================================
   OTP FLOW
========================================== */

const signupOtpButton =
    document.getElementById("signupOtpButton");

const loginOtpButton =
    document.getElementById("loginOtpButton");


function openOtpFlow(purpose, email) {

    otpPurpose = purpose;

    if (otpEmail && email) otpEmail.value = email;

    if (otpCode) otpCode.value = "";

    if (otpEntry) otpEntry.classList.add("hidden");

    showOTP();

}


if (signupOtpButton)
    signupOtpButton.addEventListener("click", () => {
        const email = document.getElementById("signupEmail")?.value.trim();
        if (!email || !isValidEmail(email)) {
            showToast("Enter your registered email to receive a verification code.");
            return;
        }
        showToast("OTP verification is for existing accounts. Create your account first if you are new.");
        openOtpFlow("signup", email);
    });


if (loginOtpButton)
    loginOtpButton.addEventListener("click", () =>
        openOtpFlow(
            "login",
            document.getElementById("loginEmail")?.value.trim()
        )
    );


if (otpForm) {

    otpForm.addEventListener("submit", event => {

        event.preventDefault();

        const email =
            otpEmail?.value.trim();

        if (!email || !isValidEmail(email)) {

            showToast("Please enter a valid email.");

            return;

        }

        setBusy(otpForm, true);

        LumoraAPI.post("/api/auth/otp/send", {
            email,
            purpose: otpPurpose
        })
            .then(() => {

                if (otpEntry)
                    otpEntry.classList.remove("hidden");

                showToast(
                    "If your email is registered, a 6-digit code has been sent."
                );

            })
            .catch(handleApiError)
            .finally(() => setBusy(otpForm, false));

    });

}


const verifyOtpButton =
    document.getElementById("verifyOtpButton");


if (verifyOtpButton) {

    verifyOtpButton.addEventListener("click", () => {

        const code =
            otpCode?.value.trim();

        if (!/^\d{6}$/.test(code || "")) {

            showToast(
                "Enter a valid 6-digit OTP."
            );

            return;

        }

        setBusy(verifyOtpButton, true);

        LumoraAPI.post("/api/auth/otp/verify", {
            email: otpEmail?.value.trim(),
            code,
            purpose: otpPurpose
        })
            .then(() => {

                showToast("Verification successful!");

                redirectAfterAuth();

            })
            .catch(handleApiError)
            .finally(() => setBusy(verifyOtpButton, false));

    });

}


const resendOtpButton =
    document.getElementById("resendOtpButton");


if (resendOtpButton) {

    resendOtpButton.addEventListener("click", () => {

        const email = otpEmail?.value.trim();

        if (!email || !isValidEmail(email)) {

            showToast("Please enter a valid email.");

            return;

        }

        resendOtpButton.disabled = true;

        LumoraAPI.post("/api/auth/otp/send", {
            email,
            purpose: otpPurpose
        })
            .then(() =>
                showToast(
                    "If your email is registered, a new 6-digit code has been sent."
                )
            )
            .catch(handleApiError)
            .finally(() => { resendOtpButton.disabled = false; });

    });

}


/* ==========================================
   NEW PASSWORD
========================================== */

if (newPasswordForm) {

    newPasswordForm.addEventListener("submit", event => {

        event.preventDefault();

        const password =
            document.getElementById("newPassword")?.value || "";

        const confirmation =
            document.getElementById("newPasswordConfirm")
                ?.value || "";

        const strong = password.length >= 8 &&
            /[A-Z]/.test(password) &&
            /[a-z]/.test(password) &&
            /[0-9]/.test(password) &&
            /[^A-Za-z0-9]/.test(password);

        if (!strong) {

            showToast(
                "Please meet all password requirements (8+ chars, upper, lower, number, symbol)."
            );

            return;

        }

        if (password !== confirmation) {

            showToast(
                "The new passwords do not match."
            );

            return;

        }

        const search =
            new URLSearchParams(window.location.search);

        const token = search.get("token");
        const email = search.get("email");

        if (!token || !email) {

            showToast(
                "This reset link is invalid. Please request a new one."
            );

            showForgotPassword();

            return;

        }

        setBusy(newPasswordForm, true);

        LumoraAPI.post("/api/auth/reset-password", {
            email,
            token,
            password,
            confirmPassword: confirmation
        })
            .then(() => {

                showToast(
                    "Password updated successfully. You can now log in."
                );

                showLogin();

            })
            .catch(handleApiError)
            .finally(() => setBusy(newPasswordForm, false));

    });

}


/* ==========================================
   ACCESSIBILITY
========================================== */

document.addEventListener("keydown", event => {

    if (event.key === "Escape" && toast) {

        toast.classList.remove("show");

    }

});


/* ==========================================
   INITIALIZATION
========================================== */

showSignup();


/* ==========================================
   URL MODE
========================================== */

const params =
    new URLSearchParams(window.location.search);

const requestedMode =
    params.get("mode");

if (requestedMode === "login") {

    showLogin();

} else {

    showSignup();

}


if (
    requestedMode === "reset" &&
    params.get("token") &&
    params.get("email")
) {

    showNewPassword();

} else {

    LumoraAPI.getCurrentUser().then(user => {

        if (user) redirectAfterAuth();

    });

}


console.log("Lumora Exchange authentication interface ready!");