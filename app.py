import io
import re
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import cv2
import numpy as np
import qrcode
import streamlit as st
from gtts import gTTS
from PIL import Image, ImageOps

APP_TZ = ZoneInfo("Asia/Kolkata")


def now_local() -> datetime:
    return datetime.now(APP_TZ)


def today_local() -> date:
    return now_local().date()


st.set_page_config(
    page_title="Medicine Reminder",
    page_icon="💊",
    layout="centered",
)

LANGUAGES = {
    "en": "English",
    "hi": "हिन्दी",
    "te": "తెలుగు",
}

REMINDER_MESSAGES = {
    "en": "It is time to take your medicine. Please take your medicine.",
    "hi": "आपकी दवा लेने का समय हो गया है। कृपया अपनी दवा लें।",
    "te": "మీ మందు తీసుకోవడానికి సమయం అయింది. దయచేసి మీ మందు తీసుకోండి.",
}

# Session state initialization
st.session_state.setdefault("medicines", {})
st.session_state.setdefault("last_medicine_id", None)
st.session_state.setdefault("due_reminders", [])
st.session_state.setdefault("notified_today", set())
st.session_state.setdefault("audio_cache", {})
st.session_state.setdefault("dose_log", {})


def get_audio_bytes(text: str, language_code: str) -> bytes:
    """Generates (and caches) MP3 bytes for the given text and language."""
    cache_key = f"{language_code}::{text}"
    if cache_key not in st.session_state.audio_cache:
        buf = io.BytesIO()
        gTTS(text=text, lang=language_code).write_to_fp(buf)
        st.session_state.audio_cache[cache_key] = buf.getvalue()
    return st.session_state.audio_cache[cache_key]


def decode_qr(image_file) -> str:
    """Decodes a QR code from an uploaded or camera image."""
    image = Image.open(image_file)
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((1600, 1600))

    frame = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    detector = cv2.QRCodeDetector()
    data, _, _ = detector.detectAndDecode(frame)
    return data or ""


def normalize_time(time_str: str) -> str:
    """Validates HH:MM (or H:MM) and returns standardized HH:MM."""
    parsed = datetime.strptime(time_str.strip(), "%H:%M")
    return parsed.strftime("%H:%M")


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", name.strip())
    return cleaned.strip("_") or "medicine"


def is_active_today(medicine: dict, today_str: str) -> bool:
    return medicine["start"] <= today_str <= medicine["end"]


st.title("💊 Medicine Reminder")
st.caption(
    "Scan a medicine QR label and hear the reviewed instructions "
    "in your selected language."
)

st.warning(
    "This is a demo app. It does not identify loose tablets or decide treatment. "
    "A caregiver must enter and review all medicine instructions."
)

# -------------------------
# Language selection
# -------------------------
st.header("🌐 Choose Languages")

col1, col2 = st.columns(2)

with col1:
    primary_language = st.selectbox(
        "Selected language — read 4 times",
        list(LANGUAGES.keys()),
        format_func=lambda code: LANGUAGES[code],
        index=0,
    )

with col2:
    other_languages = [code for code in LANGUAGES if code != primary_language]
    secondary_language = st.selectbox(
        "Other language — read 1 time",
        other_languages,
        format_func=lambda code: LANGUAGES[code],
        index=0,
    )

st.info(
    f"Voice order: **{LANGUAGES[primary_language]} 4 times**, "
    f"then **{LANGUAGES[secondary_language]} 1 time**."
)

# -------------------------
# Caregiver: add medicine
# -------------------------
st.header("🧑‍⚕️ Caregiver: Add Medicine")

with st.form("add_medicine_form", clear_on_submit=True):
    medicine_name = st.text_input(
        "Medicine name and strength",
        placeholder="Paracetamol 500 mg",
    )

    st.subheader("Reviewed instructions")
    st.caption(
        "Enter the medicine purpose, prescribed dose, and instructions "
        "in all three languages."
    )

    english_text = st.text_area(
        "English instructions",
        placeholder="Used for fever and pain. Take 1 tablet after food.",
    )

    hindi_text = st.text_area(
        "हिन्दी निर्देश",
        placeholder="बुखार और दर्द के लिए। खाने के बाद 1 गोली लें।",
    )

    telugu_text = st.text_area(
        "తెలుగు సూచనలు",
        placeholder="జ్వరం మరియు నొప్పికి. భోజనం తర్వాత 1 టాబ్లెట్ తీసుకోండి.",
    )

    reminder_times_text = st.text_input(
        "Reminder times (24-hour, comma separated)",
        placeholder="07:30, 18:50, 20:20",
    )

    d_col1, d_col2 = st.columns(2)
    with d_col1:
        start_date = st.date_input("Start date", value=today_local())
    with d_col2:
        end_date = st.date_input("End date", value=today_local())

    confirmed = st.checkbox(
        "I have checked the medicine, purpose, dose, timing, "
        "and all three language versions."
    )

    submitted = st.form_submit_button("Save medicine")

