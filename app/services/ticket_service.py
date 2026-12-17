from __future__ import annotations
import io
import secrets
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

_FONT_DIR = Path(r"C:\Windows\Fonts")
_LABEL = (140, 145, 150)
_INK = (18, 18, 18)
_LINE = (210, 214, 218)
_BG = (15, 61, 46)


def make_ticket_code(order_id: int, passenger_no: int = 1) -> str:
    stamp = datetime.now().strftime("%y%m%d")
    return (
        f"RM-{order_id}-{stamp}-P{passenger_no}-"
        f"{secrets.token_hex(2).upper()}"
    )


def build_ticket_payload(
    *,
    ticket_code: str,
    order_id: int,
    train_number: str,
    departure: str,
    destination: str,
    travel_date: str,
    departure_time: str,
    seats: list[int],
    passengers: int,
) -> str:
    seats_text = ", ".join(str(seat) for seat in seats)
    return (
        f"RailMind|{ticket_code}|order:{order_id}|"
        f"{train_number}|{departure}->{destination}|"
        f"{travel_date}|{departure_time}|seats:{seats_text}|"
        f"pax:{passengers}"
    )


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = (
        ("segoeuib.ttf", "arialbd.ttf", "calibrib.ttf")
        if bold
        else ("segoeui.ttf", "arial.ttf", "calibri.ttf")
    )

    for name in names:
        path = _FONT_DIR / name

        if path.exists():
            return ImageFont.truetype(str(path), size)

    return ImageFont.load_default()


def render_ticket_qr(payload: str) -> bytes:
    import qrcode
    image = qrcode.make(payload)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _draw_train_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int) -> None:
    body = [cx - 14, cy - 8, cx + 14, cy + 7]
    draw.rounded_rectangle(body, radius=4, fill=_INK)
    draw.rectangle([cx - 10, cy - 4, cx - 2, cy + 2], fill=(255, 255, 255))
    draw.rectangle([cx + 2, cy - 4, cx + 10, cy + 2], fill=(255, 255, 255))
    draw.ellipse([cx - 10, cy + 5, cx - 4, cy + 11], fill=_INK)
    draw.ellipse([cx + 4, cy + 5, cx + 10, cy + 11], fill=_INK)
    draw.polygon(
        [(cx + 14, cy - 4), (cx + 20, cy - 1), (cx + 14, cy + 3)],
        fill=_INK,
    )


