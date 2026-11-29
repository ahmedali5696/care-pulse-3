"""Private paginated record PDF with literal text and bundled Arabic typeface."""

import json
import re
import unicodedata
from collections.abc import Iterator
from io import BytesIO
from itertools import groupby
from pathlib import Path
from threading import Lock

from bidi import algorithm as bidi
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import ShapedStr, TTFont, shapeStr
from reportlab.pdfgen.canvas import Canvas

from carepulse.files.export_csv import (
    RECORD_DICTIONARY,
    field_text,
    record_metadata,
    record_sections,
)
from carepulse.identity.contracts import ContractError

_FONT = "CarePulseExportAmiri"
_FONT_PATH = Path(__file__).with_name("fonts") / "Amiri-Regular.ttf"
# ReportLab's registered font and HarfBuzz glyph maps are mutable.
_RENDER_LOCK = Lock()
_SIZE = 12
_LEADING = 18
_MARGIN = 44
_WIDTH, _HEIGHT = A4
_BODY_WIDTH = _WIDTH - 2 * _MARGIN
_BOTTOM = 54
_LTR_TOKEN = re.compile(
    r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
    r"|[+\-\u2212]?\d+(?:[.,:/\-\u066b\u066c]\d+)*"
    r"(?:[T ]\d+:\d+(?::\d+)?(?:\.\d+)?(?:Z|[+-]\d+(?::\d+)?)?)?"
)


def _visible_text(content: str) -> str:
    glyphs = pdfmetrics.getFont(_FONT).face.charToGlyph
    # Visible codepoints preserve unsupported glyphs and prevent hidden bidi overrides.
    return "".join(
        char
        if char == "\n"
        or (unicodedata.category(char) not in {"Cc", "Cf"} and glyphs.get(ord(char)))
        else f"[U+{ord(char):04X}]"
        for char in content
    )


def _bidi_characters(line: str, base_level: int) -> list[dict]:
    storage = bidi.get_empty_storage()
    storage["base_level"] = base_level
    storage["base_dir"] = ("L", "R")[base_level]
    # Trusted numeric runs keep date components, signs and mixed digits in source order.
    protected = _LTR_TOKEN.sub(lambda match: "\u202d" + match[0] + "\u202c", line)
    bidi.get_embedding_levels(protected, storage)
    bidi.explicit_embed_and_overrides(storage)
    bidi.resolve_weak_types(storage)
    bidi.resolve_neutral_types(storage, False)
    bidi.resolve_implicit_levels(storage, False)
    bidi.reorder_resolved_levels(storage, False)
    return storage["chars"]


def _visual_runs(line: str, base_level: int) -> tuple[str, ...]:
    if not line:
        return ()
    runs = []
    for level, chars in groupby(
        _bidi_characters(line, base_level), key=lambda ch: ch["level"]
    ):
        visual = "".join(ch["ch"] for ch in chars)
        if level % 2 and any(
            unicodedata.bidirectional(ch) in {"R", "AL"} for ch in visual
        ):
            # HarfBuzz takes logical RTL input and emits contextual glyphs in visual order.
            runs.append(shapeStr(visual[::-1], _FONT, _SIZE, force=True))
        elif level % 2:
            runs.append("".join(bidi.MIRRORED.get(ch, ch) for ch in visual))
        else:
            runs.append(visual)
    return tuple(runs)


def _run_width(run: str) -> float:
    if isinstance(run, ShapedStr):
        return sum(glyph.x_advance for glyph in run.__shapeData__) * _SIZE / 1000
    return pdfmetrics.stringWidth(run, _FONT, _SIZE)


def _line_width(runs: tuple[str, ...]) -> float:
    return sum(_run_width(run) for run in runs)


def _fits(line: str, base_level: int) -> bool:
    return _line_width(_visual_runs(line, base_level)) <= _BODY_WIDTH


def _split_token(token: str, base_level: int) -> Iterator[str]:
    # Keep combining marks with their preceding character at forced word breaks.
    chunk = ""
    for char in token:
        if (
            chunk
            and not unicodedata.combining(char)
            and not _fits(chunk + char, base_level)
        ):
            yield chunk
            chunk = ""
        chunk += char
    if chunk:
        if not _fits(chunk, base_level):
            raise ContractError(503)
        yield chunk


def _wrap_paragraph(paragraph: str, base_level: int) -> Iterator[str]:
    line = ""
    for token in re.findall(r"\S+|\s+", paragraph):
        if _fits(line + token, base_level):
            line += token
            continue
        if line:
            yield line
            line = ""
        if _fits(token, base_level):
            line = token
            continue
        for chunk in _split_token(token, base_level):
            if line:
                yield line
            line = chunk
    yield line


