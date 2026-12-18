from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
APP_DIR = ROOT_DIR / "App"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
from GaiaUpdater import UpdateError, apply_update, check_for_updates


ENV_PATH = ROOT_DIR / ".env"
LEGACY_CONFIG_PATH = ROOT_DIR / "Data" / "config.json"
CONFIG_LOCK = threading.Lock()
MAX_REQUEST_BYTES = 1_000_000
MAX_RESPONSE_BYTES = 4_000_000

DEFAULT_CONFIG = {
    "base_url": "",
    "model": "",
    "api_key": "",
    "temperature": 0.7,
    "max_tokens": 1024,
    "system_prompt": "",
}

ENV_KEYS = {
    "base_url": "GAIA_BASE_URL",
    "model": "GAIA_MODEL",
    "api_key": "GAIA_API_KEY",
    "temperature": "GAIA_TEMPERATURE",
    "max_tokens": "GAIA_MAX_TOKENS",
    "system_prompt": "GAIA_SYSTEM_PROMPT",
}

ENV_HEADER = (
    "# Gaia configuration\n"
    "# Generated automatically by Gaia. Edits made in Settings are saved here.\n"
)


class ClientError(ValueError):
    pass


def _parse_env_value(raw_value: str) -> str:
    value = raw_value.strip()
    if not value:
        return ""
    if value.startswith('"'):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = value.strip('"')
        return parsed if isinstance(parsed, str) else ""
    if len(value) >= 2 and value.startswith("'") and value.endswith("'"):
        return value[1:-1]
    for marker in (" #", "\t#"):
        if marker in value:
            value = value.split(marker, 1)[0].rstrip()
    return value


def parse_env(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[len("export "):].lstrip()
        if "=" not in stripped:
            continue
        key, raw_value = stripped.split("=", 1)
        key = key.strip()
        if key:
            values[key] = _parse_env_value(raw_value)
    return values


def _encode_env_value(value: object) -> str:
    return json.dumps(str(value))


def render_env(existing_text: str, values: dict[str, object], new_file: bool = False) -> str:
    by_key = {ENV_KEYS[field]: value for field, value in values.items()}
    lines = existing_text.splitlines() if existing_text else []
    output: list[str] = []
    seen: set[str] = set()

    for line in lines:
        stripped = line.strip()
        candidate = stripped[len("export "):].lstrip() if stripped.startswith("export ") else stripped
        key = candidate.split("=", 1)[0].strip() if "=" in candidate and not candidate.startswith("#") else ""
        if key in by_key:
            if key in seen:
                continue
            output.append(f"{key}={_encode_env_value(by_key[key])}")
            seen.add(key)
        else:
            output.append(line)

    missing = [f"{key}={_encode_env_value(value)}" for key, value in by_key.items() if key not in seen]
    if missing:
        if output and output[-1].strip():
            output.append("")
        output.extend(missing)

    text = "\n".join(output).rstrip("\n") + "\n"
    if new_file:
        text = ENV_HEADER + "\n" + text
    return text


def _read_legacy_config() -> dict:
    config = DEFAULT_CONFIG.copy()
    if LEGACY_CONFIG_PATH.exists():
        try:
            saved = json.loads(LEGACY_CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            saved = None
        if isinstance(saved, dict):
            config.update({key: saved[key] for key in DEFAULT_CONFIG if key in saved})
    return config


def _write_env_text(text: str) -> None:
    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = ENV_PATH.with_name(ENV_PATH.name + ".tmp")
    temporary_path.write_text(text, encoding="utf-8")
    temporary_path.replace(ENV_PATH)


def ensure_env_file() -> str:
    with CONFIG_LOCK:
        if ENV_PATH.exists():
            return ENV_PATH.read_text(encoding="utf-8")
        text = render_env("", _read_legacy_config(), new_file=True)
        _write_env_text(text)
        return text


def _coerce_config(env_values: dict[str, str]) -> dict:
    config = DEFAULT_CONFIG.copy()
    for field, env_name in ENV_KEYS.items():
        if env_name not in env_values:
            continue
        raw = env_values[env_name]
        if field == "temperature":
            try:
                config[field] = float(raw)
            except ValueError:
                pass
        elif field == "max_tokens":
            try:
                config[field] = int(raw)
            except ValueError:
                pass
        else:
            config[field] = raw
    return config


def load_config() -> dict:
    text = ensure_env_file()
    config = _coerce_config(parse_env(text))

    for field, env_name in ENV_KEYS.items():
        env_value = os.environ.get(env_name, "").strip()
        if not env_value:
            continue
        if field in ("temperature", "max_tokens"):
            try:
                config[field] = float(env_value) if field == "temperature" else int(env_value)
            except ValueError:
                continue
        else:
            config[field] = env_value
    return config


def public_config() -> dict:
    config = load_config()
    return {
        "base_url": config["base_url"],
        "model": config["model"],
        "has_api_key": bool(config["api_key"]),
        "temperature": config["temperature"],
        "max_tokens": config["max_tokens"],
        "system_prompt": config["system_prompt"],
    }


def validate_config(payload: dict) -> dict:
    base_url = payload.get("base_url", DEFAULT_CONFIG["base_url"])
    model = payload.get("model", "")
    system_prompt = payload.get("system_prompt", "")
    temperature = payload.get("temperature", DEFAULT_CONFIG["temperature"])
    max_tokens = payload.get("max_tokens", DEFAULT_CONFIG["max_tokens"])

    if not isinstance(base_url, str):
        raise ClientError("API base URL must be text.")
    base_url = base_url.strip().rstrip("/")
    parsed_url = urlsplit(base_url)
    if (
        parsed_url.scheme not in ("http", "https")
        or not parsed_url.netloc
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise ClientError("Enter a valid HTTP(S) API base URL, such as http://localhost:5000/v1.")

    if not isinstance(model, str) or not model.strip():
        raise ClientError("Model is required.")
    if not isinstance(system_prompt, str):
        raise ClientError("System prompt must be text.")
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)):
        raise ClientError("Temperature must be a number between 0 and 2.")
    if not 0 <= temperature <= 2:
        raise ClientError("Temperature must be a number between 0 and 2.")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int):
        raise ClientError("Maximum response tokens must be a whole number between 1 and 32768.")
    if not 1 <= max_tokens <= 32768:
        raise ClientError("Maximum response tokens must be a whole number between 1 and 32768.")

    return {
        "base_url": base_url,
        "model": model.strip(),
        "temperature": float(temperature),
        "max_tokens": max_tokens,
        "system_prompt": system_prompt,
    }