def _make_qr_image(payload: str, size: int) -> Image.Image:
    import qrcode
    qr = qrcode.QRCode(version=None, box_size=8, border=1)
    qr.add_data(payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    return qr_img.resize((size, size), Image.Resampling.NEAREST)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    cleaned = " ".join((text or "").split()) or "Пасажир"
    words = cleaned.split(" ")
    lines: list[str] = []
    current = ""

    for word in words:
        candidate = word if not current else f"{current} {word}"
        box = draw.textbbox((0, 0), candidate, font=font)

        if box[2] - box[0] <= max_width:
            current = candidate
            continue

        if current:
            lines.append(current)

        piece = word

        while piece:
            cut = len(piece)

            while cut > 1:
                box = draw.textbbox((0, 0), piece[:cut], font=font)

                if box[2] - box[0] <= max_width:
                    break

                cut -= 1

            lines.append(piece[:cut])
            piece = piece[cut:]

        current = ""

    if current:
        lines.append(current)

    return lines or [cleaned]


def render_boarding_pass(
    *,
    full_name: str,
    train_number: str,
    departure: str,
    destination: str,
    travel_date: str,
    departure_time: str,
    arrival_time: str,
    duration: str,
    car_type: str,
    seat: int,
    ticket_code: str,
    payload: str,
) -> bytes:
    width, height = 720, 1040
    card_x0, card_y0 = 36, 36
    card_x1, card_y1 = width - 36, height - 36
    image = Image.new("RGB", (width, height), _BG)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        [card_x0, card_y0, card_x1, card_y1],
        radius=30,
        fill=(255, 255, 255),
    )
    font_label = _load_font(22)
    font_name = _load_font(36, bold=True)
    font_time = _load_font(44, bold=True)
    font_duration = _load_font(22)
    font_city = _load_font(34, bold=True)
    font_station = _load_font(20)
    font_code = _load_font(34, bold=True)
    font_meta = _load_font(30, bold=True)
    font_date = _load_font(20)
    left = card_x0 + 48
    right = card_x1 - 48
    y = card_y0 + 48
    draw.text((left, y), "Пасажир", fill=_LABEL, font=font_label)
    y += 34
    name_lines = _wrap_text(draw, full_name or "Пасажир", font_name, right - left)

    for line in name_lines:
        draw.text((left, y), line, fill=_INK, font=font_name)
        y += 44

    y += 18
    dep_time = departure_time or "--:--"
    arr_time = arrival_time or "--:--"
    dur = duration or ""
    draw.text((left, y), dep_time, fill=_INK, font=font_time)
    arr_box = draw.textbbox((0, 0), arr_time, font=font_time)
    arr_w = arr_box[2] - arr_box[0]
    draw.text((right - arr_w, y), arr_time, fill=_INK, font=font_time)
    dur_box = draw.textbbox((0, 0), dur, font=font_duration)
    dur_w = dur_box[2] - dur_box[0]
    mid_x = (left + right) // 2
    draw.text((mid_x - dur_w // 2, y + 10), dur, fill=_LABEL, font=font_duration)
    y += 70
    line_y = y + 8
    draw.line([(left + 8, line_y), (right - 8, line_y)], fill=_LINE, width=4)
    draw.ellipse([left, line_y - 8, left + 16, line_y + 8], fill=_INK)
    draw.ellipse(
        [right - 16, line_y - 8, right, line_y + 8],
        outline=_INK,
        width=4,
    )
    _draw_train_icon(draw, mid_x, line_y - 2)
    y += 36
    draw.text((left, y), departure, fill=_INK, font=font_city)
    dest_box = draw.textbbox((0, 0), destination, font=font_city)
    dest_w = dest_box[2] - dest_box[0]
    draw.text((right - dest_w, y), destination, fill=_INK, font=font_city)
    y += 42
    station_left = f"Вокзал · {travel_date}"
    draw.text((left, y), station_left, fill=_LABEL, font=font_station)
    station_right = "Вокзал прибуття"
    right_box = draw.textbbox((0, 0), station_right, font=font_station)
    draw.text(
        (right - (right_box[2] - right_box[0]), y),
        station_right,
        fill=_LABEL,
        font=font_station,
    )
    y += 56
    draw.text((left, y), "Код квитка", fill=_LABEL, font=font_label)
    y += 34
    draw.text((left, y), ticket_code, fill=_INK, font=font_code)
    y += 64
    col_w = (right - left) // 3
    columns = (
        ("Вагон", (car_type or "—").capitalize()),
        ("Потяг", train_number or "—"),
        ("Місце", str(seat)),
    )

    for index, (label, value) in enumerate(columns):
        x = left + index * col_w
        draw.text((x, y), label, fill=_LABEL, font=font_label)
        draw.text((x, y + 34), value, fill=_INK, font=font_meta)

    dash_y = card_y1 - 250

    for x in range(left, right, 14):
        draw.line([(x, dash_y), (min(x + 8, right), dash_y)], fill=_LINE, width=3)

    qr_size = 168
    qr_img = _make_qr_image(payload, qr_size)
    qr_x = (width - qr_size) // 2
    qr_y = dash_y + 36
    image.paste(qr_img, (qr_x, qr_y))
    caption = "Покажіть QR при посадці"
    cap_box = draw.textbbox((0, 0), caption, font=font_date)
    cap_w = cap_box[2] - cap_box[0]
    draw.text(
        ((width - cap_w) // 2, qr_y + qr_size + 12),
        caption,
        fill=_LABEL,
        font=font_date,
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
