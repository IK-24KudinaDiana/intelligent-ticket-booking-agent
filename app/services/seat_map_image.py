from __future__ import annotations
import io
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from app.services.seat_service import held_seats, occupied_seats

_FONT_DIR = Path(r"C:\Windows\Fonts")
_BG = (248, 249, 251)
_OUTLINE = (214, 218, 224)
_AISLE = (232, 235, 239)
_VESTIBULE = (226, 229, 234)
_HATCH = (255, 255, 255)
_AVAILABLE = (124, 255, 77)
_OCCUPIED = (214, 218, 224)
_BOOKED = (196, 58, 72)
_SELECTED = (20, 20, 20)
_INK = (18, 18, 18)
_MUTED = (130, 136, 144)


def _load_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    names = (
        ("segoeuib.ttf", "arialbd.ttf")
        if bold
        else ("segoeui.ttf", "arial.ttf")
    )

    for name in names:
        path = _FONT_DIR / name

        if path.exists():
            return ImageFont.truetype(str(path), size)

    return ImageFont.load_default()


def _draw_hatch(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    step: int = 7,
) -> None:
    x0, y0, x1, y1 = box

    for offset in range(-(y1 - y0), x1 - x0 + (y1 - y0), step):
        start_x = x0 + max(offset, 0)
        start_y = y0 + max(-offset, 0)
        end_x = x0 + min(offset + (y1 - y0), x1 - x0)
        end_y = y0 + min(y1 - y0, x1 - x0 - offset)

        if start_x >= x1 or start_y >= y1:
            continue

        draw.line([(start_x, start_y), (end_x, end_y)], fill=_HATCH, width=2)


def _draw_seat(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    number: int,
    available: bool,
    selected: bool,
    booked: bool,
    font: ImageFont.ImageFont,
) -> None:
    x0, y0, x1, y1 = box

    if selected:
        fill = _SELECTED
        text_fill = (255, 255, 255)
        show_number = True
    elif booked:
        fill = _BOOKED
        text_fill = (255, 255, 255)
        show_number = True
    elif available:
        fill = _AVAILABLE
        text_fill = _INK
        show_number = True
    else:
        fill = _OCCUPIED
        text_fill = _INK
        show_number = False

    draw.rounded_rectangle(box, radius=10, fill=fill)
    backrest = (255, 255, 255) if (selected or booked or available) else (236, 238, 241)
    draw.rounded_rectangle(
        [x0 + 4, y0 + 8, x0 + 9, y1 - 8],
        radius=3,
        fill=backrest,
    )

    if not available and not selected and not booked:
        _draw_hatch(draw, (x0 + 6, y0 + 6, x1 - 6, y1 - 6))
        return

    if show_number:
        label = str(number)
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(
            ((x0 + x1 - tw) // 2 + 2, (y0 + y1 - th) // 2 - 1),
            label,
            fill=text_fill,
            font=font,
        )


def render_seat_map_image(
    train_number: str,
    car_type: str = "купе",
    *,
    selected: list[int] | None = None,
    suggested: list[int] | None = None,
    extra_occupied: set[int] | None = None,
) -> bytes:
    selected_set = set(selected or []) | set(suggested or [])
    booked_set = held_seats(train_number, car_type) - selected_set
    occupied = occupied_seats(train_number, car_type) | (extra_occupied or set())
    width, height = 980, 420
    image = Image.new("RGB", (width, height), _BG)
    draw = ImageDraw.Draw(image)
    car = (28, 36, width - 28, height - 70)
    draw.rounded_rectangle(car, radius=46, outline=_OUTLINE, width=10)
    vestibule = (42, 54, 150, height - 88)
    draw.rounded_rectangle(vestibule, radius=28, fill=_VESTIBULE)
    _draw_hatch(draw, (56, 68, 136, height - 102), step=8)
    aisle_top = height - 128
    draw.rounded_rectangle(
        [168, aisle_top, width - 56, height - 88],
        radius=16,
        fill=_AISLE,
    )
    font_seat = _load_font(22, bold=True)
    font_legend = _load_font(18)
    font_title = _load_font(20, bold=True)
    seat_size = 58
    gap_x = 14
    gap_y = 16
    bay_gap = 28
    bays = 4
    seats_per_bay = 4
    content_left = 178
    content_top = 64

    for bay in range(bays):
        bay_left = content_left + bay * (2 * seat_size + gap_x + bay_gap)
        bay_box = (
            bay_left - 12,
            content_top - 12,
            bay_left + 2 * seat_size + gap_x + 12,
            aisle_top - 18,
        )
        draw.rounded_rectangle(bay_box, radius=18, outline=_OUTLINE, width=2)

        for index in range(seats_per_bay):
            number = bay * seats_per_bay + index + 1
            col = index % 2
            row = index // 2
            x0 = bay_left + col * (seat_size + gap_x)
            y0 = content_top + row * (seat_size + gap_y)
            box = (x0, y0, x0 + seat_size, y0 + seat_size)
            is_selected = number in selected_set
            _draw_seat(
                draw,
                box,
                number=number,
                available=number not in occupied,
                selected=is_selected,
                booked=number in booked_set,
                font=font_seat,
            )

    legend_y = height - 48
    items = [
        (_AVAILABLE, "Вільне", False),
        (_BOOKED, "Бронь", False),
        (_OCCUPIED, "Зайняте", True),
        (_SELECTED, "Обране", False),
    ]
    x = 36

    for color, label, hatched in items:
        draw.rounded_rectangle([x, legend_y, x + 22, legend_y + 22], radius=6, fill=color)

        if hatched:
            _draw_hatch(draw, (x + 3, legend_y + 3, x + 19, legend_y + 19), step=5)

        draw.text((x + 30, legend_y + 1), label, fill=_MUTED, font=font_legend)
        text_width = draw.textbbox((0, 0), label, font=font_legend)[2]
        x += 30 + text_width + 24

    title = f"Вагон «{car_type}» · потяг {train_number}"
    draw.text((width - 360, legend_y + 1), title, fill=_MUTED, font=font_title)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
