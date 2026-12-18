# Gaia

Gaia is a small local chat interface for OpenAI-compatible chat APIs.

## Run

Double-click **`Start Gaia.bat`** in this folder. It starts Gaia in a separate "Gaia Server" window and opens `http://127.0.0.1:8000` in your browser. Close the "Gaia Server" window (or press Ctrl+C in it) to stop Gaia.

You can also run it from a terminal:

```powershell
python App\Backend\Gaia.py
```

Then open `http://127.0.0.1:8000`. Gaia is accessible only on your computer.

To use a different port, pass it as an argument, for example `Start Gaia.bat 8080`.

## Project layout

- `App/Backend/`: Gaia server.
- `App/Interactions/`: browser behavior.
- `App/Pages/`: page markup.
- `App/Styling/`: page styles.
- `App/Tests/`: local test files.

## Configure

Open **Settings** and enter:

- **API base URL**: the `/v1` base URL of your OpenAI-compatible API.
- **Model**: the model ID supported by the selected API.
- **API key**: optional for local APIs; required by providers that need one.
- **Temperature**, **max response tokens**, and an optional **system prompt**.

No credentials, API keys, model IDs, or provider endpoints are hardcoded.

Settings are stored in a `.env` file in the project root. Gaia creates it automatically on first run, and updates it when you save settings in the UI:

```dotenv
GAIA_BASE_URL="https://your-provider.example/v1"
GAIA_MODEL="your-model-id"
GAIA_API_KEY="your-api-key"
GAIA_TEMPERATURE="0.7"
GAIA_MAX_TOKENS="1024"
GAIA_SYSTEM_PROMPT=""
```

You can edit `.env` directly or provide the same variables in your shell. Environment variables set in the shell override values from `.env` and are never written to disk or returned to the browser.

The saved API key lives in `.env` in plain text and is never returned to the browser after saving. Do not use Gaia on a shared Windows account if that is a concern. Chat history stays in the current browser session and is not saved by Gaia.

Gaia uses the standard `POST /chat/completions` endpoint under the configured API base URL.

Assistant replies display common Markdown formatting, code blocks, tables, links, and images. Images load only from HTTP(S) URLs or embedded PNG, JPEG, GIF, WebP, and AVIF data; external images are requested from their source host without a referrer. Raw HTML and unsafe link/image schemes are not activated.

## Build a release

The release version is stored in `VERSION`. Run `python build_release.py` to create `release_build/Gaia-v<version>.zip` and its SHA-256 checksum. The archive contains only the app files, README, and license; it excludes Git metadata, settings, and user data. Pushing a matching `v<version>` tag runs the GitHub Actions workflow, builds the release assets, and publishes a GitHub Release.

## Updates

The standalone updater is `GaiaUpdater.py`, alongside `Start Gaia.bat`. Gaia checks the latest stable GitHub Release when it starts and when you ask it to check in Settings. It downloads the versioned ZIP and its SHA-256 checksum from the GitHub Releases API; Git is not required, and ZIP-installed copies can update too. If an update is available, you can choose **Update Gaia** or dismiss the notice. Updates are never installed automatically.

Before updating, Gaia verifies the release ZIP against its checksum and backs up replaced app files under `Data/updates/backups/`. Your `.env` settings and existing files in `Data/` are not overwritten. Restart Gaia after an update to load the new files. Checking for updates requires an internet connection; you can also check again from **Settings**.
