"""Print each slide of a .pptx, .pptm, .potx or .ppsx as markdown under `<!-- Slide number: N -->`.

Title, text, tables, chart data, picture alt text and speaker notes; shapes top to bottom.

Usage: python slide_text.py deck.pptx
"""

import os
import re
import shutil
import sys
import zipfile

try:
    from pptx.package import Package
except ImportError as e:
    Package, _import_error = None, e

_SECOND_TRY = "--second-try"
_NO_PPTX = 97
_STARTED_BY_THIS_SCRIPT = "STARTED_BY_SLIDE_TEXT"


def _position(shape):
    try:
        return (shape.top or 0, shape.left or 0)
    except Exception:
        return (0, 0)


def _one_line(text) -> str:
    return " ".join(str(text).split())


def _table(rows) -> list[str]:
    lines = ["| " + " | ".join(_one_line(c).replace("|", "\\|") for c in r) + " |" for r in rows]
    if lines:
        lines.insert(1, "|" + " --- |" * len(rows[0]))
    return lines


def _chart(chart) -> list[str]:
    heading = "### Chart"
    try:
        if chart.has_title and chart.chart_title.has_text_frame:
            heading += ": " + _one_line(chart.chart_title.text_frame.text)
        categories = [c.label for c in chart.plots[0].categories]
        series = [(s.name, list(s.values)) for s in chart.series]
    except Exception as e:
        return [
            heading,
            f"[chart data not readable ({type(e).__name__}): render the slide to see it]",
        ]
    rows = [["Category", *(name for name, _ in series)]]
    for i, category in enumerate(categories):
        rows.append([category, *(v[i] if i < len(v) else "" for _, v in series)])
    return [heading, "", *_table(rows)]


def _shape(shape) -> list[str]:
    tag = shape._element.tag
    if tag.endswith("}grpSp"):
        return _shapes(shape.shapes)
    if tag.endswith("}pic"):
        alt = _one_line(shape._element._nvXxPr.cNvPr.get("descr", ""))
        return [f"![{alt}]({shape.name})"]
    if getattr(shape, "has_table", False):
        return ["", *_table([[c.text for c in r.cells] for r in shape.table.rows]), ""]
    if getattr(shape, "has_chart", False):
        return ["", *_chart(shape.chart), ""]
    if shape.has_text_frame and shape.text_frame.text.strip():
        text = shape.text_frame.text.replace("\v", "\n")
        is_title = shape.is_placeholder and shape.placeholder_format.idx == 0
        return ["# " + text.lstrip() if is_title else text]
    return []


def _members(shapes) -> list:
    try:
        return list(shapes)
    except Exception:
        pass
    members = []
    for i in range(len(shapes)):
        try:
            members.append(shapes[i])
        except Exception as e:
            members.append(e)
    return members


def _shapes(shapes) -> list[str]:
    lines = []
    for shape in sorted(_members(shapes), key=_position):
        try:
            if isinstance(shape, Exception):
                raise shape
            lines += _shape(shape)
        except Exception as e:
            lines.append(f"[shape not readable ({type(e).__name__}): render the slide to see it]")
    return lines


def slide_text(slide, number: int) -> str:
    lines = [f"<!-- Slide number: {number} -->", *_shapes(slide.shapes)]
    try:
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if notes is not None and notes.text.strip():
            lines += ["", "### Notes:", notes.text.replace("\v", "\n")]
    except Exception as e:
        lines += ["", f"[notes not readable ({type(e).__name__})]"]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines).strip())


def _first_line_program(script: str):
    try:
        with open(script, "rb") as f:
            line = f.readline() if f.read(2) == b"#!" else b""
    except OSError:
        return None
    return os.fsdecode(re.match(rb"[ \t]*([^ \t\n\0]*)", line)[1])


def _may_start(program: str) -> bool:
    return os.path.isabs(program) and not program.lower().endswith((".bat", ".cmd"))


def _exit_code_of(command: list):
    import subprocess

    try:
        code = subprocess.run(command, env={**os.environ, _STARTED_BY_THIS_SCRIPT: "1"}).returncode
    except OSError:
        return None
    if code < 0:
        sys.exit(
            f"Error: signal {-code} killed {command[0]}, which this script started to read the deck"
        )
    return code


def _read_elsewhere(path: str) -> None:
    markitdown = shutil.which("markitdown")
    interpreter = _first_line_program(markitdown) if markitdown else ""
    if interpreter is None or not all(_may_start(p) for p in (markitdown, interpreter) if p):
        markitdown, interpreter = None, ""
    is_python = os.path.basename(interpreter).startswith("python")
    markitdown_python = interpreter if is_python else None
    for python in (getattr(sys, "_base_executable", None), markitdown_python):
        if python and python != sys.executable and _may_start(python):
            code = _exit_code_of([python, os.path.abspath(__file__), path, _SECOND_TRY])
            if code not in (None, _NO_PPTX):
                sys.exit(code)
    if markitdown and not markitdown_python:
        code = _exit_code_of([markitdown, os.path.abspath(path)])
        if code is not None:
            sys.exit(code)


def main() -> None:
    second_try = sys.argv[2:] == [_SECOND_TRY]
    if len(sys.argv) != 2 and not second_try:
        sys.exit("Usage: python slide_text.py deck.pptx")
    path = sys.argv[1]
    if not os.path.isfile(path):
        sys.exit(f"Error: {path} {'is not a file' if os.path.exists(path) else 'does not exist'}")
    if not zipfile.is_zipfile(path):
        sys.exit(
            f"Error: {path} is corrupt, password-protected, or an old .ppt (not a zip archive)"
        )
    if Package is None:
        if second_try:
            sys.exit(_NO_PPTX)
        if _STARTED_BY_THIS_SCRIPT not in os.environ:
            _read_elsewhere(path)
        sys.exit(
            f"Error: {sys.executable} cannot import pptx ({_import_error}). Run this script with "
            "a Python that has python-pptx, or install python-pptx for this one."
        )
    try:
        deck = getattr(Package.open(path).main_document_part, "presentation", None)
    except Exception as e:
        sys.exit(f"Error: cannot read {path}: {e}")
    if deck is None:
        sys.exit(f"Error: {path} is not a .pptx, .pptm, .potx or .ppsx file")
    sys.stdout.reconfigure(errors="replace")
    try:
        blocks = [slide_text(s, n) for n, s in enumerate(deck.slides, 1)]
        print("\n\n".join(blocks) or "[no slides; layouts and masters are not printed]", flush=True)
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


if __name__ == "__main__":
    main()