def _body_lines(
    content: str, forced_base: int | None = None
) -> Iterator[tuple[tuple[str, ...], int]]:
    for paragraph in _visible_text(content).split("\n"):
        base_level = (
            bidi.get_base_level(paragraph) if forced_base is None else forced_base
        )
        for line in _wrap_paragraph(paragraph, base_level):
            runs = _visual_runs(line, base_level)
            if _line_width(runs) > _BODY_WIDTH:
                raise ContractError(503)
            yield runs, base_level


class _RecordPages:
    def __init__(self, canvas: Canvas, metadata: tuple[str, str, str]):
        self.canvas = canvas
        self.metadata = metadata
        self.page = 0
        self.y = 0.0
        self._new_page()

    def _new_page(self) -> None:
        if self.page:
            self.canvas.showPage()
        self.page += 1
        version, as_of, patient_id = self.metadata
        self.canvas.setFont(_FONT, 11)
        self.canvas.drawString(
            _MARGIN, _HEIGHT - 34, f"CarePulse | Patient record | Schema {version}"
        )
        self.canvas.drawString(_MARGIN, _HEIGHT - 49, f"Patient: {patient_id}")
        self.canvas.drawString(_MARGIN, _HEIGHT - 64, f"As of: {as_of}")
        self.canvas.line(_MARGIN, _HEIGHT - 73, _WIDTH - _MARGIN, _HEIGHT - 73)
        self.canvas.drawRightString(_WIDTH - _MARGIN, 28, f"Page {self.page}")
        self.y = _HEIGHT - 93

    def _ensure_lines(self, count: int) -> None:
        if self.y - (count - 1) * _LEADING < _BOTTOM:
            self._new_page()

    def _draw_line(self, runs: tuple[str, ...], base_level: int) -> None:
        self._ensure_lines(1)
        self.canvas.setFont(_FONT, _SIZE)
        x = _WIDTH - _MARGIN - _line_width(runs) if base_level else _MARGIN
        for run in runs:
            self.canvas.drawString(x, self.y, run)
            x += _run_width(run)
        self.y -= _LEADING

    def heading(self, caption: str, following_lines: int) -> None:
        self._ensure_lines(following_lines + 1)
        self.canvas.setFont(_FONT, 13)
        self.canvas.drawString(_MARGIN, self.y, caption)
        self.y -= _LEADING

    def field(self, name: str, kind: str, content: str) -> None:
        if kind == "null":
            content = "[null]"
        elif kind == "text" and not content:
            content = "[empty text]"
        elif kind == "json":
            content = json.dumps(json.loads(content), ensure_ascii=False, indent=2)
        inline = name + ": " + content
        if inline.isascii() and inline.isprintable() and _fits(inline, 0):
            self._draw_line((inline,), 0)
            return
        self._ensure_lines(2)
        self.canvas.setFont(_FONT, 10)
        self.canvas.drawString(_MARGIN, self.y, name + ":")
        self.y -= _LEADING
        for runs, base_level in _body_lines(content, 0 if kind == "json" else None):
            if self.y < _BOTTOM:
                self._new_page()
                self.canvas.setFont(_FONT, 10)
                self.canvas.drawString(_MARGIN, self.y, name + " (continued):")
                self.y -= _LEADING
            self._draw_line(runs, base_level)


def _render_record(snapshot: dict) -> bytes:
    metadata = record_metadata(snapshot)
    output = BytesIO()
    canvas = Canvas(output, pagesize=A4, pageCompression=1)
    canvas.setTitle("CarePulse patient record")
    pages = _RecordPages(canvas, metadata)
    for section, records in record_sections(snapshot):
        pages.heading(section.replace("_", " ").title(), 3)
        if not records:
            pages.field("records", "integer", "0")
        for index, record in enumerate(records, 1):
            pages.heading(f"Record {index}", 2)
            for field in RECORD_DICTIONARY[section]:
                kind, content = field_text(section, field, record[field])
                pages.field(field, kind, content)
    canvas.save()
    return output.getvalue()


def render_pdf(snapshot: dict) -> bytes:
    # Serialize shaping and embedding, including registration, across concurrent requests.
    with _RENDER_LOCK:
        if _FONT not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(_FONT, str(_FONT_PATH), shapable=True))
        return _render_record(snapshot)
