# Voicee

Turn text into natural speech on your own computer. Voicee is a voiceover studio with a simple web
app, and an API that your other apps can use, including live voice chat and AI callers.

It runs [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), a small and fast open model.
Your text never leaves your machine.

- 54 voices in 8 languages, with previews, favorites and voice mixing
- Speed, paragraph pauses, saved presets and a pronunciation dictionary
- Long scripts and batches that continue after a restart
- MP3, WAV, FLAC, Opus and AAC
- An API that works with OpenAI speech clients
- Realtime streaming with interruption, in PCM or phone formats

## Start

You need Windows, Linux or macOS, and about 8 GB of free disk space with an NVIDIA GPU, or 4 GB without.

**Windows:** download or clone this repository, then double-click `start.bat`.

**Linux and macOS:**

```bash
git clone https://github.com/FlyToRakib/voicee.git
cd voicee
./start.sh
```

The first run installs everything and downloads the model. After that, the same command just starts
Voicee and opens http://127.0.0.1:8880. Press `Ctrl+C` to stop it.

To use the CPU even if you have an NVIDIA GPU, run `start.bat -Cpu` or `./start.sh --cpu`.

## Use the API

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8880/v1", api_key="local")

with client.audio.speech.with_streaming_response.create(
    model="kokoro", voice="af_heart", input="Welcome to Voicee.", speed=1.04
) as response:
    response.stream_to_file("welcome.mp3")
```

| For | Use | Example |
|---|---|---|
| Short audio | `POST /v1/audio/speech` | [generate.py](examples/generate.py) |
| Long scripts and batches | `POST /v1/jobs` | [long_script.py](examples/long_script.py) |
| Voice chat and AI callers | WebSocket `/v1/realtime/speech` | [realtime.py](examples/realtime.py) |

The API page in the app has more examples and a live test. The full reference is at
http://127.0.0.1:8880/docs, and the realtime messages are described in [docs/voicee.md](docs/voicee.md#realtime-websocket).

Voicee is the voice of an AI caller. Speech recognition and the AI's replies come from your own app.

## Host it

By default only your own computer can connect, and no key is needed. As soon as Voicee listens on a
network address, **API keys are required**, and the first admin key is printed at startup.

```bash
docker compose -f docker/compose.yml up -d
docker compose -f docker/compose.yml logs
```

For an NVIDIA GPU, use `docker compose -f docker/compose.yml --profile gpu up -d gpu`.

For a public server, put a reverse proxy with HTTPS and WebSocket support in front. Give your apps
"Speech only" keys, which cannot read your history or change settings.

## Settings

Set these as environment variables, or in a `.env` file in this folder.

| Variable | Default | Purpose |
|---|---|---|
| `VOICEE_HOST` | `127.0.0.1` | Address to listen on. `0.0.0.0` allows other computers |
| `VOICEE_PORT` | `8880` | Port |
| `VOICEE_DEVICE` | `auto` | `auto`, `cuda` or `cpu` |
| `VOICEE_DATA_DIR` | `./data` | Audio, history and models |
| `VOICEE_REQUIRE_API_KEY` | `false` | Require keys on this computer too |
| `VOICEE_ALLOWED_ORIGINS` | none | Websites that may call the API, separated by commas |
| `VOICEE_ALLOWED_HOSTS` | none | Extra host names, when keys are off |
| `VOICEE_MAX_REALTIME_SESSIONS` | `16` | Realtime connections at once |
| `VOICEE_RATE_LIMIT` | off, or 120 with keys | Requests per minute for each key |

All of them are in [config.py](server/voicee/config.py).

## Problems

- **The model could not start:** the reason is in `data/logs/kokoro.log`.
- **Port already in use:** Voicee may already be running. Otherwise set `VOICEE_PORT`.
- **Lost the admin key:** run `python -m voicee create-key NAME --role admin` with the Python in `server/.venv`.
- **Speech is slow:** check Settings. If it says "the processor", no usable NVIDIA GPU was found.

## Develop

```bash
cd server && uv sync && uv run pytest -n auto --dist worksteal
cd web && pnpm install && pnpm run build && pnpm test
```

Tests use a built-in tone generator, so they need no GPU or model. For live UI changes, start Voicee
and run `pnpm dev` in `web`. The design is explained in [docs/voicee.md](docs/voicee.md).

## License

Voicee's own code is [Apache 2.0](LICENSE), and so are Kokoro's weights. Kokoro's text processing uses
`phonemizer-fork` and eSpeak NG, which are GPL 3.0. This does not limit the audio you make. If you
redistribute a bundle that contains them, such as a Docker image, GPL terms apply to that bundle. See
[docs/licenses.md](docs/licenses.md).
