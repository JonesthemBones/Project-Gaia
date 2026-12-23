"""Text extraction for office documents attached to chat messages."""

import io
import re
import zipfile
from typing import List
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PdfReadError


MAX_ATTACHMENT_BYTES = 8 * 1024 * 1024
MAX_EXTRACTED_CHARS = 2_000_000
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 32 * 1024 * 1024


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xlsx_column_index(reference: str) -> int:
    match = re.match(r"([A-Z]+)", reference.upper())
    if not match:
        return -1
    index = 0
    for character in match.group(1):
        index = index * 26 + ord(character) - ord("A") + 1
    return index - 1


def _check_text_size(text: str) -> str:
    text = text.strip()
    if len(text) > MAX_EXTRACTED_CHARS:
        raise ValueError(f"Extracted text exceeds the {MAX_EXTRACTED_CHARS:,}-character limit.")
    if not text:
        raise ValueError("No readable text was found in this file.")
    return text


def _extract_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")
        return _check_text_size("\n\n".join(page.extract_text() or "" for page in reader.pages))
    except PdfReadError as error:
        raise ValueError("This PDF could not be read.") from error


def _open_office_archive(data: bytes) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise ValueError("This Office document is invalid or damaged.") from error
    if sum(info.file_size for info in archive.infolist()) > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
        archive.close()
        raise ValueError("The uncompressed Office document is too large to inspect.")
    return archive


def _extract_docx(data: bytes) -> str:
    with _open_office_archive(data) as archive:
        try:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
        except (KeyError, zipfile.BadZipFile, ElementTree.ParseError) as error:
            raise ValueError("This DOCX document is missing readable document content.") from error
    paragraphs: List[str] = []
    for paragraph in root.iter():
        if _local_name(paragraph.tag) != "p":
            continue
        parts = []
        for node in paragraph.iter():
            name = _local_name(node.tag)
            if name == "t" and node.text:
                parts.append(node.text)
            elif name == "tab":
                parts.append("\t")
            elif name in ("br", "cr"):
                parts.append("\n")
        if parts:
            paragraphs.append("".join(parts))
    return _check_text_size("\n".join(paragraphs))


def _extract_xlsx(data: bytes) -> str:
    with _open_office_archive(data) as archive:
        names = set(archive.namelist())
        shared_strings = []
        if "xl/sharedStrings.xml" in names:
            try:
                shared_root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            except (zipfile.BadZipFile, ElementTree.ParseError) as error:
                raise ValueError("This XLSX document has invalid shared-string data.") from error
            shared_strings = [
                "".join(node.text or "" for node in item.iter() if _local_name(node.tag) == "t")
                for item in shared_root
            ]

        sheet_names = sorted(
            (name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name)),
            key=lambda name: int(re.search(r"sheet(\d+)\.xml$", name).group(1)),
        )
        if not sheet_names:
            raise ValueError("This XLSX document contains no readable worksheets.")

        sheets = []
        for sheet_number, name in enumerate(sheet_names, start=1):
            try:
                root = ElementTree.fromstring(archive.read(name))
            except (zipfile.BadZipFile, ElementTree.ParseError) as error:
                raise ValueError(f"Worksheet {sheet_number} contains invalid XML.") from error
            rows = []
            for row in root.iter():
                if _local_name(row.tag) != "row":
                    continue
                cells = {}
                fallback_column = 0
                for cell in row:
                    if _local_name(cell.tag) != "c":
                        continue
                    value = ""
                    cell_type = cell.get("t")
                    for child in cell:
                        child_name = _local_name(child.tag)
                        if child_name == "v":
                            value = child.text or ""
                            break
                        if child_name == "is":
                            value = "".join(
                                node.text or "" for node in child.iter() if _local_name(node.tag) == "t"
                            )
                    if cell_type == "s" and value:
                        try:
                            value = shared_strings[int(value)]
                        except (ValueError, IndexError):
                            value = ""
                    column = _xlsx_column_index(cell.get("r", ""))
                    if column < 0:
                        column = fallback_column
                    cells[column] = value
                    fallback_column = column + 1
                if cells:
                    rows.append("\t".join(cells.get(column, "") for column in range(max(cells) + 1)))
            if rows:
                sheets.append(f"Sheet {sheet_number}\n" + "\n".join(rows))
    return _check_text_size("\n\n".join(sheets))


def extract_office_text(filename: str, data: bytes) -> str:
    """Extract readable text from supported office document formats."""
    if not isinstance(filename, str) or not filename:
        raise ValueError("A filename is required.")
    if not isinstance(data, bytes) or not data:
        raise ValueError("The file is empty or invalid.")
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ValueError(f"Files must be {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB or smaller.")

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension == "pdf":
        return _extract_pdf(data)
    if extension == "docx":
        return _extract_docx(data)
    if extension == "xlsx":
        return _extract_xlsx(data)
    if extension in ("doc", "xls"):
        raise ValueError(f"Legacy .{extension} files are not supported; save the file as .{extension}x and try again.")
    raise ValueError("Supported document formats are PDF, DOCX, and XLSX.")