if submitted:
    try:
        raw_times = [t.strip() for t in reminder_times_text.split(",") if t.strip()]

        if not medicine_name.strip():
            raise ValueError("Enter the medicine name.")
        if not english_text.strip():
            raise ValueError("Enter English instructions.")
        if not hindi_text.strip():
            raise ValueError("Enter Hindi instructions.")
        if not telugu_text.strip():
            raise ValueError("Enter Telugu instructions.")
        if not raw_times:
            raise ValueError("Enter at least one reminder time.")
        if not confirmed:
            raise ValueError("Please confirm that all details were reviewed.")
        if end_date < start_date:
            raise ValueError("End date cannot be before start date.")

        reminder_times = sorted({normalize_time(t) for t in raw_times})
        medicine_id = str(uuid.uuid4())

        st.session_state.medicines[medicine_id] = {
            "name": medicine_name.strip(),
            "messages": {
                "en": english_text.strip(),
                "hi": hindi_text.strip(),
                "te": telugu_text.strip(),
            },
            "times": reminder_times,
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
        }
        st.session_state.last_medicine_id = medicine_id

        st.success(
            f"Medicine saved with {len(reminder_times)} reminders: "
            + ", ".join(reminder_times)
        )

    except ValueError as error:
        st.error(str(error))

# Show QR label for latest medicine
latest_id = st.session_state.last_medicine_id
if latest_id and latest_id in st.session_state.medicines:
    medicine = st.session_state.medicines[latest_id]

    st.subheader(f"QR label: {medicine['name']}")
    st.caption(
        "Download this QR label, print it, and attach it to the medicine packet. "
        "Do not cover the original medicine label."
    )

    qr_image = qrcode.make(f"MEDREM:{latest_id}")
    qr_buffer = io.BytesIO()
    qr_image.save(qr_buffer, format="PNG")
    qr_bytes = qr_buffer.getvalue()

    st.image(qr_bytes, width=220)

    st.download_button(
        label="Download QR label",
        data=qr_bytes,
        file_name=f"{safe_filename(medicine['name'])}_qr_label.png",
        mime="image/png",
    )

# -------------------------
# Elder: scan medicine
# -------------------------
st.header("📷 Scan Medicine")
st.caption("Take a clear photo of the QR label attached to the medicine packet.")

camera_photo = st.camera_input(
    "Scan medicine QR label",
    help="Use good lighting and keep the QR label inside the camera frame.",
)

uploaded_photo = st.file_uploader(
    "Or upload a QR label photo",
    type=["png", "jpg", "jpeg"],
)

photo = camera_photo or uploaded_photo

