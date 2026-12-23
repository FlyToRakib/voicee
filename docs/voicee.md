# Voicee: project plan and architecture

| | |
|---|---|
| **Status** | Version 0.1.0. Phases 0 to 5 are built. Phase 6 waits for approval. |
| **Last updated** | 2026-12-23 |
| **Repository** | https://github.com/FlyToRakib/voicee |
| **First model** | Kokoro-82M |

## 1. What Voicee is

Voicee is an open-source text-to-speech app that runs on your own computer. It has two faces over one speech engine:

1. **A studio UI** for making voiceovers: write text, pick a voice, adjust, listen, download.
2. **An API** that other applications call, both for finished audio files and for low-latency streaming in voice chat and AI callers.

It starts with Kokoro-82M and is built so that more models can be added without rewriting the UI or the API.

### Goals

- Set up with one command, with no manual model download.
- Every generation setting available in both the UI and the API.
- Long scripts work reliably, and a crash or restart does not lose finished work.
- Audio starts quickly enough for live conversation.
- Text and audio stay on the machine. Internet is needed only to install and to download models.
- Local first, with a clear path to hosting later.

### Not included

- **Speech recognition and AI replies.** In an AI caller, your other app handles listening and thinking. It sends text to Voicee and gets speech back.
- **Phone line connection.** Voicee outputs phone-ready audio, but does not connect to phone providers itself.
- **Training or fine-tuning models.**
- **User accounts, teams and billing.** These can be reconsidered if Voicee is hosted for the public.

## 2. Key decisions

