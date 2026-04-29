const guestList = document.querySelector("#guest-list");
const addGuestButton = document.querySelector("#add-guest");
const removeGuestButton = document.querySelector("#remove-guest");
const template = document.querySelector("#guest-row-template");

const drinkModal = document.querySelector("#drink-modal");
const attendanceModal = document.querySelector("#attendance-modal");
const drinkModalCheckboxes = drinkModal
    ? Array.from(drinkModal.querySelectorAll('.drink-option input[type="checkbox"]'))
    : [];
const attendanceModalRadios = attendanceModal
    ? Array.from(attendanceModal.querySelectorAll('.radio-option input[type="radio"]'))
    : [];
const customDrinkToggle = document.querySelector("#custom-drink-toggle");
const customDrinkInput = document.querySelector("#custom-drink-input");
const saveDrinksButton = document.querySelector("#save-drinks");
const saveAttendanceButton = document.querySelector("#save-attendance");
const countdownElement = document.querySelector("#countdown");
const revealElements = Array.from(document.querySelectorAll(".reveal"));
const photoInput = document.querySelector("#photo-input");
const photoDropzone = document.querySelector("#photo-dropzone");
const photoFileStatus = document.querySelector("#photo-file-status");
const photoReadyNote = document.querySelector("#photo-ready-note");

let activeGuestRow = null;
let activeModalType = null;
let guestIndex = document.querySelectorAll(".guest-row").length;

function summarizeDrinks(values) {
    return values.length ? values.join(", ") : "Пока ничего не выбрано";
}

function openModal(modal, type) {
    activeModalType = type;
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
}

function closeModal(modal) {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    if (activeModalType && modal.id.includes(activeModalType)) {
        activeModalType = null;
    }
    activeGuestRow = null;
}

function openDrinkModal(row) {
    activeGuestRow = row;
    const hiddenInput = row.querySelector('input[name="guest_drinks"]');
    const selected = hiddenInput.value ? hiddenInput.value.split("|") : [];
    const selectedSet = new Set(selected);
    let customValue = "";

    drinkModalCheckboxes.forEach((checkbox) => {
        if (checkbox.value === "__custom__") {
            return;
        }
        checkbox.checked = selectedSet.has(checkbox.value);
    });

    selected.forEach((value) => {
        if (!window.DRINK_OPTIONS.includes(value)) {
            customValue = value;
        }
    });

    customDrinkToggle.checked = Boolean(customValue);
    customDrinkInput.value = customValue;
    customDrinkInput.disabled = !customValue;

    openModal(drinkModal, "drink");
}

function openAttendanceModal(row) {
    activeGuestRow = row;
    const hiddenInput = row.querySelector('input[name="guest_attendance"]');
    const selectedValue = hiddenInput.value;

    attendanceModalRadios.forEach((radio) => {
        radio.checked = radio.value === selectedValue;
    });

    openModal(attendanceModal, "attendance");
}

function saveSelectedDrinks() {
    if (!activeGuestRow) {
        return;
    }

    const selectedValues = drinkModalCheckboxes
        .filter((checkbox) => checkbox.checked && checkbox.value !== "__custom__")
        .map((checkbox) => checkbox.value);

    const customValue = customDrinkToggle.checked ? customDrinkInput.value.trim() : "";
    if (customValue) {
        selectedValues.push(customValue);
    }

    activeGuestRow.querySelector('input[name="guest_drinks"]').value = selectedValues.join("|");
    activeGuestRow.querySelector(".drink-summary").textContent = summarizeDrinks(selectedValues);
    closeModal(drinkModal);
}

function saveAttendance() {
    if (!activeGuestRow) {
        return;
    }

    const selectedRadio = attendanceModalRadios.find((radio) => radio.checked);
    const value = selectedRadio ? selectedRadio.value : "";

    activeGuestRow.querySelector('input[name="guest_attendance"]').value = value;
    activeGuestRow.querySelector(".attendance-summary").textContent = value || "Вариант пока не выбран";
    closeModal(attendanceModal);
}

function bindGuestRow(row) {
    row.querySelector(".drink-trigger").addEventListener("click", () => openDrinkModal(row));
    row.querySelector(".attendance-trigger").addEventListener("click", () => openAttendanceModal(row));
}

function addGuestRow() {
    const markup = template.innerHTML.replace(/__INDEX__/g, String(guestIndex));
    guestList.insertAdjacentHTML("beforeend", markup);
    const row = guestList.lastElementChild;
    bindGuestRow(row);
    guestIndex += 1;
}

function removeGuestRow() {
    if (guestList.children.length <= 1) {
        return;
    }

    guestList.lastElementChild.remove();
}

