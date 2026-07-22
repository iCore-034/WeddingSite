from __future__ import annotations

import json
import hashlib
import hmac
import os
import re
import secrets
import tempfile
import time
import zipfile
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from threading import Lock

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask


BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "guest_submissions.json"
PHOTO_UPLOAD_DIR = BASE_DIR / "photo_uploads"

# The token is stateless: no personal data is stored just to protect the form.
FORM_SECRET = (os.getenv("FORM_SECRET") or secrets.token_urlsafe(32)).encode("utf-8")
FORM_TOKEN_MAX_AGE_SECONDS = 12 * 60 * 60
MIN_FORM_FILL_SECONDS = 2
RATE_LIMIT_WINDOW_SECONDS = 15 * 60
RATE_LIMIT_SUBMISSIONS = 4
SUBMISSION_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)
SUBMISSION_ATTEMPTS_LOCK = Lock()

app = FastAPI(title="Wedding Site")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
download_security = HTTPBasic()

DRINK_OPTIONS = [
    "Водка",
    "Коньяк",
    "Красное вино п/сл",
    "Красное вино п/сух",
    "Красное вино сух",
    "Белое вино п/сл",
    "Белое вино п/сух",
    "Белое вино сух",
    "Джин",
    "Шампанское",
]

ATTENDANCE_OPTIONS = [
    "Только на церемонии",
    "Только на банкете",
    "И церемония, и банкет",
    "Пока не знаю",
    "Не смогу прийти",
]


def create_form_token(issued_at: int) -> str:
    payload = str(issued_at)
    signature = hmac.new(FORM_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def is_valid_form_token(token: str, issued_at: int) -> bool:
    expected = create_form_token(issued_at)
    return hmac.compare_digest(token, expected)


def get_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    if forwarded_for:
        return forwarded_for.split(",", maxsplit=1)[0].strip()
    return request.client.host if request.client else "unknown"


def is_rate_limited(client_ip: str, now: float) -> bool:
    with SUBMISSION_ATTEMPTS_LOCK:
        attempts = SUBMISSION_ATTEMPTS[client_ip]
        cutoff = now - RATE_LIMIT_WINDOW_SECONDS
        while attempts and attempts[0] < cutoff:
            attempts.popleft()

        if len(attempts) >= RATE_LIMIT_SUBMISSIONS:
            return True

        attempts.append(now)
        return False


def is_safe_guest_value(value: str, max_length: int) -> bool:
    normalized = value.strip()
    if len(normalized) > max_length:
        return False
    return not re.search(r"(?:https?://|www\.|<[^>]+>)", normalized, flags=re.IGNORECASE)


def require_download_access(credentials: HTTPBasicCredentials = Depends(download_security)) -> None:
    valid_login = secrets.compare_digest(credentials.username, "admin")
    valid_password = secrets.compare_digest(credentials.password, "admin12345")
    if valid_login and valid_password:
        return

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Неверный логин или пароль.",
        headers={"WWW-Authenticate": "Basic"},
    )


def load_submissions() -> list[dict[str, object]]:
    if not DATA_FILE.exists():
        return []

    try:
        loaded = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []

    return loaded if isinstance(loaded, list) else []


def sanitize_filename(filename: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
    return cleaned or "photo"


def save_uploaded_photo(upload: UploadFile) -> str | None:
    original_name = Path(upload.filename or "").name
    if not original_name:
        return None

    safe_name = sanitize_filename(original_name)
    suffix = Path(safe_name).suffix.lower()
    allowed_suffixes = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".avif"}
    if suffix not in allowed_suffixes:
        return None

    PHOTO_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target_name = f"{timestamp}-{safe_name}"
    target_path = PHOTO_UPLOAD_DIR / target_name

    with target_path.open("wb") as output_file:
        while True:
            chunk = upload.file.read(1024 * 1024)
            if not chunk:
                break
            output_file.write(chunk)

    return target_name


@app.get("/")
async def home(request: Request, success: int = 0) -> object:
    issued_at = int(time.time())
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "drink_options": DRINK_OPTIONS,
            "attendance_options": ATTENDANCE_OPTIONS,
            "success": bool(success),
            "form_issued_at": issued_at,
            "form_token": create_form_token(issued_at),
        },
    )


@app.get("/submissions")
async def submissions_page(request: Request) -> object:
    submissions = load_submissions()
    total_guests = sum(
        len(entry.get("guests", []))
        for entry in submissions
        if isinstance(entry, dict) and isinstance(entry.get("guests"), list)
    )
    drink_counts: dict[str, int] = {drink: 0 for drink in DRINK_OPTIONS}
    other_drinks: list[str] = []

    for submission in submissions:
        if not isinstance(submission, dict):
            continue

        guests = submission.get("guests", [])
        if not isinstance(guests, list):
            continue

        for guest in guests:
            if not isinstance(guest, dict):
                continue

            drinks = guest.get("drinks", [])
            if not isinstance(drinks, list):
                continue

            for drink in drinks:
                drink_name = str(drink).strip()
                if not drink_name:
                    continue
                if drink_name in drink_counts:
                    drink_counts[drink_name] += 1
                elif drink_name not in other_drinks:
                    other_drinks.append(drink_name)

    drink_summary = [
        {"name": drink, "count": count}
        for drink, count in drink_counts.items()
        if count > 0
    ]

    return templates.TemplateResponse(
        request,
        "submissions.html",
        {
            "submissions": submissions,
            "total_guests": total_guests,
            "drink_summary": drink_summary,
            "other_drinks": other_drinks,
        },
    )


