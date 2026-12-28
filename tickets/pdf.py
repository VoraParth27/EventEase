"""Draws tickets as a PDF, one A4 page per ticket.

The bundled Noto fonts and HarfBuzz shaping let Gujarati and Hindi text print
correctly. Characters outside Latin, Gujarati and Devanagari are left blank.
"""
from io import BytesIO
from pathlib import Path

from django.utils import formats, timezone
from fpdf import FPDF

from .qr import qr_png

FONT_DIR = Path(__file__).resolve().parent / "fonts"
FONTS = {
    "noto": "NotoSans",
    "gujarati": "NotoSansGujarati",
    "devanagari": "NotoSansDevanagari",
}
NAVY = (23, 27, 59)
INDIGO = (99, 91, 219)
TEXT = (32, 36, 58)
MUTED = (100, 116, 139)
BORDER = (229, 231, 240)
AMBER_FILL = (254, 243, 220)
AMBER_TEXT = (138, 90, 0)


class TicketPDF(FPDF):
    def _render_styled_text_line(self, *args, **kwargs):
        # Works around a fpdf2 2.9.0 bug: a font chosen inside a saved graphics state is
        # still treated as current after the state is restored, so the next line's first
        # words are lost. Making every line choose its font again avoids that.
        self.current_font_is_set_on_page = False
        return super()._render_styled_text_line(*args, **kwargs)


def _new_document() -> FPDF:
    pdf = TicketPDF(format="A4")
    for family, filename in FONTS.items():
        pdf.add_font(family, "", FONT_DIR / f"{filename}-Regular.ttf")
        pdf.add_font(family, "B", FONT_DIR / f"{filename}-Bold.ttf")
    # NotoSans has had its Devanagari letters removed (see fonts/OFL.txt). If it drew
    # them, fpdf2 would shape "and हिन्दी" as one Latin run and misplace the vowels.
    pdf.set_fallback_fonts(["devanagari", "gujarati"], exact_match=False)
    pdf.set_text_shaping(True)
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=18)
    pdf.set_creator("EventEase")
    return pdf


def _when(value) -> str:
    return formats.date_format(timezone.localtime(value), "D, j M Y, g:i A")


def _line(pdf: FPDF, text: str, size=11, style="", colour=TEXT, align="L", gap=0.0, width=0):
    pdf.set_font("noto", style, size)
    pdf.set_text_color(*colour)
    pdf.multi_cell(width, size * 0.5, text, align=align, new_x="LEFT", new_y="NEXT")
    if gap:
        pdf.ln(gap)


def _fields(pdf: FPDF, *pairs):
    """One or two labelled values side by side."""
    top, lowest = pdf.get_y(), pdf.get_y()
    width = pdf.epw / len(pairs)
    for column, (label, value) in enumerate(pairs):
        pdf.set_xy(pdf.l_margin + column * width, top)
        _line(pdf, label.upper(), size=8, style="B", colour=MUTED, width=width - 4)
        _line(pdf, value, size=10.5, width=width - 4)
        lowest = max(lowest, pdf.get_y())
    pdf.set_xy(pdf.l_margin, lowest + 3)


def _page(pdf: FPDF, ticket, position: int, count: int):
    registration = ticket.registration
    event = registration.event
    visitor = registration.visitor
    pdf.add_page()

    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, pdf.w, 28, style="F")
    pdf.set_y(9.5)
    _line(pdf, "EventEase", size=18, style="B", colour=(255, 255, 255))
    pdf.set_y(36)

    _line(pdf, f"TICKET {position} OF {count}", size=9, style="B", colour=INDIGO, gap=1)
    _line(pdf, event.title, size=18, style="B", gap=4)

    if ticket.is_unpaid:
        pdf.set_fill_color(*AMBER_FILL)
        pdf.set_text_color(*AMBER_TEXT)
        pdf.set_font("noto", "B", 11)
        pdf.multi_cell(
            0, 9, "UNPAID: reserved only. No payment has been received.",
            fill=True, align="C", new_x="LMARGIN", new_y="NEXT",
        )
        pdf.ln(4)

    # The code comes before the details, so long names never push it off the page.
    size = 58
    pdf.image(BytesIO(qr_png(ticket.qr_payload)), x=(pdf.w - size) / 2, w=size, h=size)
    _line(pdf, ticket.ticket_number, size=14, style="B", align="C", gap=1)
    _line(
        pdf, "Show this code at the entrance. One entry per ticket.",
        size=9, colour=MUTED, align="C", gap=3,
    )
    pdf.set_draw_color(*BORDER)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(4)

    if event.event_type == "online":
        where = "Online"
    else:
        where = f"{event.venue.name}, {event.venue.address}, {event.venue.city}"
    _fields(pdf, ("Starts", _when(event.start_date)), ("Ends", _when(event.end_date)))
    _fields(pdf, ("Where", where))
    _fields(
        pdf,
        ("Organizer", event.organizer.organization_name),
        ("Booked by", f"{visitor.get_full_name() or visitor.username}\n{visitor.email}"),
    )
    # A saved file cannot change if the booking is cancelled afterwards.
    _fields(
        pdf,
        ("Booking reference", registration.registration_number),
        ("Status when downloaded", ticket.state[0]),
    )


def render(tickets) -> bytes:
    """A PDF of the given tickets of one booking."""
    pdf = _new_document()
    registration = tickets[0].registration
    pdf.set_title(f"EventEase tickets {registration.registration_number}")
    # "Ticket 2 of 3" stays the same whether one ticket or all are downloaded.
    numbering = list(registration.tickets.values_list("pk", flat=True))
    for ticket in tickets:
        _page(pdf, ticket, numbering.index(ticket.pk) + 1, len(numbering))
    return bytes(pdf.output())
