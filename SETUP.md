# NEXUS publishing: setup and maintenance

## How it works

| Where | What happens | Token? |
|---|---|---|
| GitHub Actions | Validates CSS, lists new or changed themes | No |
| Your computer | Publishes, saves IDs, rebuilds the README table | Yes |
| GitHub website | You upload the two updated files | No |

Pushing a CSS file does **not** publish it. This is deliberate (see "Why no GitHub Secret").

Facts from Fluxer's docs (https://docs.fluxer.com/http-api/themes/):
`POST /v1/users/@me/themes` with `{"css": "..."}` returns `201` and `{"id": "..."}`. Limit: 8 MiB and 20 requests a minute. Bots and OAuth2 tokens cannot use it. **There is no way to edit or delete a published theme**, and anyone with the ID can read it.

## Why no GitHub Secret

A session token is not a publishing key. Anyone holding it can act as you: read and send messages, and more. In GitHub, a bad workflow change or a compromised action or account could leak it, and log masking is not a guarantee. So there is **no secret to configure**. Do not add one.

## Step 1: Upload the new files

Your CSS files, `Previews/` and `PREVIEWS.md` are already in the repository. **Do not delete or re-upload them.** First unzip the download on your computer.

1. Open https://github.com/Velen-Muse/Fluxer-Themes
2. Optional backup: green **Code** button → **Download ZIP**.
3. **Add file → Upload files**. Drag in the `scripts` **folder**, `themes.json`, `published-themes.json`, `.gitignore`, `SETUP.md` and `README.md`.
4. `README.md` replaces the old one (the old one stays in history). If you edited it recently, compare first.
5. Commit message: `Add NEXUS publishing system` → **Commit directly to the main branch** → **Commit changes**.

`.gitignore` is a hidden file. If you cannot see it, use **Add file → Create new file**, name it `.gitignore` and paste the contents.

## Step 2: Create the workflow

1. **Add file → Create new file**.
2. In the name box type exactly `.github/workflows/publish-themes.yml` (each `/` creates a folder).
3. Open the downloaded `publish-themes.yml` in a text editor, copy all of it, and paste. Keep the indentation.
4. **Commit changes** to `main`.

## Step 3: Repository settings

1. **Settings → Actions → General**.
2. **Actions permissions**: allow actions, including those created by GitHub. **Save**.
3. **Workflow permissions**: choose **Read repository contents and packages permissions**. **Save**.

No secrets or variables are needed.

## Step 4: Run it and read the logs

1. Open the **Actions** tab. If asked, enable workflows.
2. Select **Theme check and publish preparation** on the left.
3. **Run workflow** → branch `main` → **Run workflow**.
4. Open the run. The summary shows validation results and a status table.
5. For full logs, click the **prepare** job, then a step.

The first run should list every theme as "Not yet published".

## Step 5: Publish from your computer

### 5.1 Get a fresh copy

Always start from a **new** download, so your records are current: **Code → Download ZIP**, unzip, and open a terminal in that folder.

You need Python 3.9 or newer (https://www.python.org/downloads/; most Linux systems have it). No packages to install. On Windows use `py` wherever you see `python3`.

```bash
python3 scripts/validate.py
python3 scripts/publish.py check
python3 scripts/publish.py publish --dry-run
```

`check` should print three `https://` addresses. If it fails, stop and see Troubleshooting.

### Option A: no token handling (safest)

Good for one or two themes.

1. Turn off any saved themes in Fluxer, and keep a copy of your own Quick CSS.
2. Paste one theme file into Quick CSS.
3. Use the Share button in the Quick CSS editor (or **Share your theme** in theme settings) and copy the link.
4. Run:

```bash
python3 scripts/publish.py record "AMOLED.css" "PASTE_THE_LINK_HERE"
```

The script checks that the hosted CSS matches your file, then saves the record.

### Option B: the script publishes (best for many themes)

1. Open a **private** browser window and log in at https://web.fluxer.app
2. Press **F12** → **Network** tab → reload the page.
3. Click a request going to Fluxer's API (for example one containing `users/@me`).
4. Under **Request headers**, copy the value of `Authorization`. It starts with `flx_`.
5. Publish **one** theme first:

```bash
python3 scripts/publish.py publish "AMOLED.css"
```

6. Type `yes`, then paste the token (nothing appears while pasting; press Enter).
7. Open the new link and check the import window works.
8. Publish the rest with `python3 scripts/publish.py publish` (paste the token again).
9. **Log out** in the private window. This ends that session. Just closing the window does not.
10. Copy something else to clear your clipboard.

Never paste the token into a file, chat, issue or screenshot. If it leaks, log that session out, change your password and check your active sessions.

This uses your own account through a documented route. Check Fluxer's current terms about scripted use; Option A avoids the question.

## Step 6: Upload the results

On GitHub: **Add file → Upload files** → drag in `published-themes.json` and `README.md` → **Commit changes**. Do this straight away. If the records are lost, the themes stay online but you must find their links again, and republishing creates duplicates.

## Adding or updating themes later

1. **Add file → Upload files**: put the `.css` in the repository root (same filename to update).
2. For a preview, open the `Previews` folder first, then upload `<same-name>.png`. Add it to `PREVIEWS.md` with the pencil icon.
3. Optional: set the name and description in `themes.json`.
4. Check the Actions run is green.
5. Repeat Steps 5 and 6.

An update gets a new ID and link. Old links keep serving the old version, and both stay in `published-themes.json`. Unchanged files are skipped. Renaming a file makes it count as new, so avoid renaming.

To keep a root CSS file from being published, add it to `"exclude"` in `themes.json`, for example `"exclude": ["draft.css"]`. CSS in subfolders is always ignored.

## Record format

```json
{
  "version": 1,
  "repository": "Velen-Muse/Fluxer-Themes",
  "themes": {
    "FILE.css": {
      "name": "Theme name",
      "versions": [
        {
          "theme_id": "16 hex characters",
          "css_url": "<media address>/themes/<id>.css",
          "install_url": "<web address>/theme/<id>",
          "published_at": "UTC time",
          "sha256": "fingerprint of the published CSS",
          "method": "api or share-button"
        }
      ]
    }
  }
}
```

The addresses come from the instance itself, so do not type them by hand.

## Troubleshooting

| Problem | Fix |
|---|---|
| No **Run workflow** button | The file must be at `.github/workflows/publish-themes.yml` on `main`. |
| YAML error | Re-paste the file. Use spaces, not tabs. |
| `can't open file scripts/...` | Upload the `scripts` folder, not just its files. |
| `themes_common` not found | All three Python files must be in `scripts/`. |
| `unclosed string` or `never closed` | Fix the CSS at the line shown. |
| `external reference` warning | Fluxer may block that image or file in the app. |
| `theme ID ... was removed` | Restore `published-themes.json` from its GitHub **History**. |
| `check` cannot read the address | Check your connection. If Fluxer has moved, pass its web address: `--instance https://fluxer.com` (before the command). Only use an address you trust, since your token goes where it says. |
| `401` | Get a new token. Do not keep retrying: repeated failures can get your IP banned. |
| `403 CONTENT_BLOCKED` | The CSS has a blocked phrase or URL. Remove it. |
| `403` other | Check your account is verified and not restricted. |
| Rate limited | The script waits and retries by itself. |
| Network error while publishing | The theme may have been stored without you getting its ID. Running again is safe but may leave an unused copy online. |
| Certificate error on macOS | Run **Install Certificates.command** from the Python folder in Applications. |
| Install link does not open the window | Make sure you are logged in to the official instance. Otherwise install manually. |
