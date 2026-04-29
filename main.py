from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates


BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "guest_submissions.json"
PHOTO_UPLOAD_DIR = BASE_DIR / "photo_uploads"

app = FastAPI(title="Wedding Site")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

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
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "drink_options": DRINK_OPTIONS,
            "attendance_options": ATTENDANCE_OPTIONS,
            "success": bool(success),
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


@app.post("/submit")
async def submit_guest_form(request: Request) -> RedirectResponse:
    form = await request.form()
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
