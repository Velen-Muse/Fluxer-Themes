"""Shared helpers for the NEXUS theme tools. Standard library only."""

import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "themes.json"
RECORDS_PATH = ROOT / "published-themes.json"
README_PATH = ROOT / "README.md"
MAX_BYTES = 8 * 1024 * 1024  # Fluxer's documented limit
TOKEN_PATTERN = re.compile(r"flx_[A-Za-z0-9_\-]{16,}")
START = "<!-- CATALOGUE:START -->"
END = "<!-- CATALOGUE:END -->"


class ThemeError(Exception):
    """An error with a message that is safe to show."""


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ThemeError(f"Missing file: {path.name}") from None
    except (ValueError, UnicodeDecodeError) as error:
        raise ThemeError(f"{path.name} is not valid JSON: {error}") from None


def load_config():
    return load_json(CONFIG_PATH)


def load_records():
    records = load_json(RECORDS_PATH)
    if records.get("version") != 1 or not isinstance(records.get("themes"), dict):
        raise ThemeError("published-themes.json has an unexpected structure")
    return records


def write_atomic(path, text):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def save_records(records):
    write_atomic(RECORDS_PATH, json.dumps(records, indent=2, ensure_ascii=False) + "\n")


def theme_files(config):
    """Only .css files in the repository root count as themes."""
    excluded = set(config.get("exclude", []))
    return sorted(
        (p for p in ROOT.glob("*.css") if p.is_file() and p.name not in excluded),
        key=lambda p: p.name.lower(),
    )


def read_css(path):
    """Return the exact text that gets published: no BOM, LF line endings."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ThemeError("not valid UTF-8") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def digest(css):
    return hashlib.sha256(css.encode("utf-8")).hexdigest()


def metadata(path, config):
    """Name and description: themes.json first, then the CSS header comment."""
    override = config.get("themes", {}).get(path.name, {})
    name = path.stem.replace("-", " ")
    description = ""
    header = re.match(r"\s*/\*(.*?)\*/", read_css(path), re.S)
    if header:
        lines = [l.strip(" *=") for l in header.group(1).split("\n")]
        lines = [l for l in lines if l]
        if len(lines) > 1 and " - " in lines[0]:
            description = lines[1]
    return override.get("name", name), override.get("description", description)


def published_version(records, filename, sha):
    for version in records["themes"].get(filename, {}).get("versions", []):
        if version["sha256"] == sha:
            return version
    return None


def status(records, filename, sha):
    """Return 'current', 'changed' or 'new'."""
    versions = records["themes"].get(filename, {}).get("versions", [])
    if not versions:
        return "new"
    return "current" if published_version(records, filename, sha) else "changed"


def latest_for(records, filename, sha=None):
    """The version matching the current file, else the newest one."""
    versions = records["themes"].get(filename, {}).get("versions", [])
    if not versions:
        return None
    return published_version(records, filename, sha) or versions[-1]


def origin_of(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def render_catalogue(config, records):
    lines = [START, "", "| Theme | Description | Install | Files |", "|---|---|---|---|"]
    for path in theme_files(config):
        name, description = metadata(path, config)
        sha = digest(read_css(path))
        version = latest_for(records, path.name, sha)
        install = f"[**Install**]({version['install_url']})" if version else "Manual"
        if version and version["sha256"] != sha:
            install += " (older version)"
        files = f"[CSS]({quote(path.name)})"
        preview = ROOT / "Previews" / f"{path.stem}.png"
        if preview.exists():
            files += f" · [Preview](Previews/{quote(preview.name)})"
        cells = [name, description, install, files]
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    lines += ["", END]
    return "\n".join(lines)


def update_readme(config, records):
    text = README_PATH.read_text(encoding="utf-8-sig")
    if text.count(START) != 1 or text.count(END) != 1:
        raise ThemeError("README.md needs exactly one pair of CATALOGUE markers")
    before = text.split(START)[0]
    after = text.split(END)[1]
    write_atomic(README_PATH, before + render_catalogue(config, records) + after)