| Area | Decision | Why |
|---|---|---|
| Backend | Python 3.12, FastAPI | Kokoro's package supports Python 3.10 to 3.12. FastAPI covers HTTP, WebSocket and automatic API docs. |
| Frontend | React, TypeScript, Vite, Tailwind CSS, Radix | Accessible building blocks, styled in our own repo. |
| Speech engine | Official `kokoro` package on PyTorch | The reference implementation, running on NVIDIA GPU or CPU. |
| Engine isolation | Each model runs in its own process with its own Python environment | A model crash cannot take down the app, and future models have conflicting requirements (CosyVoice's install uses Python 3.10). |
| Storage | SQLite plus audio files on disk | No database server to install. |
| Audio encoding | PyAV | Its packages include the FFmpeg libraries, so users do not install FFmpeg. |
| Package management | `uv` for Python, `pnpm` for the frontend | Fast installs with locked versions. |
| API style | OpenAI-compatible speech endpoint, plus our own WebSocket | Many tools already support the OpenAI format. |
| Delivery | One local server hosts both UI and API | One address, one thing to start. |

**About OpenAI compatibility:** OpenAI's documentation says its current speech models are scheduled to shut down on January 6, 2027. That affects its hosted models, not Voicee. We adopt the request format because existing tools use it, and our WebSocket API does not depend on it.

## 3. Features

### Version 1: studio UI

- Text editor with character count, estimated duration, and import from `.txt` and `.md`
- Voice browser: filter by language and gender, sorted by quality, with previews and favorites
- Speed control from 0.5x to 2.0x in 0.01 steps
- Pause length between paragraphs
- Voice blending: mix two voices by percentage
- Pronunciation dictionary, for names and brand terms
- Output: MP3, WAV, FLAC, Opus, AAC
- Waveform player that begins playing before a long generation finishes
- Progress, cancel and retry
- History: search, replay, reuse settings, download, delete
- Saved presets
- Batch generation from multiple text blocks or a CSV file
- API page: create keys, copy code examples, try requests
- Settings: device, storage location, history retention, light or dark theme

**Default preset:** voice `af_heart`, speed `1.04`, format MP3.

### Version 1: API

- Finished-file generation
- Streaming over HTTP
- Two-way realtime streaming over WebSocket, with interruption support
- Background jobs for long scripts
- Voice and model listing, health and metrics

### Later

- More models (section 10)
- Voice cloning, for models that support it
- Subtitles (SRT and VTT)
- Multi-speaker scripts
- Desktop installer
- Webhooks on job completion

## 4. Kokoro-82M

| Property | Value |
|---|---|
| License | Apache 2.0 for the model weights |
| Size | 82 million parameters |
| Output | 24,000 Hz mono |
| Voices | 54 |
| Languages | 8 (9 language codes, because English has two) |
| Bangla | Not supported |
| Voice cloning | Not supported |

### Voices

| Code | Language | Female | Male |
|---|---|---|---|
| `a` | American English | `af_heart` `af_alloy` `af_aoede` `af_bella` `af_jessica` `af_kore` `af_nicole` `af_nova` `af_river` `af_sarah` `af_sky` | `am_adam` `am_echo` `am_eric` `am_fenrir` `am_liam` `am_michael` `am_onyx` `am_puck` `am_santa` |
| `b` | British English | `bf_alice` `bf_emma` `bf_isabella` `bf_lily` | `bm_daniel` `bm_fable` `bm_george` `bm_lewis` |
| `j` | Japanese | `jf_alpha` `jf_gongitsune` `jf_nezumi` `jf_tebukuro` | `jm_kumo` |
| `z` | Mandarin Chinese | `zf_xiaobei` `zf_xiaoni` `zf_xiaoxiao` `zf_xiaoyi` | `zm_yunjian` `zm_yunxi` `zm_yunxia` `zm_yunyang` |
| `e` | Spanish | `ef_dora` | `em_alex` `em_santa` |
| `f` | French | `ff_siwis` | none |
| `h` | Hindi | `hf_alpha` `hf_beta` | `hm_omega` `hm_psi` |
| `i` | Italian | `if_sara` | `im_nicola` |
| `p` | Brazilian Portuguese | `pf_dora` | `pm_alex` `pm_santa` |

Quality varies. The model's authors grade `af_heart` A and `af_bella` A-, while `am_adam` is F+. The strongest American male voices (`am_fenrir`, `am_michael`, `am_puck`) are graded C+. The UI turns grades into plain words (Best, Great, Good, Fair, Basic) and lists the best voices first.

### Behavior the design must handle

- Most voices sound best at **100 to 200 tokens** per generation (tokens here are phoneme units, not words). The limit is about 500.
- Very short text, especially under 10 to 20 tokens, can sound weak.
- Text over about 400 tokens can sound rushed.
- Kokoro returns audio one text chunk at a time, not continuously within a chunk. **Streaming therefore depends on splitting text well**, with a short first chunk.

## 5. Architecture

```mermaid
flowchart TB
    UI["Studio UI<br/>React"]
    APPS["Your other apps<br/>voice chat, AI caller, automation"]

    subgraph SERVER["Voicee server (FastAPI)"]
        API["HTTP and WebSocket API<br/>validation, keys, limits"]
        SVC["Speech service<br/>text cleanup, chunking, audio assembly"]
        SCHED["Scheduler<br/>realtime first, jobs second"]
        REG["Engine registry"]
        AUDIO["Audio pipeline<br/>resample, encode"]
    end

    subgraph ENGINES["Engine processes"]
        KOKORO["Kokoro worker"]
        FUTURE["Future workers"]
    end

    DB[("SQLite<br/>history, jobs, presets, keys")]
    FILES[("Audio files")]

    UI --> API
    APPS --> API
    API --> SVC
    SVC --> SCHED
    SCHED --> REG
    REG --> KOKORO
    REG -.-> FUTURE
    KOKORO --> AUDIO
    AUDIO --> API
    AUDIO --> FILES
    SVC --> DB
```

### Responsibilities

| Component | Does | Does not |
|---|---|---|
| API layer | Validates requests, checks keys, streams responses | Know anything about Kokoro |
| Speech service | Prepares text, plans chunks, joins audio, records history | Load models |
| Scheduler | Orders work, enforces limits, handles cancellation | Change text or audio |
| Engine registry | Starts, monitors and restarts workers | Run inference |
| Engine worker | Loads one model, turns a text chunk into audio | Touch the database or network API |
| Audio pipeline | Resamples and encodes | Choose voices or settings |

### Engine contract

An engine is a folder in `engines/` with its own Python environment and two parts:

1. **`engine.json`**, the manifest: name, license, sample rate, languages, chunk sizes, voices, voice aliases and capabilities such as speed range and blending. The server reads this without starting the engine, so voices can be browsed while the model loads.
2. **A worker module** that loads the model and answers requests.

The server and worker exchange small binary messages over standard input and output, so no extra network port is opened. Each message is a JSON header and an optional audio payload.

| Direction | Message | Meaning |
|---|---|---|
| Worker | `status` | Downloading (with progress), loading or warming |
| Worker | `ready` | Model loaded, with the device in use |
| Worker | `fatal` | Could not start, with the reason |
| Server | `synthesize` | Text, voice weights, speed and language |
| Worker | `audio`, `done`, `error` | The answer to a request |

The worker keeps the real input and output to itself, so a library that prints cannot corrupt messages. It exits at once when the server goes away.

## 6. How generation works

### Text preparation

1. Normalize whitespace, quotes and unsupported characters.
2. Apply the pronunciation dictionary.
3. Split into paragraphs, then sentences, without breaking on abbreviations, decimals or URLs.
4. Group sentences into chunks near the engine's preferred size, and split oversized sentences at commas or clauses.
5. In realtime mode, keep the first chunk short so audio starts sooner.

### Finished files and jobs

```mermaid
sequenceDiagram
    participant C as UI or app
    participant S as Voicee server
    participant W as Kokoro worker
    C->>S: Create job
    S->>S: Save job, plan chunks
    S-->>C: Job ID
    loop Each chunk
        S->>W: Text chunk
        W-->>S: Audio
        S->>S: Save chunk
        S-->>C: Progress
    end
    S->>S: Join and encode
    S-->>C: Completed, file ready
```

Finished chunks are saved, so an interrupted job resumes at the first missing chunk. The final file is written under a temporary name and renamed when complete, so a partial file never appears finished.

### Realtime voice

```mermaid
sequenceDiagram
    participant A as Voice app
    participant S as Voicee server
    participant W as Kokoro worker
    A->>S: start (voice, speed, format)
    S-->>A: ready
    A->>S: text "Hello, how can"
    A->>S: text " I help you today?"
    S->>W: First complete phrase
    W-->>S: Audio
    S-->>A: Audio frames
    Note over A: Caller interrupts
    A->>S: cancel
    S-->>A: cancelled, no more audio
```

Text can be sent word by word as an AI model produces it. Voicee waits for a speakable phrase, then generates it.

When a caller interrupts, the server immediately drops queued text and stops sending audio. A chunk already on the GPU finishes, but its audio is discarded. The client must also clear its own playback buffer.

### Scheduling

- One inference at a time per GPU worker in version 1. More parallelism is added only if measurements show a benefit.
- Realtime requests go before voiceover jobs. A long job yields between chunks.
- Jobs wait in a saved queue. Realtime requests use a small bounded queue and get a clear "busy" error when it is full, rather than arriving late.
- Slow clients have a bounded send buffer, so they cannot exhaust memory.

## 7. API

Base address: `http://127.0.0.1:8880`. Interactive documentation: `/docs`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/audio/speech` | Generate speech, OpenAI-compatible |
| GET | `/v1/models` | List models |
| GET | `/v1/voices` | List voices, with filters |
| GET | `/v1/voices/{id}/preview` | Short sample |
| GET | `/v1/engines` | Capabilities and status |
| POST | `/v1/engines/{id}/restart` | Restart a failed model |
| WS | `/v1/realtime/speech` | Two-way realtime streaming |
| POST | `/v1/realtime/tokens` | Short-lived token for browser clients |
| POST | `/v1/jobs` | Create a long or batch job |
| GET | `/v1/jobs`, `/v1/jobs/{id}` | Status and progress |
| GET | `/v1/jobs/{id}/events` | Live progress (server-sent events) |
| GET | `/v1/jobs/{id}/audio` | MP3 that plays while the job is still running |
| POST | `/v1/jobs/{id}/cancel`, `/v1/jobs/{id}/retry` | Cancel, or try again |
| GET | `/v1/batches/{id}/download` | All files of a batch as a ZIP |
| GET | `/v1/generations` | History |
| GET | `/v1/generations/{id}/audio` | Download audio |
| DELETE | `/v1/generations/{id}` | Delete an entry and its audio |
| PATCH | `/v1/generations/{id}` | Rename |
| GET, POST, DELETE | `/v1/presets`, `/v1/dictionary`, `/v1/keys` | Manage presets, pronunciations and keys |
| GET, PATCH | `/v1/system`, `/v1/settings` | Status and settings |
| GET | `/health/live`, `/health/ready` | Process running, model ready |
| GET | `/metrics` | Prometheus metrics |

### Generate speech

```http
POST /v1/audio/speech
Content-Type: application/json

{
  "model": "kokoro",
  "voice": "af_heart",
  "input": "Welcome to Voicee.",
  "speed": 1.04,
  "response_format": "mp3"
}
```

- Formats: `mp3`, `opus`, `aac`, `flac`, `wav`, `pcm`. The default is `mp3`.
- `speed` accepts 0.25 to 4.0 for compatibility. The UI limits it to 0.5 to 2.0, where results are more likely to sound natural.
- The response is sent as it is generated. `pcm` is best for low latency.
- `stream_format: "sse"` returns audio as server-sent events.
- OpenAI voice names such as `alloy` map to configurable Kokoro voices.
- Text above the direct-request limit (default 4,096 characters, configurable) returns an error pointing to `/v1/jobs`.
- Unsupported options return a clear error instead of being ignored.

Existing OpenAI clients need only a new base address:

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8880/v1", api_key="local")

with client.audio.speech.with_streaming_response.create(
    model="kokoro",
    voice="af_heart",
    input="Welcome to Voicee.",
    speed=1.04,
) as response:
    response.stream_to_file("welcome.mp3")
```

### Realtime WebSocket

Control messages are JSON. Audio is sent as binary frames, which avoids the size overhead of base64.

| Direction | Message | Meaning |
|---|---|---|
| Client | `{"type":"start","voice":"af_heart","speed":1.04,"format":"pcm_s16le","sample_rate":24000}` | Configure the session |
| Client | `{"type":"text","utterance_id":"u1","text":"Hello"}` | Add text |
| Client | `{"type":"flush","utterance_id":"u1"}` | No more text, speak what remains |
| Client | `{"type":"cancel","utterance_id":"u1"}` | Interrupt |
| Client | `{"type":"ping"}` | Keep the connection open. The server answers `pong` |
| Client | `{"type":"close"}` | End the session |
| Server | `{"type":"ready"}` | Session accepted |
| Server | `{"type":"audio_start","utterance_id":"u1"}` | Following binary frames belong to `u1` |
| Server | binary frame | Audio |
| Server | `{"type":"audio_end","utterance_id":"u1"}` | Utterance complete |
| Server | `{"type":"cancelled","utterance_id":"u1"}` | No more audio for `u1` |
| Server | `{"type":"error","code":"...","message":"..."}` | Problem |

One utterance plays at a time per session, so binary frames are never ambiguous.

Notes:

- A finished sentence is spoken after 0.35 seconds of silence, even without `flush`.
- Text for a new `utterance_id` finishes the previous one. `cancel` or `flush` without an ID applies to all.
- Browsers cannot send an `Authorization` header here, so they add `?token=` with a token from `/v1/realtime/tokens`.
- Audio is sent faster than it plays, so the client must queue it.
- `text_buffer_full` means more than 20,000 characters are waiting.

Output formats: 16-bit PCM at 24, 16 or 8 kHz, and 8 kHz mu-law or A-law for phone systems.

### Errors

```json
{
  "error": {
    "type": "invalid_request_error",
    "code": "voice_not_found",
    "message": "Voice 'af_hart' does not exist. Did you mean 'af_heart'?",
    "param": "voice",
    "request_id": "req_01"
  }
}
```

| Status | Meaning |
|---|---|
| 400 / 422 | Invalid request |
| 401 | Missing or invalid key |
| 403 | The key or website is not allowed to do this |
| 404 | Not found |
| 409 | Not possible in the current state |
| 413 | Text too long |
| 429 | Rate limit or queue full, with `Retry-After` |
| 507 | Disk almost full |
| 503 | Model loading or unavailable |

## 8. User interface

### Screens

| Screen | Purpose |
|---|---|
| **Studio** | Write, configure, generate and listen. The home screen. |
| **Voices** | Browse, preview, favorite and blend |
| **Batch** | Many items at once, with progress for each |
| **History** | Find, replay, reuse and download |
| **API** | Keys, code examples, request tester, realtime test |
| **Settings** | Device, models, storage, dictionary, theme |

### Studio layout

```text
+----------+----------------------------------+--------------------+
| Studio   |  Untitled voiceover              |  Voice             |
| Voices   |                                  |  Heart (US female) |
| Batch    |  Write or paste your script...   |                    |
| History  |                                  |  Speed       1.04x |
| API      |                                  |  ------o---------  |
| Settings |                                  |                    |
|          |                                  |  Pause     Format  |
|          |  1,240 characters, about 1:25    |  [ Generate ]      |
+----------+----------------------------------+--------------------+
|  Play   |||||||||||||||||||||||||   0:12 / 1:25      Download    |
+------------------------------------------------------------------+
```

### Design rules

- The player stays available while moving between screens.
- Drafts save automatically in the browser.
- `Ctrl+Enter` generates. All controls work from the keyboard.
- Target WCAG 2.1 AA contrast and screen reader labels.
- Light and dark themes, usable from phone width to wide desktop.
- Clear states for first-run download, model loading, empty history, errors and lost connection.
- Errors say what happened and what to do next.

TanStack Query manages server data and Zustand manages player and editor state. TypeScript API types are generated from the server's OpenAPI description (`pnpm run types`).

## 9. Data and configuration

### Database

| Table | Main fields |
|---|---|
| `generations` | id, title, text, engine, voice, settings, format, duration, size, waveform, file, created |
| `jobs` | id, batch, title, text, settings, status, chunk counts, error, generation, created, finished |
| `job_chunks` | job, position, text, pause, done |
| `presets` | id, name, settings |
| `dictionary` | id, term, pronunciation |
| `api_keys` | id, name, role, key hash, prefix, created, last used |
| `settings` | key, value |

Job states: `queued`, `running`, `completed`, `failed`, `cancelled`. SQLite uses write-ahead logging. A numbered list of upgrades in `storage.py` manages schema changes, so no migration tool is needed.

Studio and job results are saved to history. Direct and realtime API requests are **not** saved by default, because they may contain private conversations.

### Configuration

Priority: environment variable, then saved setting, then default.

The main variables are in the [README](../README.md#settings), and all of them are in [config.py](../server/voicee/config.py).

## 10. Future models

| Model | License | Bangla | Cloning | Streaming | Notes |
|---|---|---|---|---|---|
| **Qwen3-TTS** (0.6B, 1.7B) | Apache 2.0 | Not listed | Yes | Yes, authors claim latency as low as 97 ms | 10 languages, voice design from a description |
| **CosyVoice** (CosyVoice 3, 0.5B) | Apache 2.0 | Not listed | Yes | Yes, authors claim latency as low as 150 ms | 9 languages, install uses Python 3.10 |
| **Indic Parler-TTS** (0.9B) | Apache 2.0 | **Yes** | No | Not documented as a ready API | Requires accepting terms on Hugging Face. Its authors now recommend Indic-Speak instead |

The latency figures are the authors' own and were published without hardware details. We will measure them ourselves.

**Recommended order:** a Bangla model first, because Kokoro has no Bangla at all, then Qwen3-TTS for cloning, then CosyVoice. Compare Indic-Speak with Indic Parler-TTS before choosing the Bangla model.

To add a model: check its license, write a worker, declare capabilities, pass the shared engine tests, record benchmarks, document it. Only one large model is kept in GPU memory by default.

Voice cloning will require the user to confirm they have permission to use the voice.

## 11. Performance

Measured on 2026-12-23 with `scripts/benchmark.py`, on an RTX 3080 (10 GB) and a Core i9-10900K under Windows 11. Other apps were open, so results vary between runs.

| Measure | Target | GPU | CPU |
|---|---|---|---|
| First audio, 1 caller, median | | **121 ms** | 948 ms |
| First audio, 1 caller, 95th percentile | under 200 ms | **154 ms** | 1,249 ms |
| First audio, 4 callers at the same moment, median | | 125 ms | 3,490 ms |
| First audio, 8 callers at the same moment, median | | 336 ms | 8,402 ms |
| Stop after an interruption | under 50 ms | **1 ms** | 1 ms |
| Generation speed | 20x on GPU, 1x on CPU | **54x** | about 2x |

**Live conversation needs a GPU.** A CPU is fine for voiceovers.

First audio runs from the moment a complete phrase is sent to the first audio received, on the same machine. It excludes speech recognition, the AI model and the network.

What made the difference:

- **Weight normalization is removed after loading.** It only matters for training, and was being recalculated on every call.
- **One CPU thread when a GPU is used**, because the extra threads only added waiting.
- **Windows power throttling is turned off for the worker**, which Windows otherwise treats as a background process.
- The model stays loaded and is warmed up, first chunks are short, and realtime work goes first.

The first start loads large libraries, which took 20 to 100 seconds here depending on the disk.

## 12. Reliability

| Failure | Response |
|---|---|
| Worker crashes | Restart with increasing delays, retry the current job chunk once, end affected realtime sessions with a clear error |
| Worker hangs | Time out and restart it |
| Repeated crashes | Stop retrying and show the reason in the UI |
| GPU out of memory | Clear the cache and retry once with a smaller chunk, then report it |
| No usable GPU | Use CPU and say so in the UI |
| App closes during a job | Resume from the last finished chunk |
| Disk nearly full | Refuse new jobs with a clear message |
| Model download interrupted | Resume and verify the file before use |
| Client disconnects | Cancel its remaining work |

Logs are structured and carry request IDs. **Script text is not logged.** Metrics cover first-audio time, generation speed, queue depth, errors and worker restarts.

## 13. Security

- Listens only on this computer by default.
- **Refuses to start on a network address without API keys enabled.**
- Checks `Host` and `Origin`, including on WebSockets, so a malicious website cannot quietly use the local API.
- API keys are shown once and stored only as hashes. "Speech only" keys cannot see history, change settings or manage keys.
- Browser clients use short-lived tokens for realtime connections. Long-lived keys never go in web addresses.
- Limits on text size, request rate, concurrent sessions and session length.
- File paths come from internal IDs, never from user input.
- The model version is pinned, and safe weight loading is used.
- The web app sends a strict content security policy. The `/docs` page is the exception: it loads its viewer from a public CDN.
- No telemetry.

## 14. Installation and hosting

### Local

`start.bat` on Windows and `start.sh` on Linux and macOS:

1. Install `uv` if missing, after asking.
2. Install locked Python packages, with GPU or CPU PyTorch to match the computer.
3. Build the web app. If Node.js 22 or later is missing, a private copy is used and nothing is added to the system.
4. Start the server and open the browser. The model downloads with visible progress in the app.

Later runs skip finished steps. Windows is tested from a clean copy, and Linux through the CPU Docker image. `start.sh`, macOS and the NVIDIA Docker image have not been tried yet.

### Docker

CPU and NVIDIA images, with one volume for data and models. The container runs as a non-root user.

### Hosted

Put Voicee behind a reverse proxy that provides HTTPS and supports WebSockets. One server with one GPU is the version 1 design. If demand outgrows it, the storage and queue layers can move to PostgreSQL, Redis and object storage, with several GPU workers.

## 15. Repository structure

```text
voicee/
├── start.bat, start.ps1, start.sh
├── docs/                   # this plan, dependency licenses
├── server/
│   ├── voicee/
│   │   ├── __main__.py     # command line
│   │   ├── main.py         # builds the app, serves the web interface
│   │   ├── config.py       # settings
│   │   ├── api/            # routes and request shapes
│   │   ├── auth.py         # keys, tokens, limits, browser checks
│   │   ├── text.py         # cleanup and chunking
│   │   ├── speech.py       # voices, dictionary, synthesis
│   │   ├── audio.py        # resampling and encoding
│   │   ├── scheduler.py    # priorities and cancellation
│   │   ├── engines.py      # worker processes and recovery
│   │   ├── jobs.py         # long scripts and batches
│   │   ├── realtime.py     # live conversation
│   │   └── storage.py      # database
│   └── tests/              # includes the test engine
├── engines/kokoro/         # manifest, worker, own environment
├── web/
│   ├── src/                # features, components, lib
│   └── tests/              # browser tests
├── examples/
├── scripts/benchmark.py
└── docker/
```

## 16. Testing

| Type | Covers |
|---|---|
| Unit | Chunking, text cleanup, scheduling, configuration |
| API | Every endpoint, errors, and the official OpenAI client |
| Realtime | Partial text, interruption, disconnects, slow clients |
| Recovery | Worker killed, app restarted during a job |
| UI | Main journeys in a real browser with Playwright |
| Audio checks | Every format decodes to the expected length, phone formats match FFmpeg |
| Benchmarks | First-audio time and speed on real hardware |

Automated checks use a fake engine that produces simple tones, so they run without a GPU. Real Kokoro tests run separately. Voice quality also needs human listening before each release.

## 17. Build phases

Each phase ends with something that works.

| Phase | Delivers | Done when |
|---|---|---|
| **0. Prove it** | Kokoro on this PC, benchmarks, packaging checks | Sample audio is approved, and speed is measured on GPU and CPU |
| **1. Core server** | Worker, scheduler, chunking, encoding, speech endpoint | The official OpenAI client generates a file and streams audio |
| **2. Studio** | Studio, Voices and History screens | A voiceover can be made, replayed and downloaded entirely in the UI |
| **3. Jobs** | Long scripts, batch, presets, dictionary, blending | A long job survives a forced restart |
| **4. Realtime** | WebSocket, interruption, phone formats, example client | The example voice client meets the latency targets |
| **5. Release** | API screen, keys, security, setup script, Docker, documentation | A clean Windows PC goes from clone to first audio with one command |
| **6. More models** | Bangla first, then cloning | The new model works with no changes to existing API calls |

### Phase 0 results

- Python 3.12, PyTorch 2.11 (CUDA 12.8) and Kokoro 0.9.4 work together, and are locked.
- eSpeak NG comes with Kokoro's dependencies, so no separate installer is needed on Windows.
- The English language data is installed up front.
- Japanese needs `unidic-lite`. The full `unidic` package installs without its data and must be excluded.
- On Windows, the worker must detach standard input before loading PyTorch, or loading never finishes.

## 18. Risks

| Risk | Plan |
|---|---|
| Short first chunks sound weak | Tune by listening, and set a minimum size |
| Heavy install because of PyTorch | Separate CPU and GPU installs. Consider `kokoro-onnx` as a lighter engine |
| Windows setup problems | Test on a clean machine and pin every version |
| Several callers at once on one GPU | Measure capacity, set a limit, and reject clearly above it |
| Kokoro package stops being maintained | Pinned versions and the engine contract allow replacement |
| Dependency licenses | See below |

### Licensing

**Recommendation:** release Voicee's own code under Apache 2.0, matching Kokoro.

Kokoro's weights are Apache 2.0, but its text processing can use espeak-ng, which is licensed under GPL 3.0. Using Voicee yourself, and selling the audio you make, is a different matter from **redistributing a bundle that includes GPL components**, such as an installer or Docker image, which brings GPL obligations. The full list is in [licenses.md](licenses.md). This is an engineering note, not legal advice.

## 19. Decisions to confirm

Work can start with these defaults:

| Question | Default |
|---|---|
| Project license | Apache 2.0 (applied) |
| First platform | Windows, with NVIDIA GPU or CPU |
| First model after Kokoro | A Bangla model |
| "Conto voice" | Assumed to mean CosyVoice |

## 20. Sources

Checked on 2026-12-23:

- [Kokoro-82M model card](https://huggingface.co/hexgrad/Kokoro-82M) and [voice list](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)
- [kokoro on GitHub](https://github.com/hexgrad/kokoro) and [PyPI](https://pypi.org/project/kokoro/)
- [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx)
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)
- [CosyVoice](https://github.com/FunAudioLLM/CosyVoice)
- [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts)
- [OpenAI speech API reference](https://developers.openai.com/api/reference/resources/audio/subresources/speech/methods/create)
