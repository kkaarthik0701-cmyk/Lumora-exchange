"""Authentication API routes: signup, login, logout, session check, OTP, password reset."""

from datetime import timedelta
import secrets

from flask import Blueprint, current_app, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db, limiter
from models.base import utcnow
from models.user import AuthToken, User, UserProfile
from services.auth_helpers import (
    create_session_token,
    fail,
    get_json_body,
    is_valid_email,
    load_current_user,
    login_required,
    normalize_email,
    ok,
    revoke_session_token,
    revoke_user_sessions,
    validate_password,
)
from services.credit_service import grant_starter_credits
from services.email_service import send_email
from services.notification_service import create_notification, ensure_preferences

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _issue_session(user: User, remember_me: bool = False) -> None:
    session.clear()
    now = utcnow()
    if remember_me:
        lifetime = current_app.config.get("PERMANENT_SESSION_LIFETIME") or timedelta(days=30)
    else:
        lifetime = timedelta(hours=int(current_app.config.get("SESSION_TOKEN_HOURS", 24)))
    raw_sid = create_session_token(user.id, now + lifetime)
    session["user_id"] = user.id
    session["role"] = user.role
    session["sid"] = raw_sid
    session.permanent = bool(remember_me)
    user.last_login_at = now
    request.environ["lumora.csrf_rotate"] = True

    # Opportunistically clean up this user's expired session token rows (keeps table compact)
    cutoff = now - timedelta(days=1)
    AuthToken.query.filter(
        AuthToken.user_id == user.id,
        AuthToken.purpose == "session",
        AuthToken.expires_at < cutoff,
    ).delete(synchronize_session=False)


@auth_bp.post("/signup")
@limiter.limit("10 per minute")
def signup():
    data = get_json_body()
    name = (data.get("name") or "").strip()
    email = normalize_email(data.get("email") or "")
    password = data.get("password") or ""
    confirm = data.get("confirmPassword")
    accepted_terms = bool(data.get("acceptedTerms", True))

    if len(name) < 2 or len(name) > 120:
        return fail("Please enter your full name (2–120 characters).")
    if not is_valid_email(email):
        return fail("Please enter a valid email address.")
    if not accepted_terms:
        return fail("You must accept the terms to create an account.")

    valid_pw, pw_errors = validate_password(password)
    if not valid_pw:
        return fail(pw_errors[0], details={"passwordErrors": pw_errors})
    if confirm is not None and password != confirm:
        return fail("Passwords do not match.")

    if User.query.filter_by(email=email).first():
        return fail("An account with this email already exists.", status=409)

    user = User(name=name, email=email, role="student", status="active", is_verified=False)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    db.session.add(UserProfile(user_id=user.id))
    ensure_preferences(user.id)
    grant_starter_credits(user.id)
    create_notification(
        user_id=user.id,
        category="system",
        event_key=f"welcome:{user.id}",
        title="Welcome to Lumora Exchange!",
        message="Your account is ready with starter exchange credits. Complete your profile to start matching.",
        action_url="profile.html",
        action_label="Complete Profile",
        respect_preferences=False,
    )
    _issue_session(user, remember_me=bool(data.get("rememberMe", False)))
    db.session.commit()

    return ok({"user": user.to_summary_dict()}, status=201, message="Account created successfully.")


@auth_bp.post("/login")
@limiter.limit("15 per minute")
def login():
    data = get_json_body()
    email = normalize_email(data.get("email") or "")
    password = data.get("password") or ""
    remember_me = bool(data.get("rememberMe", False))

    if not is_valid_email(email) or not password:
        return fail("Please enter both email and password.")

    user = User.query.filter_by(email=email).first()
    if user is None or not user.check_password(password):
        return fail("Invalid email or password.", status=401)
    if user.status in {"banned", "suspended"}:
        return fail(f"Your account is currently {user.status}.", status=403)
    if user.status == "inactive":
        return fail("Your account is inactive. Please contact an administrator.", status=403)

    _issue_session(user, remember_me=remember_me)
    db.session.commit()
    return ok({"user": user.to_summary_dict()}, message="Logged in successfully.")