def save_config(payload: dict) -> dict:
    updated = validate_config(payload)
    with CONFIG_LOCK:
        existing_text = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
        existing = _coerce_config(parse_env(existing_text))

        key = payload.get("api_key", "")
        if not isinstance(key, str):
            raise ClientError("API key must be text.")
        if payload.get("clear_api_key") is True:
            existing["api_key"] = ""
        elif key.strip():
            existing["api_key"] = key.strip()
        existing.update(updated)

        text = render_env(existing_text, existing, new_file=not existing_text)
        _write_env_text(text)
    return public_config()


def completion_endpoint(base_url: str) -> str:
    base_url = base_url.rstrip("/")
    if base_url.endswith("/chat/completions"):
        return base_url
    return base_url + "/chat/completions"


def _image_reference(image: object) -> Optional[str]:
    if isinstance(image, str):
        return image
    if not isinstance(image, dict):
        return None
    for key in ("url", "src"):
        if isinstance(image.get(key), str):
            return image[key]
    for key in ("image_url", "image", "source"):
        nested = image.get(key)
        if isinstance(nested, (dict, str)):
            return _image_reference(nested)
    image_data = image.get("data") or image.get("b64_json")
    if isinstance(image_data, str):
        mime_type = image.get("mime_type") or image.get("media_type") or "image/png"
        if mime_type not in (
            "image/avif",
            "image/gif",
            "image/jpeg",
            "image/png",
            "image/webp",
        ):
            raise ValueError("The model returned an unsupported image format.")
        return "data:{};base64,{}".format(mime_type, image_data)
    return None


def _image_markdown(image: object) -> str:
    reference = _image_reference(image)
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("The model returned an image without a displayable URL.")
    destination = quote(reference.strip(), safe=":/?#[]@!$&'()*+,;=%")
    return "![Image](<{}>)".format(destination)


def _format_completion_content(content: object, images: object = None) -> str:
    formatted = []
    if isinstance(content, str):
        formatted.append(content)
    elif isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                raise ValueError("The model returned an unsupported content block.")
            part_type = part.get("type")
            if part_type in ("text", "output_text") or (
                part_type is None and isinstance(part.get("text"), str)
            ):
                text = part.get("text")
                if not isinstance(text, str):
                    raise ValueError("The model returned an invalid text block.")
                formatted.append(text)
            elif part_type in ("image", "image_url") or any(
                key in part for key in ("image", "image_url", "url")
            ):
                image = (
                    part.get("image_url")
                    or part.get("image")
                    or part.get("url")
                    or part
                )
                formatted.append(_image_markdown(image))
            else:
                raise ValueError("The model returned an unsupported content block.")
    elif content is not None:
        raise ValueError("The model returned a non-text response.")

    if images is not None:
        if not isinstance(images, list):
            raise ValueError("The model returned an invalid image list.")
        formatted.extend(_image_markdown(image) for image in images)
    if not formatted:
        raise ValueError("The model returned a non-text response.")
    return "\n\n".join(formatted)


