"""Publish Fluxer themes from your own computer.

  python scripts/publish.py plan              what would be published (no token)
  python scripts/publish.py check             show the instance's addresses (no token)
  python scripts/publish.py publish [FILES]   publish new and changed themes
  python scripts/publish.py record FILE LINK  save a link made with Fluxer's Share button
  python scripts/publish.py readme            rebuild the README catalogue
"""

import argparse
import getpass
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import themes_common as common
from validate import check_css

DEFAULT_INSTANCE = "https://web.fluxer.app"
USER_AGENT = "NEXUS-Theme-Publisher/1.0 (+https://github.com/Velen-Muse/Fluxer-Themes)"
PAUSE_SECONDS = 3.5  # stays under 20 requests per minute
MAX_RATE_LIMIT_RETRIES = 5


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward the token to wherever a redirect points."""

    def redirect_request(self, *args, **kwargs):
        return None


class StopPublishing(common.ThemeError):
    """An error that would affect every remaining theme."""


def get_text(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError) as error:
        raise common.ThemeError(f"Could not read {url}: {error}") from None


def discover(instance):
    """Ask the instance where its API, media proxy and web app are."""
    url = instance.rstrip("/") + "/.well-known/fluxer"
    try:
        endpoints = json.loads(get_text(url))["endpoints"]
        found = {k: endpoints[k].rstrip("/") for k in ("api_public", "media", "webapp")}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise common.ThemeError(f"Unexpected discovery response from {url}") from None
    if not all(v.startswith("https://") for v in found.values()):
        raise common.ThemeError("The instance returned a non-HTTPS address. Refusing to continue.")
    return found


def read_token():
    token = os.environ.get("FLUXER_TOKEN") or getpass.getpass("Fluxer session token (input is hidden): ")
    token = token.strip().removeprefix("Bearer ").strip()
    if not token.startswith("flx_") or any(c.isspace() for c in token):
        raise common.ThemeError("That is not a user session token (they start with flx_).")
    return token


def create_theme(api, token, css):
    """POST the CSS and return the new ID. Only rate limits are retried."""
    request = urllib.request.Request(
        f"{api}/v1/users/@me/themes",
        data=json.dumps({"css": css}).encode("utf-8"),
        headers={"Authorization": token, "Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    opener = urllib.request.build_opener(NoRedirect)
    for _ in range(MAX_RATE_LIMIT_RETRIES):
        try:
            with opener.open(request, timeout=60) as response:
                theme_id = json.load(response).get("id", "")
            if not re.fullmatch(r"[a-f0-9]{16}", theme_id):
                raise common.ThemeError("Fluxer returned no valid theme ID")
            return theme_id
        except urllib.error.HTTPError as error:
            try:
                body = json.load(error)
                code = str(body.get("code", ""))
            except (ValueError, AttributeError):
                body, code = {}, ""
            if error.code == 429:
                wait = float(body.get("retry_after") or error.headers.get("Retry-After") or 60)
                print(f"    rate limited, waiting {wait:.0f}s")
                time.sleep(wait + 1)
                continue
            # Repeated auth failures can get an IP address banned, so stop at once.
            if error.code == 401:
                raise StopPublishing("401: the token is wrong, expired or logged out") from None
            if code == "CONTENT_BLOCKED":
                raise common.ThemeError("403 CONTENT_BLOCKED: the CSS has a blocked phrase or URL") from None
            if error.code == 403:
                raise StopPublishing(f"403 {code}: this account or client is not allowed to publish") from None
            raise common.ThemeError(f"HTTP {error.code} {code}".strip()) from None
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            raise StopPublishing(
                f"Network or response problem ({error}). The theme may or may not have been stored; "
                "it was not retried."
            ) from None
    raise StopPublishing("Still rate limited after several attempts. Try again later.")


def add_record(records, path, config, sha, theme_id, endpoints, method):
    name, _ = common.metadata(path, config)
    entry = records["themes"].setdefault(path.name, {"name": name, "versions": []})
    entry["name"] = name
    entry["versions"].append({
        "theme_id": theme_id,
        "css_url": f"{endpoints['media']}/themes/{theme_id}.css",
        "install_url": f"{endpoints['webapp']}/theme/{theme_id}",
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": sha,
        "method": method,
    })
    common.save_records(records)  # saved after every theme, so an interruption loses nothing


def pending(config, records, wanted):
    files = common.theme_files(config)
    if wanted:
        unknown = set(wanted) - {p.name for p in files}
        if unknown:
            raise common.ThemeError(f"Not a theme in this repository: {', '.join(sorted(unknown))}")
        files = [p for p in files if p.name in wanted]
    result = []
    for path in files:
        errors, _ = check_css(path)
        if errors:
            result.append((path, "invalid", errors[0]))
        else:
            result.append((path, common.status(records, path.name, common.digest(common.read_css(path))), ""))
    return result


def command_plan(config, records, args):
    labels = {"new": "Not yet published", "changed": "Changed, needs publishing",
              "current": "Published and up to date", "invalid": "Invalid"}
    rows = pending(config, records, [])
    print("## Theme publication status\n")
    print("| File | Status | Install link |\n|---|---|---|")
    for path, state, detail in rows:
        sha = None if state == "invalid" else common.digest(common.read_css(path))
        version = common.latest_for(records, path.name, sha)
        link = version["install_url"] if version else "-"
        print(f"| {path.name} | {labels[state]} {detail} | {link} |")
    waiting = sum(state in ("new", "changed") for _, state, _ in rows)
    print(f"\n**{waiting}** theme(s) waiting to be published from your computer.")


def command_publish(config, records, args):
    rows = pending(config, records, args.files)
    queue = [path for path, state, _ in rows if state in ("new", "changed")]
    failures = [(path.name, detail) for path, state, detail in rows if state == "invalid"]
    successes = []
    if queue:
        print("To be published (public and PERMANENT, it cannot be edited or deleted):")
        for path in queue:
            print(f"  - {path.name}")
    else:
        print("Nothing new to publish.")
    if queue and not args.dry_run:
        endpoints = discover(args.instance)
        print(f"\nToken will be sent only to: {endpoints['api_public']}")
        if input("Type yes to continue: ").strip().lower() != "yes":
            print("Cancelled.")
            return 1
        token = read_token()
        for index, path in enumerate(queue):
            if index:
                time.sleep(PAUSE_SECONDS)
            css = common.read_css(path)
            try:
                theme_id = create_theme(endpoints["api_public"], token, css)
            except common.ThemeError as error:
                failures.append((path.name, str(error)))
                print(f"  FAILED {path.name}: {error}")
                if isinstance(error, StopPublishing):
                    failures += [(p.name, "not attempted") for p in queue[index + 1:]]
                    break
                continue
            print(f"  published {path.name} (ID {theme_id})")
            add_record(records, path, config, common.digest(css), theme_id, endpoints, "api")
            version = records["themes"][path.name]["versions"][-1]
            successes.append((path.name, version["install_url"]))
            try:
                if get_text(version["css_url"]) != css:
                    print("    warning: the hosted CSS differs from your file")
            except common.ThemeError as error:
                print(f"    warning: saved, but could not verify yet. {error}")
        common.update_readme(config, records)

    report = ["# Publish report", "", f"Published: {len(successes)}  Failed: {len(failures)}", ""]
    report += [f"- OK {name}: {link}" for name, link in successes]
    report += [f"- FAILED {name}: {why}" for name, why in failures]
    text = "\n".join(report) + "\n"
    print("\n" + text)
    if not args.dry_run:
        common.write_atomic(common.ROOT / "publish-report.md", text)
        if successes:
            print("Now upload published-themes.json and README.md to GitHub.")
    return 1 if failures else 0


def command_record(config, records, args):
    path = next((p for p in common.theme_files(config) if p.name == args.file), None)
    if not path:
        raise common.ThemeError(f"Not a theme in this repository: {args.file}")
    match = re.search(r"/theme/([a-f0-9]{16})(?![a-f0-9])", args.link)
    if not match:
        raise common.ThemeError("The link should look like https://.../theme/<16 characters>")
    endpoints = discover(args.instance)
    theme_id = match.group(1)
    css = common.read_css(path)
    hosted = get_text(f"{endpoints['media']}/themes/{theme_id}.css").replace("\r\n", "\n")
    if hosted.strip() != css.strip():
        raise common.ThemeError(
            "The hosted CSS does not match this file. Turn off saved themes, put only this "
            "file's contents in Quick CSS, and share again."
        )
    sha = common.digest(css)
    if common.published_version(records, path.name, sha):
        print("This version already has a record. Nothing changed.")
        return 0
    add_record(records, path, config, sha, theme_id, endpoints, "share-button")
    common.update_readme(config, records)
    print("Recorded. Upload published-themes.json and README.md to GitHub.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instance", default=DEFAULT_INSTANCE, help="Fluxer web address")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan")
    sub.add_parser("check")
    sub.add_parser("readme")
    publish = sub.add_parser("publish")
    publish.add_argument("files", nargs="*")
    publish.add_argument("--dry-run", action="store_true")
    record = sub.add_parser("record")
    record.add_argument("file")
    record.add_argument("link")
    args = parser.parse_args()
    try:
        if args.command == "check":
            for key, value in discover(args.instance).items():
                print(f"{key}: {value}")
            return 0
        config, records = common.load_config(), common.load_records()
        if args.command == "readme":
            common.update_readme(config, records)
            print("README.md updated.")
            return 0
        handler = {"plan": command_plan, "publish": command_publish, "record": command_record}[args.command]
        return handler(config, records, args) or 0
    except common.ThemeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Themes already published are saved in published-themes.json.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