@app.get("/photo")
async def photo_page(request: Request, success: int = 0) -> object:
    return templates.TemplateResponse(
        request,
        "photo.html",
        {
            "success": bool(success),
        },
    )


@app.post("/photo")
async def upload_photo(request: Request, photos: list[UploadFile] = File(...)) -> RedirectResponse:
    saved_files = 0

    for photo in photos:
        saved_name = save_uploaded_photo(photo)
        if saved_name:
            saved_files += 1
        await photo.close()

    return RedirectResponse(url=f"/photo?success={1 if saved_files else 0}", status_code=303)


@app.get("/save-all-photo")
async def download_all_photos(_: None = Depends(require_download_access)) -> FileResponse:
    photos = [path for path in PHOTO_UPLOAD_DIR.iterdir() if path.is_file()] if PHOTO_UPLOAD_DIR.exists() else []
    if not photos:
        raise HTTPException(status_code=404, detail="Загруженных фотографий пока нет.")

    with tempfile.NamedTemporaryFile(prefix="wedding-photos-", suffix=".zip", delete=False) as archive_file:
        archive_path = Path(archive_file.name)

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for photo in photos:
            archive.write(photo, arcname=photo.name)

    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename="wedding-photos.zip",
        background=BackgroundTask(archive_path.unlink, missing_ok=True),
    )


@app.get("/save-guest-submissions")
async def download_guest_submissions(_: None = Depends(require_download_access)) -> Response:
    content = DATA_FILE.read_bytes() if DATA_FILE.exists() else b"[]\n"
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="guest_submissions.json"'},
    )


@app.post("/submit")
async def submit_guest_form(request: Request) -> RedirectResponse:
    form = await request.form()
    now = time.time()

    # Bots commonly fill every input, including this intentionally hidden one.
    if form.get("contact_website", "").strip():
        return RedirectResponse(url="/", status_code=303)

    try:
        issued_at = int(form.get("form_issued_at", ""))
    except (TypeError, ValueError):
        return RedirectResponse(url="/", status_code=303)

    token = form.get("form_token", "")
    form_age = now - issued_at
    if (
        not isinstance(token, str)
        or not is_valid_form_token(token, issued_at)
        or form_age < MIN_FORM_FILL_SECONDS
        or form_age > FORM_TOKEN_MAX_AGE_SECONDS
        or is_rate_limited(get_client_ip(request), now)
    ):
        return RedirectResponse(url="/", status_code=303)

    guest_first_name = form.getlist("guest_first_name")
    guest_last_name = form.getlist("guest_last_name")
    guest_attendance = form.getlist("guest_attendance")
    guest_drinks = form.getlist("guest_drinks")
    guest_dietary_note = form.getlist("guest_dietary_note")

    guests = []
    max_len = max(
        len(guest_first_name),
        len(guest_last_name),
        len(guest_attendance),
        len(guest_drinks),
        len(guest_dietary_note),
        0,
    )

    for index in range(max_len):
        first_name = guest_first_name[index].strip() if index < len(guest_first_name) else ""
        last_name = guest_last_name[index].strip() if index < len(guest_last_name) else ""
        attendance = guest_attendance[index].strip() if index < len(guest_attendance) else ""
        drinks_raw = guest_drinks[index].strip() if index < len(guest_drinks) else ""
        dietary_note = guest_dietary_note[index].strip() if index < len(guest_dietary_note) else ""
        drinks = [item for item in drinks_raw.split("|") if item]

        if not first_name and not last_name:
            continue

        if (
            not is_safe_guest_value(first_name, 60)
            or not is_safe_guest_value(last_name, 80)
            or not is_safe_guest_value(dietary_note, 300)
            or attendance not in {"", *ATTENDANCE_OPTIONS}
            or len(drinks) > len(DRINK_OPTIONS) + 1
            or any(
                drink not in DRINK_OPTIONS and not is_safe_guest_value(drink, 80)
                for drink in drinks
            )
        ):
            return RedirectResponse(url="/", status_code=303)

        guests.append(
            {
                "first_name": first_name,
                "last_name": last_name,
                "attendance": attendance,
                "drinks": drinks,
                "dietary_note": dietary_note,
            }
        )

    if guests:
        existing_guests: list[dict[str, object]] = []
        if DATA_FILE.exists():
            try:
                loaded = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    existing_guests = loaded
            except json.JSONDecodeError:
                existing_guests = []

        existing_guests.append({"guests": guests})
        DATA_FILE.write_text(
            json.dumps(existing_guests, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return RedirectResponse(url="/?success=1", status_code=303)
