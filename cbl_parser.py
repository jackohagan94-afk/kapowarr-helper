"""
CBL file parser and directory scanner.
Enhanced for Kapowarr: extracts ComicVine IDs from CBL XML.
"""

from __future__ import annotations
import os
import re
import tempfile
import xml.etree.ElementTree as ET


def find_cbl_files(root_dir: str) -> list[dict]:
    """Walk directory tree and find all .cbl files."""
    cbl_files = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        for filename in filenames:
            if filename.lower().endswith(".cbl"):
                full_path = os.path.join(dirpath, filename)
                rel_path = os.path.relpath(dirpath, root_dir)
                parts = rel_path.split(os.sep)
                publisher = parts[0] if parts and parts[0] else "Unknown"
                cbl_files.append({
                    "path": full_path,
                    "name": filename,
                    "publisher": publisher,
                    "rel_dir": rel_path,
                })
    return sorted(cbl_files, key=lambda f: (f["publisher"], f["name"]))


def parse_cbl_preview(file_path: str) -> dict:
    """Parse a CBL XML file to extract basic info and ComicVine IDs."""
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

        name_match = re.search(r"<Name>(.*?)</Name>", content)
        issues_match = re.search(r"<NumIssues>(\d+)</NumIssues>", content)
        books = re.findall(r"<Book\s", content)

        cv_ids = _extract_cv_ids_from_content(content)

        return {
            "name": name_match.group(1) if name_match else os.path.basename(file_path),
            "num_issues": int(issues_match.group(1)) if issues_match else len(books),
            "book_count": len(books),
            "comicvine_ids": cv_ids,
        }
    except Exception:
        return {
            "name": os.path.basename(file_path),
            "num_issues": 0,
            "book_count": 0,
            "comicvine_ids": [],
        }


def extract_cv_ids(file_path: str) -> list[int]:
    """Extract all ComicVine volume IDs from a CBL file.

    Each Book element with a Database attribute of 'cv' (ComicVine)
    contains a Series element with the volume ID.
    """
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        return _extract_cv_ids_from_content(content)
    except Exception:
        return []


def _extract_cv_ids_from_content(content: str) -> list[int]:
    """Extract ComicVine volume IDs from CBL XML content string.

    Real CBL format uses self-closing Database tags with attributes:
        <Database Name="cv" Series="11074" Issue="197062" />
    """
    cv_ids = set()
    pattern = re.compile(
        r'<Database[^>]*\bName\s*=\s*"cv"[^>]*\bSeries\s*=\s*"(\d+)"'
    )
    for match in pattern.finditer(content):
        cv_ids.add(int(match.group(1)))

    return sorted(cv_ids)


def clean_cbl_file(file_path: str) -> str:
    """Remove Book entries without ComicVine IDs from a CBL file.

    Returns the path to a cleaned temp file, or the original path
    if no changes needed.

    Real CBL format: <Database Name="cv" Series="11074" Issue="197062" />
    """
    try:
        tree = ET.parse(file_path)
        root = tree.getroot()
    except ET.ParseError:
        return file_path

    books = root.findall(".//Book")
    removed = 0
    for book in books:
        cv = book.find(".//Database")
        if cv is None or cv.get("Name") != "cv":
            parent = root.find(".//Books")
            if parent is not None:
                parent.remove(book)
                removed += 1

    if removed == 0:
        return file_path

    fd, tmp = tempfile.mkstemp(suffix=".cbl", prefix="cbl_clean_")
    try:
        tree.write(tmp, xml_declaration=True, encoding="utf-8")
    except Exception:
        os.close(fd)
        os.unlink(tmp)
        return file_path

    os.close(fd)
    return tmp
