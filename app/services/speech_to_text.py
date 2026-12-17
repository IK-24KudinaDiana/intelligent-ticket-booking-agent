from __future__ import annotations
import json
import logging
import mimetypes
import os
import uuid
import urllib.error
import urllib.request
from dataclasses import dataclass

logger = logging.getLogger(__name__)
GROQ_TRANSCRIPTIONS_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_WHISPER_MODEL = "whisper-large-v3-turbo"
REQUEST_TIMEOUT_SEC = 60
USER_AGENT = "RailMindAI/1.0 (+telegram-bot; whisper)"


@dataclass
class TranscriptionResult:
    text: str | None
    message: str


def transcribe_ukrainian(audio: bytes, mime: str = "") -> TranscriptionResult:
    if not audio:
        return TranscriptionResult(
            text=None,
            message=(
                "Голосове повідомлення порожнє, надішліть його ще раз "
                "або напишіть запит текстом."
            ),
        )

    demo_text = os.getenv("VOICE_STUB_TEXT", "").strip()

    if demo_text:
        return TranscriptionResult(text=demo_text, message="")

    try:
        decoded = audio.decode("utf-8").strip()
    except UnicodeDecodeError:
        decoded = ""

    if decoded and all(ord(char) >= 32 or char in "\n\t" for char in decoded):
        return TranscriptionResult(text=decoded, message="")

    api_key = (os.getenv("GROQ_API_KEY") or "").strip()

    if not api_key:
        return TranscriptionResult(
            text=None,
            message=(
                "Голос ще не підключено: додайте GROQ_API_KEY у файл .env "
                "і перезапустіть бота. Або напишіть запит текстом."
            ),
        )

    try:
        text = _transcribe_with_groq(
            audio,
            mime=mime or "audio/ogg",
            api_key=api_key,
        )
    except Exception as error:
        logger.exception("Помилка Groq Whisper: %s", error)
        return TranscriptionResult(
            text=None,
            message=(
                "Не вдалося розпізнати голос. Спробуйте ще раз "
                "або напишіть текстом."
            ),
        )

    cleaned = (text or "").strip()

    if not cleaned:
        return TranscriptionResult(
            text=None,
            message="Не розпізнав мову в повідомленні. Спробуйте сказати чіткіше.",
        )

    return TranscriptionResult(text=cleaned, message="")


def _guess_filename(mime: str) -> str:
    mime = (mime or "").split(";")[0].strip().lower() or "audio/ogg"
    extension = mimetypes.guess_extension(mime) or ".ogg"

    if extension == ".oga":
        extension = ".ogg"

    return f"voice{extension}"


def _multipart_body(
    fields: list[tuple[str, str]],
    file_field: str,
    filename: str,
    content_type: str,
    file_bytes: bytes,
    boundary: str,
) -> bytes:
    chunks: list[bytes] = []

    for name, value in fields:
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n'
                f"\r\n"
                f"{value}\r\n"
            ).encode("utf-8")
        )

    chunks.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; '
            f'filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n"
            f"\r\n"
        ).encode("utf-8")
    )
    chunks.append(file_bytes)
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks)


def _transcribe_with_groq(audio: bytes, mime: str, api_key: str) -> str:
    model = (
        os.getenv("GROQ_WHISPER_MODEL") or DEFAULT_WHISPER_MODEL
    ).strip() or DEFAULT_WHISPER_MODEL
    filename = _guess_filename(mime)
    content_type = (mime or "audio/ogg").split(";")[0].strip() or "audio/ogg"
    boundary = f"----RailMind{uuid.uuid4().hex}"
    body = _multipart_body(
        fields=[
            ("model", model),
            ("language", "uk"),
            ("response_format", "json"),
        ],
        file_field="file",
        filename=filename,
        content_type=content_type,
        file_bytes=audio,
        boundary=boundary,
    )
    request = urllib.request.Request(
        GROQ_TRANSCRIPTIONS_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    import time
    import re
    last_error: Exception | None = None

    for attempt in range(4):
        try:
            with urllib.request.urlopen(
                request, timeout=REQUEST_TIMEOUT_SEC
            ) as response:
                raw = response.read().decode("utf-8")

            data = json.loads(raw)
            return str(data.get("text") or "")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            logger.error("Groq Whisper HTTP %s: %s", error.code, detail[:500])
            last_error = error

            if error.code != 429 or attempt >= 3:
                raise

            match = re.search(
                r"try again in (?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?",
                detail,
                flags=re.I,
            )

            if match and any(match.groups()):
                hours = int(match.group(1) or 0)
                mins = int(match.group(2) or 0)
                secs = int(match.group(3) or 0)
                wait_sec = hours * 3600 + mins * 60 + secs + 2.0
            else:
                wait_sec = 8.0

            wait_sec = min(wait_sec, 90.0)
            logger.warning("Groq 429, sleep %.1fs then retry…", wait_sec)
            time.sleep(wait_sec)

    if last_error:
        raise last_error

    return ""
