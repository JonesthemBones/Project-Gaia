<h1 align="center">
  <img src="logo.svg" alt="" width="76" align="absmiddle" />
  &nbsp;Project Gaia
</h1>

<p align="center">
  <strong>A local-first worldbuilding tool, powered by the AI models you choose.</strong><br />
  Dream up places, histories, characters, and stories with the models you choose.
</p>

<p align="center">
  <a href="#build-your-world">Build your world</a> ·
  <a href="#get-started">Get started</a> ·
  <a href="#connect-a-client">Connect a client</a> ·
  <a href="#privacy-and-your-data">Privacy &amp; data</a>
</p>

---

Gaia brings your creative conversations and AI models into one workspace that runs on your own machine. Keep separate ideas in persistent chats, move between model providers, and turn replies into previewable artifacts—all while keeping control of your local setup.

## Build your world

| | |
| --- | --- |
| 🌍 **Create through conversation** | Explore settings, cultures, timelines, characters, and plot ideas in dedicated chats. Your conversations are saved locally, ready when you return. |
| 💬 **Manage every thread** | Search, rename, pin chats to keep them at the top, archive or restore them, and permanently delete chats with confirmation. |
| 🧠 **Choose your AI** | Connect supported providers or add an OpenAI-compatible provider with your own models. Availability depends on your accounts and provider access. |
| 🛠️ **Bring ideas to life** | Ask for interactive artifacts and open generated work in Gaia's preview-and-code workspace. |
| 🔌 **Use your own tools** | Connect other OpenAI-compatible clients to Gaia's local API gateway. |
| 🔐 **Stay in control** | Gaia runs locally. Credentials and sensitive settings are encrypted in its local store. |

## Get started

### Requirements

- Python 3.10 or newer
- Internet access to install dependencies and connect to AI providers
- Git is optional; the updater checks published GitHub releases

### Install and launch

Clone the repository, or download and extract a ZIP:

```bash
git clone https://github.com/JonesthemBones/Project-Gaia.git
cd Project-Gaia
```

| Platform | Launch |
| --- | --- |
| Windows | Run `start.bat` |
| macOS / Linux | Run `./start.sh` |
| Android (Termux) | Install Python and Git, then run `./start.sh` |

On first launch, Gaia creates a virtual environment and installs the dependencies in `requirements.txt` if needed. Then open **[http://127.0.0.1:5000](http://127.0.0.1:5000)**.

<details>
  <summary>Android (Termux) setup</summary>

  ```bash
  pkg update -y
  pkg install -y python git
  git clone https://github.com/JonesthemBones/Project-Gaia.git
  cd Project-Gaia
  ./start.sh
  ```
</details>

### Start your first world

1. Open **Chats** and create a conversation for an idea you want to explore.
2. Choose an available model and start sketching—try a setting, a character, a historical turning point, or a scene.
3. Create another chat whenever you want to develop a different thread without losing the first.

## Connect a client

Gaia also works as an OpenAI-compatible API gateway:

| Setting | Value |
| --- | --- |
| Base URL | `http://127.0.0.1:5000/v1` |
| API key | The gateway key configured in Gaia |
| Model | Any ID returned by `GET /v1/models` |

Chat completions are available at `POST /v1/chat/completions`:

```bash
curl http://127.0.0.1:5000/v1/chat/completions \
  -H "Authorization: Bearer YOUR_GAIA_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "MODEL_ID",
    "messages": [
      {"role": "user", "content": "Help me imagine a city built inside a dormant volcano."}
    ]
  }'
```

Replace `YOUR_GAIA_KEY` and `MODEL_ID` with values from your Gaia setup. The gateway key protects access when connecting over a network or tunnel.

## Connect model providers

Manage provider accounts from Gaia's control panel. For supported Google-backed providers, sign in through the browser or import an existing browser session where available. Some providers may also offer guest access.

To add an OpenAI-compatible provider, open **Chats → Settings → Custom Provider**. Enter its name and API base URL, add an API key if required, and save. Use **Fetch Models** to discover model IDs from the provider's `/models` endpoint, or enter them manually. Gaia encrypts saved API keys; custom models appear in the chat model picker.

## Access Gaia from another device

Gaia listens on your local machine by default. To connect from another device, start the optional HTTPS tunnel from the control panel or run:

```bash
./start.sh tunnel start
```

Use the generated HTTPS address as the API base URL, appending `/v1` for API clients. A tunnel makes Gaia reachable outside your device: protect it with the gateway key, share the address carefully, and stop the tunnel when you are done.

## Privacy and your data

- Gaia's database and application data live under `gaia/data/`.
- Chat histories are stored locally in the database. Back up the data directory if you want to keep them when moving or reinstalling Gaia.
- Credentials and sensitive settings are encrypted in the local credential store. Treat backups as sensitive.
- Providers still process prompts sent to them; check the provider's privacy terms when choosing a model.

## Handy commands

| Action | macOS / Linux / Termux | Windows |
| --- | --- | --- |
| Start Gaia | `./start.sh` | `start.bat` |
| Check status | `./start.sh status` | `start.bat status` |
| Sign in | `./start.sh login` | `start.bat login` |
| Fetch Gemini accounts | `./start.sh autofetch gemini` | `start.bat autofetch gemini` |
| Start tunnel | `./start.sh tunnel start` | `start.bat tunnel start` |
| Stop tunnel | `./start.sh tunnel stop` | `start.bat tunnel stop` |
| Restart Gaia | `./start.sh restart` | `start.bat restart` |
| Install latest release | `./start.sh update` | `start.bat update` |

On macOS, you can also launch `start.command` from Finder. Add `--no-update` when starting Gaia to skip its automatic release check.

## Troubleshooting

- **Python is not found:** Install Python 3.10 or newer and make sure it is available on your PATH.
- **Port 5000 is busy:** Stop the other service using it, then restart Gaia.
- **A model is unavailable:** Check `GET /v1/models` and confirm the required provider account is connected.
- **A remote device cannot connect:** Check that the tunnel is online, use its HTTPS address, and provide the gateway key.
- **An update does not work:** Check your internet connection and whether a newer stable GitHub release is available.

## License

Project Gaia is licensed under the [MIT License](LICENSE).