@auth_bp.post("/logout")
def logout():
    revoke_session_token(session.get("sid"))
    session.clear()
    request.environ["lumora.csrf_rotate"] = True
    db.session.commit()
    return ok(message="Logged out successfully.")


@auth_bp.get("/me")
def me():
    user = load_current_user()
    if user is None:
        return ok({"authenticated": False, "user": None})
    return ok({"authenticated": True, "user": user.to_summary_dict()})


@auth_bp.post("/forgot-password")
@limiter.limit("5 per minute")
def forgot_password():
    data = get_json_body()
    email = normalize_email(data.get("email") or "")
    if not is_valid_email(email):
        return fail("Please enter a valid email address.")

    user = User.query.filter_by(email=email).first()
    # Always return a generic success message to prevent email enumeration
    if user is not None:
        raw_token = secrets.token_urlsafe(32)
        expiry = utcnow() + timedelta(minutes=current_app.config["RESET_TOKEN_EXPIRY_MINUTES"])
        token = AuthToken(
            user_id=user.id,
            purpose="password_reset",
            token_hash=generate_password_hash(raw_token),
            expires_at=expiry,
        )
        db.session.add(token)
        db.session.commit()

        reset_link = f"{current_app.config['APP_BASE_URL']}/auth.html?mode=reset&token={raw_token}&email={email}"
        send_email(
            to_email=user.email,
            subject="Reset your Lumora Exchange password",
            text_body=(
                f"Hi {user.name},\n\n"
                f"Click the link below to reset your password (valid for "
                f"{current_app.config['RESET_TOKEN_EXPIRY_MINUTES']} minutes):\n{reset_link}\n\n"
                f"If you did not request this, you can safely ignore this email."
            ),
        )

    return ok(message="If an account matches that email, a password reset link has been sent.")


@auth_bp.post("/reset-password")
@limiter.limit("10 per minute")
def reset_password():
    data = get_json_body()
    email = normalize_email(data.get("email") or "")
    raw_token = (data.get("token") or "").strip()
    new_password = data.get("password") or ""
    confirm = data.get("confirmPassword")

    if not is_valid_email(email) or not raw_token:
        return fail("Reset link is invalid or incomplete.")
    valid_pw, pw_errors = validate_password(new_password)
    if not valid_pw:
        return fail(pw_errors[0], details={"passwordErrors": pw_errors})
    if confirm is not None and new_password != confirm:
        return fail("Passwords do not match.")

    user = User.query.filter_by(email=email).first()
    if user is None:
        return fail("Invalid or expired reset link.", status=400)

    now = utcnow()
    tokens = (
        AuthToken.query.filter_by(user_id=user.id, purpose="password_reset", consumed_at=None)
        .order_by(AuthToken.created_at.desc())
        .all()
    )
    matched = None
    for t in tokens:
        expires = t.expires_at if t.expires_at.tzinfo else t.expires_at.replace(tzinfo=now.tzinfo)
        if expires >= now and check_password_hash(t.token_hash, raw_token):
            matched = t
            break

    if matched is None:
        return fail("Invalid or expired reset link.", status=400)

    user.set_password(new_password)
    # Consume ALL outstanding reset/OTP tokens and revoke every active session for this account
    AuthToken.query.filter(
        AuthToken.user_id == user.id,
        AuthToken.purpose.in_(["password_reset", "otp_login", "otp_signup"]),
        AuthToken.consumed_at.is_(None),
    ).update({"consumed_at": now}, synchronize_session=False)
    revoke_user_sessions(user.id)
    session.clear()
    request.environ["lumora.csrf_rotate"] = True
    db.session.commit()
    return ok(message="Password updated successfully. You can now log in.")