if photo:
    qr_data = decode_qr(photo)

    if not qr_data:
        st.warning("No QR code detected. Try again with better lighting and focus.")
    elif not qr_data.startswith("MEDREM:"):
        st.error("Not a valid medicine QR label.")
    else:
        medicine_id = qr_data.removeprefix("MEDREM:").strip()
        medicine = st.session_state.medicines.get(medicine_id)

        if not medicine:
            st.error("This medicine is not registered in this session.")
        elif not is_active_today(medicine, today_local().isoformat()):
            st.error(
                "This medicine schedule is not active today. "
                "Please confirm with your caregiver."
            )
        else:
            st.success(f"Medicine found: {medicine['name']}")
            st.subheader(medicine["name"])

            st.markdown(
                f"**Selected language ({LANGUAGES[primary_language]}):**\n\n"
                f"{medicine['messages'][primary_language]}"
            )
            st.markdown(
                f"**Other language ({LANGUAGES[secondary_language]}):**\n\n"
                f"{medicine['messages'][secondary_language]}"
            )

            if st.button(
                f"🔊 Play 4 times in {LANGUAGES[primary_language]} "
                f"+ 1 time in {LANGUAGES[secondary_language]}"
            ):
                with st.spinner("Preparing voice playback..."):
                    selected_bytes = get_audio_bytes(
                        medicine["messages"][primary_language],
                        primary_language,
                    )
                    other_bytes = get_audio_bytes(
                        medicine["messages"][secondary_language],
                        secondary_language,
                    )

                st.subheader("Voice playback")

                for count in range(1, 5):
                    st.write(
                        f"**{LANGUAGES[primary_language]} — reading {count} of 4**"
                    )
                    st.audio(
                        io.BytesIO(selected_bytes),
                        format="audio/mp3",
                        start_time=0,
                        autoplay=(count == 1),
                    )

                st.write(f"**{LANGUAGES[secondary_language]} — reading 1 of 1**")
                st.audio(
                    io.BytesIO(other_bytes),
                    format="audio/mp3",
                    start_time=0,
                )

                st.success(
                    "Completed 4 readings in the selected language "
                    "and 1 reading in the other language."
                )

# -------------------------
# Scheduled reminders
# -------------------------
st.header("⏰ Scheduled Voice Reminders")
st.caption(
    "Reminders trigger when the page is checked/refreshed at a scheduled HH:MM time. "
    "Keep the device awake and allow audio autoplay."
)

today_str = today_local().isoformat()
current_time = now_local().strftime("%H:%M")

for medicine_id, medicine in st.session_state.medicines.items():
    if not is_active_today(medicine, today_str):
        continue

    for reminder_time in medicine["times"]:
        reminder_key = f"{medicine_id}_{today_str}_{reminder_time}"
        if (
            current_time == reminder_time
            and reminder_key not in st.session_state.notified_today
        ):
            st.session_state.notified_today.add(reminder_key)
            st.session_state.due_reminders.append({
                "medicine_id": medicine_id,
                "name": medicine["name"],
                "time": reminder_time,
                "message": REMINDER_MESSAGES[primary_language],
                "lang": primary_language,
            })

if st.session_state.due_reminders:
    st.error("🔔 Medicine reminder!")

    for index, reminder in enumerate(st.session_state.due_reminders):
        with st.container(border=True):
            st.subheader(reminder["name"])
            st.write(f"Reminder time: **{reminder['time']}**")
            st.write(reminder["message"])

            if st.button(
                f"🔊 Play reminder in {LANGUAGES[primary_language]}",
                key=f"play_reminder_{index}",
            ):
                reminder_bytes = get_audio_bytes(
                    REMINDER_MESSAGES[primary_language],
                    primary_language,
                )
                st.audio(
                    io.BytesIO(reminder_bytes),
                    format="audio/mp3",
                    start_time=0,
                    autoplay=True,
                )

# -------------------------
# Today's schedule
# -------------------------
st.header("📅 Today's Schedule")

today_str = today_local().isoformat()
today_medicines = [
    (med_id, med)
    for med_id, med in st.session_state.medicines.items()
    if is_active_today(med, today_str)
]

if not today_medicines:
    st.info("No medicines are scheduled today.")
else:
    for medicine_id, medicine in today_medicines:
        log_key = f"{today_str}_{medicine_id}"
        current_status = st.session_state.dose_log.get(log_key)

        with st.container(border=True):
            st.subheader(medicine["name"])
            st.write("Reminder times: **" + ", ".join(medicine["times"]) + "**")
            st.write(medicine["messages"][primary_language])

            if current_status:
                st.caption(f"Today's status: **{current_status}**")

            col1, col2 = st.columns(2)
            if col1.button("✅ Taken", key=f"taken_{medicine_id}"):
                st.session_state.dose_log[log_key] = "Taken"
                st.success(f"{medicine['name']} marked as taken.")

            if col2.button("❌ Skipped", key=f"skipped_{medicine_id}"):
                st.session_state.dose_log[log_key] = "Skipped"
                st.warning(
                    f"{medicine['name']} marked as skipped. "
                    "Please follow your caregiver's advice."
                )

st.divider()
st.caption(
    "This app provides reminders and voice instructions only. "
    "It does not replace advice from a doctor or pharmacist."
)