function updateCountdown() {
    if (!countdownElement) {
        return;
    }

    const targetDate = new Date(countdownElement.dataset.date);
    const diff = targetDate - new Date();

    if (Number.isNaN(targetDate.getTime()) || diff <= 0) {
        countdownElement.textContent = "Сегодня тот самый день.";
        return;
    }

    const days = Math.floor(diff / (1000 * 60 * 60 * 24));
    const hours = Math.floor((diff / (1000 * 60 * 60)) % 24);
    const minutes = Math.floor((diff / (1000 * 60)) % 60);
    const seconds = Math.floor((diff / 1000) % 60);

    countdownElement.textContent = `${days} дней, ${hours} часов, ${minutes} минут, ${seconds} секунд`;
}

function clearSuccessQueryParam() {
    const url = new URL(window.location.href);
    if (!url.searchParams.has("success")) {
        return;
    }

    url.searchParams.delete("success");
    const nextUrl = `${url.pathname}${url.search}${url.hash}`;
    window.history.replaceState({}, "", nextUrl || "/");
}

function initRevealAnimations() {
    if (!revealElements.length) {
        return;
    }

    revealElements.forEach((element) => {
        const delay = element.dataset.revealDelay || "0";
        element.style.setProperty("--reveal-delay", `${delay}ms`);
    });

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        revealElements.forEach((element) => element.classList.add("is-visible"));
        return;
    }

    document.body.classList.add("reveal-ready");

    const observer = new IntersectionObserver(
        (entries) => {
            entries.forEach((entry) => {
                if (!entry.isIntersecting) {
                    return;
                }

                entry.target.classList.add("is-visible");
                observer.unobserve(entry.target);
            });
        },
        {
            threshold: 0.16,
            rootMargin: "0px 0px -8% 0px",
        }
    );

    revealElements.forEach((element) => observer.observe(element));
}

function updatePhotoFileStatus(files) {
    if (!photoFileStatus) {
        return;
    }

    if (!files || !files.length) {
        photoFileStatus.textContent = "Файл пока не выбран";
        if (photoReadyNote) {
            photoReadyNote.textContent = "После выбора здесь появится сообщение, что фотографии готовы к отправке.";
            photoReadyNote.classList.remove("is-ready");
        }
        return;
    }

    if (files.length === 1) {
        photoFileStatus.textContent = files[0].name;
    } else {
        photoFileStatus.textContent = `Выбрано файлов: ${files.length}`;
    }

    if (photoReadyNote) {
        photoReadyNote.textContent = "Фотографии выбраны. Теперь можно нажать «Отправить фотографии».";
        photoReadyNote.classList.add("is-ready");
    }
}

function initPhotoUploadUi() {
    if (!photoInput || !photoDropzone) {
        return;
    }

    photoInput.addEventListener("change", () => {
        updatePhotoFileStatus(photoInput.files);
    });

    ["dragenter", "dragover"].forEach((eventName) => {
        photoDropzone.addEventListener(eventName, (event) => {
            event.preventDefault();
            photoDropzone.classList.add("is-dragover");
        });
    });

    ["dragleave", "dragend", "drop"].forEach((eventName) => {
        photoDropzone.addEventListener(eventName, (event) => {
            event.preventDefault();
            if (eventName === "drop" && event.dataTransfer?.files?.length) {
                photoInput.files = event.dataTransfer.files;
                updatePhotoFileStatus(photoInput.files);
            }
            photoDropzone.classList.remove("is-dragover");
        });
    });
}

document.querySelectorAll(".guest-row").forEach(bindGuestRow);

if (addGuestButton) {
    addGuestButton.addEventListener("click", addGuestRow);
}

if (removeGuestButton) {
    removeGuestButton.addEventListener("click", removeGuestRow);
}

if (saveDrinksButton) {
    saveDrinksButton.addEventListener("click", saveSelectedDrinks);
}

if (saveAttendanceButton) {
    saveAttendanceButton.addEventListener("click", saveAttendance);
}

if (customDrinkToggle && customDrinkInput) {
    customDrinkToggle.addEventListener("change", () => {
        customDrinkInput.disabled = !customDrinkToggle.checked;
        if (customDrinkToggle.checked) {
            customDrinkInput.focus();
        } else {
            customDrinkInput.value = "";
        }
    });
}

document.querySelectorAll("[data-close-modal]").forEach((button) => {
    button.addEventListener("click", () => {
        const modalType = button.getAttribute("data-close-modal");
        if (modalType === "drink" && drinkModal) {
            closeModal(drinkModal);
        }
        if (modalType === "attendance" && attendanceModal) {
            closeModal(attendanceModal);
        }
    });
});

document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") {
        return;
    }

    if (drinkModal?.classList.contains("is-open")) {
        closeModal(drinkModal);
    }

    if (attendanceModal?.classList.contains("is-open")) {
        closeModal(attendanceModal);
    }
});

clearSuccessQueryParam();
initRevealAnimations();
initPhotoUploadUi();
updateCountdown();
if (countdownElement) {
    setInterval(updateCountdown, 1000);
}
