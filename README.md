# Project Gaia

Project Gaia is a locally hosted AI gateway. It connects supported model providers to an OpenAI-compatible API and includes a browser-based control panel for managing providers, accounts, and settings.

The API listens on `http://127.0.0.1:5000` by default.

## Features

- OpenAI-compatible chat completions and model-list endpoints
- Provider and account management through the web control panel
- Add an OpenAI-compatible custom provider with encrypted API-key storage and model discovery
- Google account sign-in and browser-cookie import for supported providers
- Encrypted local credential storage
- Optional HTTPS tunnel for connecting from another device
- Windows, macOS, Linux, and Android through Termux

Available models and provider features depend on the current Gaia configuration and upstream provider availability. Check the control panel or `GET /v1/models` for the model IDs available to your installation.

## Requirements

- Python 3.10 or newer
- An internet connection for dependency installation and provider access
- Git is optional; the updater uses published GitHub releases

## Install and start

### Windows

1. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/). During setup, enable **Add Python to PATH**.
2. Download and extract the project ZIP, or clone the repository:
   ```powershell
   git clone https://github.com/JonesthemBones/Project-Gaia.git
   ```
3. Open the project folder and run `start.bat`.
4. Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.

### macOS and Linux

Install Python 3.10 or newer, then run:

```bash
git clone https://github.com/JonesthemBones/Project-Gaia.git
cd Project-Gaia
./start.sh
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser. On macOS, you can also launch `start.command` from Finder.

### Android (Termux)

Install Termux from [F-Droid](https://f-droid.org/packages/com.termux/), then run:

```bash
pkg update -y
pkg install -y python git
git clone https://github.com/JonesthemBones/Project-Gaia.git
cd Project-Gaia
./start.sh
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in the device browser.

On first launch, the start script sets up a Python virtual environment and installs the dependencies in `requirements.txt` if needed.

## Connect an API client

Configure your client to use:

| Setting | Value |
| --- | --- |
| API type | OpenAI-compatible |
| Base URL | `http://127.0.0.1:5000/v1` |
| API key | The gateway key configured in Gaia |
| Model | A model ID returned by `GET /v1/models` |

Chat completions are available at `POST /v1/chat/completions`. For example:

```bash
curl http://127.0.0.1:5000/v1/chat/completions \
  -H "Authorization: Bearer YOUR_GAIA_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "MODEL_ID",
    "messages": [
      {"role": "user", "content": "Hello"}
    ]
  }'
```

Replace `YOUR_GAIA_KEY` and `MODEL_ID` with values from your Gaia configuration. The key is used to protect access when connecting over a network or tunnel.

## Provider accounts

Manage provider connections in the control panel. For supported Google-backed providers, you can use the browser sign-in flow or import an existing browser session where available. Some providers may offer guest access.

You can also use the command line:

```bash
./start.sh login
./start.sh autofetch gemini
./start.sh status
```

On Windows, use `start.bat` instead of `./start.sh`:

```text
start.bat login
start.bat autofetch gemini
start.bat status
```

Credentials and application data are stored locally. Back up the Gaia data directory before reinstalling or moving the application.

### Custom OpenAI-compatible provider

In the playground, open the settings control and choose **Custom Provider**. Enter the provider name and API base URL (for example, `https://api.example.com/v1`), then save. Enter an API key if the endpoint requires one; Gaia encrypts it in its local credential database. Use **Fetch Models** to load IDs from the provider's `/models` endpoint, or enter model IDs manually, then save again. The resulting models appear under **Custom** in the model picker and are routed to that provider's `/chat/completions` endpoint.

## Access from another device

Gaia listens on the local machine by default. To access it remotely, start the optional tunnel from the control panel or run:

```bash
./start.sh tunnel start
```

Use the generated HTTPS address as the API base URL, appending `/v1` as needed. A tunnel makes the service reachable outside your device: protect it with the Gaia gateway key, share the URL carefully, and stop the tunnel when it is no longer needed.

## Updates

The updater checks the GitHub Releases API and installs the latest published stable release from its source archive. It works for both Git checkouts and downloaded ZIP installations; Git is not required. Gaia checks for a release at startup and updates automatically when a newer release is available. Use `--no-update` to skip the startup check.

Check for and install a release manually with:

```bash
./start.sh update
```

On Windows:

```text
start.bat update
```

The updater preserves local databases, credentials, virtual environments, and local binaries. Restart Gaia after an update to load the updated Python code. A release must be published before the updater can install it.

## Troubleshooting

- **Python is not found:** Install Python 3.10 or newer and ensure it is available on your PATH.
- **The service cannot start because the port is busy:** Stop the other process using port `5000`, then run `./start.sh restart` or `start.bat restart`.
- **A model is unavailable:** Check the model list in the control panel or query `GET /v1/models`, and verify that the required provider account is connected.
- **A remote client cannot connect:** Confirm that the tunnel or network access is configured, use the correct base URL, and provide the gateway key.
- **An update does not work:** Check your connection to GitHub and confirm that the repository has a published stable release.

## Handy commands

| Action | macOS / Linux / Termux | Windows |
| --- | --- | --- |
| Start Gaia | `./start.sh` | `start.bat` |
| Check status | `./start.sh status` | `start.bat status` |
| Sign in | `./start.sh login` | `start.bat login` |
| Start tunnel | `./start.sh tunnel start` | `start.bat tunnel start` |
| Stop tunnel | `./start.sh tunnel stop` | `start.bat tunnel stop` |
| Restart Gaia | `./start.sh restart` | `start.bat restart` |
| Update from the latest GitHub release | `./start.sh update` | `start.bat update` |

## License

Project Gaia is licensed under the MIT License.
