"""Check themes and publication records. Needs no credentials.

Usage: python scripts/validate.py [--previous OLD_published-themes.json]
"""

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import themes_common as common

# Comments, strings, and the characters that must balance.
LEXER = re.compile(r"""/\*.*?\*/|/\*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\\.|["'{}()\[\]]""", re.S)
PAIRS = {"}": "{", ")": "(", "]": "["}
URLS = re.compile(r"""url\(\s*["']?([^"')]*)|@import\s+["']([^"']+)""", re.I)
FONT_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com", "api.fonts.coollabs.io", "cdn.fonts.coollabs.io"}


def check_css(path):
    """Return (errors, warnings) for one theme. This is a sanity check, not a full CSS parser."""
    errors, warnings = [], []
    try:
        css = common.read_css(path)
    except common.ThemeError as error:
        return [str(error)], warnings
    if not css.strip():
        return ["file is empty"], warnings
    if len(css.encode("utf-8")) > common.MAX_BYTES:
        errors.append("larger than Fluxer's 8 MiB limit")
    if "\x00" in css:
        errors.append("contains a NUL byte")
    if common.TOKEN_PATTERN.search(css):
        errors.append("contains something that looks like a Fluxer token")

    stack = []
    for match in LEXER.finditer(css):
        token = match.group()
        line = css.count("\n", 0, match.start()) + 1
        if token in ('"', "'"):
            errors.append(f"line {line}: unclosed string")
            break
        if token == "/*":
            errors.append(f"line {line}: unclosed comment")
            break
        if token in "{([":
            stack.append((token, line))
        elif token in PAIRS:
            if not stack or stack.pop()[0] != PAIRS[token]:
                errors.append(f"line {line}: unexpected '{token}'")
                break
    else:
        if stack:
            errors.append(f"line {stack[-1][1]}: '{stack[-1][0]}' is never closed")

    without_comments = re.sub(r"/\*.*?\*/", " ", css, flags=re.S)
    for first, second in URLS.findall(without_comments):
        target = first or second
        if not target or target.startswith(("data:", "#")):
            continue
        if urlsplit(target).hostname not in FONT_HOSTS:
            warnings.append(f"Fluxer may block this external reference: {target[:80]}")
    return errors, warnings


def check_records(records, previous=None):
    errors = []
    seen = set()
    for filename, entry in records["themes"].items():
        for version in entry.get("versions", []):
            theme_id = str(version.get("theme_id", ""))
            if not re.fullmatch(r"[a-f0-9]{16}", theme_id):
                errors.append(f"{filename}: invalid theme ID")
            missing = {"sha256", "css_url", "install_url", "published_at"} - set(version)
            if missing:
                errors.append(f"{filename}: record is missing {', '.join(sorted(missing))}")
            seen.add(theme_id)
    if previous:
        for filename, entry in previous.get("themes", {}).items():
            for version in entry.get("versions", []):
                if version["theme_id"] not in seen:
                    errors.append(f"{filename}: theme ID {version['theme_id']} was removed from the records")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, help="earlier records file, to detect lost IDs")
    args = parser.parse_args()
    failed = 0
    try:
        config = common.load_config()
        files = common.theme_files(config)
        if not files:
            raise common.ThemeError("No .css themes found in the repository root")
        for path in files:
            errors, warnings = check_css(path)
            failed += bool(errors)
            print(f"{'FAIL' if errors else 'OK  '}  {path.name}")
            for message in errors:
                print(f"      error: {message}")
            for message in warnings:
                print(f"      warning: {message}")
        previous = None
        if args.previous and args.previous.exists() and args.previous.stat().st_size:
            previous = json.loads(args.previous.read_text(encoding="utf-8-sig"))
        for message in check_records(common.load_records(), previous):
            print(f"FAIL  published-themes.json: {message}")
            failed += 1
    except (common.ThemeError, ValueError) as error:
        print(f"FAIL  {error}")
        return 1
    print(f"\n{len(files)} theme(s) checked, {failed} problem(s).")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