def request_completion(config: dict, messages: list[dict]) -> str:
    request_messages = list(messages)
    if config["system_prompt"].strip():
        request_messages.insert(
            0, {"role": "system", "content": config["system_prompt"]}
        )
    body = json.dumps(
        {
            "model": config["model"],
            "messages": request_messages,
            "temperature": config["temperature"],
            "max_tokens": config["max_tokens"],
            "stream": False,
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if config["api_key"]:
        headers["Authorization"] = "Bearer " + config["api_key"]

    request = Request(completion_endpoint(config["base_url"]), data=body, headers=headers)
    with urlopen(request, timeout=120) as response:
        response_body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(response_body) > MAX_RESPONSE_BYTES:
        raise ValueError("The model response exceeded the 4 MB limit.")

    try:
        result = json.loads(response_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("The model returned an invalid JSON response.") from error
    try:
        message = result["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("The model response did not contain a chat message.") from error
    if not isinstance(message, dict):
        raise ValueError("The model response did not contain a chat message.")
    return _format_completion_content(message.get("content"), message.get("images"))


def validate_messages(messages: object) -> list[dict]:
    if not isinstance(messages, list) or not messages:
        raise ClientError("Send at least one chat message.")
    validated = []
    for message in messages:
        if not isinstance(message, dict):
            raise ClientError("Chat messages must be objects.")
        role = message.get("role")
        content = message.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            raise ClientError("Each message needs a user or assistant role and text content.")
        validated.append({"role": role, "content": content})
    return validated


class GaiaHandler(BaseHTTPRequestHandler):
    server_version = "Gaia/1.0"

    def do_GET(self) -> None:
        if self.path == "/":
            self._send_file("Pages/index.html", "text/html; charset=utf-8")
        elif self.path == "/app.js":
            self._send_file("Interactions/app.js", "text/javascript; charset=utf-8")
        elif self.path == "/markdown.js":
            self._send_file("Interactions/markdown.js", "text/javascript; charset=utf-8")
        elif self.path == "/style.css":
            self._send_file("Styling/style.css", "text/css; charset=utf-8")
        elif self.path == "/api/config":
            try:
                self._send_json(200, public_config())
            except (OSError, ValueError, json.JSONDecodeError) as error:
                self._send_json(500, {"error": "Could not read configuration: " + str(error)})
        elif self.path == "/api/updates":
            try:
                self._send_json(200, check_for_updates())
            except UpdateError as error:
                self._send_json(502, {"error": str(error)})
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        try:
            payload = self._read_json()
            if self.path == "/api/config":
                self._send_json(200, save_config(payload))
            elif self.path == "/api/chat":
                messages = validate_messages(payload.get("messages"))
                answer = request_completion(load_config(), messages)
                self._send_json(200, {"content": answer})
            elif self.path == "/api/updates":
                self._send_json(200, apply_update())
            else:
                self._send_json(404, {"error": "Not found."})
        except UpdateError as error:
            self._send_json(502, {"error": str(error)})
        except ClientError as error:
            self._send_json(400, {"error": str(error)})
        except HTTPError as error:
            details = error.read(MAX_RESPONSE_BYTES).decode("utf-8", errors="replace")
            try:
                details_json = json.loads(details)
                message = details_json.get("error", {}).get("message", details)
            except (json.JSONDecodeError, AttributeError):
                message = details
            self._send_json(502, {"error": "Model API returned HTTP {}: {}".format(error.code, message)})
        except URLError as error:
            self._send_json(502, {"error": "Could not reach the model API: " + str(error.reason)})
        except TimeoutError:
            self._send_json(504, {"error": "The model API request timed out."})
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self._send_json(500, {"error": str(error)})

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ClientError("Invalid request length.") from error
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise ClientError("Request body must be between 1 byte and 1 MB.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ClientError("Request body must contain valid JSON.") from error
        if not isinstance(payload, dict):
            raise ClientError("Request body must be a JSON object.")
        return payload

    def _send_file(self, name: str, content_type: str) -> None:
        content = (APP_DIR / name).read_bytes()
        self.send_response(200)
        self._send_headers(content_type, len(content))
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, status: int, payload: dict) -> None:
        content = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self._send_headers("application/json; charset=utf-8", len(content))
        self.end_headers()
        self.wfile.write(content)

    def _send_headers(self, content_type: str, content_length: int) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        content_security_policy = (
            "default-src 'self'; connect-src 'self'; style-src 'self'; "
            "script-src 'self'; img-src 'self' data: http: https:"
        )
        self.send_header("Content-Security-Policy", content_security_policy)
        self.send_header("X-Frame-Options", "DENY")

    def log_message(self, format: str, *args: object) -> None:
        print("{} - {}".format(self.address_string(), format % args))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Gaia locally.")
    parser.add_argument("--port", type=int, default=8000, help="Local web UI port (default: 8000).")
    args = parser.parse_args()
    env_text = ensure_env_file()
    print("Configuration file ready at {}".format(ENV_PATH))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), GaiaHandler)
    print("Gaia is running at http://127.0.0.1:{}/".format(args.port))
    print("Connect to any OpenAI-compatible API in Settings.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Gaia.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