@auth_bp.post("/otp/send")
@limiter.limit("5 per minute")
def send_otp():
    data = get_json_body()
    email = normalize_email(data.get("email") or "")
    purpose = (data.get("purpose") or "login").strip().lower()
    if purpose not in {"login", "signup"}:
        return fail("OTP purpose must be 'login' or 'signup'.")
    if not is_valid_email(email):
        return fail("Please enter a valid email address.")

    user = User.query.filter_by(email=email).first()
    if user is None:
        # Avoid leaking whether account exists
        return ok(message="If your email is registered, a 6-digit OTP has been sent.")

    now = utcnow()
    cooldown = current_app.config["OTP_RESEND_COOLDOWN_SECONDS"]
    recent = (
        AuthToken.query.filter_by(user_id=user.id, purpose=f"otp_{purpose}", consumed_at=None)
        .order_by(AuthToken.created_at.desc())
        .first()
    )
    if recent:
        created = recent.created_at if recent.created_at.tzinfo else recent.created_at.replace(tzinfo=now.tzinfo)
        if (now - created).total_seconds() < cooldown:
            wait_sec = int(cooldown - (now - created).total_seconds())
            return fail(f"Please wait {wait_sec} seconds before requesting another OTP.", status=429)

    otp_code = f"{secrets.randbelow(1000000):06d}"
    expiry = now + timedelta(minutes=current_app.config["OTP_EXPIRY_MINUTES"])
    db.session.add(
        AuthToken(
            user_id=user.id,
            purpose=f"otp_{purpose}",
            token_hash=generate_password_hash(otp_code),
            expires_at=expiry,
        )
    )
    db.session.commit()

    send_email(
        to_email=user.email,
        subject="Your Lumora Exchange verification code",
        text_body=(
            f"Hi {user.name},\n\n"
            f"Your 6-digit verification code is: {otp_code}\n"
            f"It expires in {current_app.config['OTP_EXPIRY_MINUTES']} minutes."
        ),
    )
    return ok(message="If your email is registered, a 6-digit OTP has been sent.")


@auth_bp.post("/otp/verify")
@limiter.limit("10 per minute")
def verify_otp():
    data = get_json_body()
    email = normalize_email(data.get("email") or "")
    code = (data.get("code") or "").strip()
    purpose = (data.get("purpose") or "login").strip().lower()
    if purpose not in {"login", "signup"}:
        return fail("OTP purpose must be 'login' or 'signup'.")
    if not is_valid_email(email) or not code.isdigit() or len(code) != 6:
        return fail("Please enter a valid email and 6-digit OTP code.")

    user = User.query.filter_by(email=email).first()
    if user is None:
        return fail("Invalid or expired OTP code.", status=400)
    if user.status in {"banned", "suspended"}:
        return fail(f"Your account is currently {user.status}.", status=403)
    if user.status == "inactive":
        return fail("Your account is inactive. Please contact an administrator.", status=403)

    now = utcnow()
    token = (
        AuthToken.query.filter_by(user_id=user.id, purpose=f"otp_{purpose}", consumed_at=None)
        .order_by(AuthToken.created_at.desc())
        .first()
    )
    if token is None:
        return fail("Invalid or expired OTP code.", status=400)

    expires = token.expires_at if token.expires_at.tzinfo else token.expires_at.replace(tzinfo=now.tzinfo)
    if expires < now or token.attempts >= current_app.config["OTP_MAX_ATTEMPTS"]:
        return fail("OTP expired or too many attempts. Please request a new code.", status=400)

    token.attempts += 1
    if not check_password_hash(token.token_hash, code):
        db.session.commit()
        return fail("Incorrect OTP code.", status=400)

    token.consumed_at = now
    user.is_verified = True
    _issue_session(user, remember_me=bool(data.get("rememberMe", True)))
    db.session.commit()
    return ok({"user": user.to_summary_dict()}, message="Verification successful.")


@auth_bp.post("/change-password")
@login_required
@limiter.limit("10 per minute")
def change_password():
    user = load_current_user()
    data = get_json_body()
    current_pw = data.get("currentPassword") or ""
    new_pw = data.get("newPassword") or ""

    if not user.check_password(current_pw):
        return fail("Current password is incorrect.", status=400)
    valid_pw, pw_errors = validate_password(new_pw)
    if not valid_pw:
        return fail(pw_errors[0], details={"passwordErrors": pw_errors})

    user.set_password(new_pw)
    # Revoke every other session/device; keep the current session active
    revoke_user_sessions(user.id, except_sid=session.get("sid"))
    db.session.commit()
    return ok(message="Password changed successfully.")
