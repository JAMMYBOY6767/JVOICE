"""Reading documents and adding lines to text files, inside the allowed folders only.

Reading: plain text, Word (.docx) and PDF. What comes back is outside text, so the
tools that use it are marked untrusted.
Adding: append only, to plain-text files, in the file's own encoding (Notepad may have
saved it as UTF-16; writing UTF-8 onto that would garble it). Never overwrites.
"""

import codecs
import re
import zipfile
import xml.etree.ElementTree as ET  # noqa: S405 -- expat refuses entity expansion bombs
from pathlib import Path

TEXT_EXT = frozenset({".txt", ".md", ".markdown", ".csv", ".tsv", ".log", ".json", ".yaml", ".yml", ".ini",
                      ".cfg", ".toml", ".xml", ".html", ".htm", ".rtf", ".tex", ".srt", ".py", ".js", ".ts",
                      ".css", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".sql", ".lua"})
READ_EXT = TEXT_EXT | {".docx", ".pdf"}
APPEND_EXT = frozenset({".txt", ".md", ".markdown", ".csv", ".log", ".tsv"})
READ_CHARS = 8000
MAX_FILE_BYTES = 30_000_000
_DOCX_XML_MAX = 20_000_000


class FileError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def detect_encoding(head: bytes) -> str:
    if head.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    return "utf-8"


def _decode(data: bytes) -> str:
    enc = detect_encoding(data[:4])
    try:
        return data.decode(enc)
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _docx_text(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        info = z.getinfo("word/document.xml")
        if info.file_size > _DOCX_XML_MAX:
            raise FileError("that document is too big to read")
        root = ET.fromstring(z.read(info))  # noqa: S314
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paras = []
    for para in root.iter(w + "p"):
        text = "".join(t.text or "" for t in para.iter(w + "t"))
        if text.strip():
            paras.append(text)
    return "\n".join(paras)


def _pdf_text(p: Path, limit: int) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(p))
    if reader.is_encrypted:
        raise FileError("that PDF is password protected")
    out, n = [], 0
    for page in reader.pages[:60]:
        t = page.extract_text() or ""
        out.append(t)
        n += len(t)
        if n > limit:
            break
    text = "\n".join(out).strip()
    if not text:
        raise FileError("that PDF has no text I can read (it may be scanned images)")
    return text


def read_text(p: Path, limit: int = READ_CHARS) -> tuple[str, bool]:
    """(text, cut short?). Raises FileError."""
    ext = p.suffix.lower()
    if ext not in READ_EXT:
        raise FileError(f"I can't read {ext or 'that kind of'} files")
    if p.stat().st_size > MAX_FILE_BYTES:
        raise FileError("that file is too big to read")
    try:
        if ext == ".docx":
            text = _docx_text(p)
        elif ext == ".pdf":
            text = _pdf_text(p, limit)
        else:
            text = _decode(p.read_bytes())
            if ext in (".html", ".htm"):
                from jammyvoice.tools.web import page_text

                text = page_text(text, limit=limit * 2)[1]
            elif ext == ".rtf":
                text = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", text)
    except FileError:
        raise
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise FileError("that document looks damaged") from None
    except Exception as e:  # noqa: BLE001 -- pypdf raises many kinds
        raise FileError(f"I couldn't read it ({type(e).__name__})") from None
    text = re.sub(r"[ \t]+\n", "\n", text).strip()
    return text[:limit], len(text) > limit


def append_line(p: Path, text: str) -> None:
    """Add text on a new line at the end, in the file's own encoding. Never truncates."""
    if p.suffix.lower() not in APPEND_EXT:
        raise FileError(f"I only add to text files, not {p.suffix} files")
    head = b""
    if p.exists():
        with open(p, "rb") as f:
            head = f.read(4)
            f.seek(0, 2)
            size = f.tell()
            if size:
                f.seek(-min(size, 4), 2)
                tail = f.read()
            else:
                tail = b""
    else:
        size, tail = 0, b""
    enc = detect_encoding(head) if size else "utf-8"
    write_enc = "utf-16-le" if enc == "utf-16" and head.startswith(codecs.BOM_UTF16_LE) else (
        "utf-16-be" if enc == "utf-16" else "utf-8")
    nl = "\r\n" if (b"\r\n" in tail or b"\r\x00\n\x00" in tail or not size) else "\n"
    ends_nl = tail.endswith((b"\n", b"\n\x00", b"\x00\n"))
    chunk = ("" if (not size or ends_nl) else nl) + text.replace("\r\n", "\n").replace("\n", nl) + nl
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "ab") as f:  # append mode: existing bytes are never touched
        f.write(chunk.encode(write_enc))
