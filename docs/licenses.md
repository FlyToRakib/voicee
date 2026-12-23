# Dependency licenses

Made from the installed packages on 2026-12-23. This is an engineering summary, not legal advice.

## What to know

- **Voicee's own code** and **Kokoro's weights** are Apache 2.0.
- **GPL 3.0:** `phonemizer-fork`, and the eSpeak NG library inside `espeakng-loader`. Kokoro uses them to work out how words sound. They run only in the engine process.
- **LGPL:** `num2words` and `soxr`. PyAV (`av`) also contains FFmpeg libraries, which have their own terms.
- Using Voicee and selling the audio you make is not redistribution of these packages.
- This repository does not contain them. The start script downloads them from their own publishers. If you publish a bundle that includes them, such as an installer or a Docker image, follow the GPL for that bundle: include the license texts and offer the source.
- The web app uses packages under MIT, ISC and 0BSD, and the Instrument Sans font under OFL 1.1.

## Server

| Package | Version | License |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| av | 19.1.0 | BSD-3-Clause |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| click | 8.5.1 | BSD-3-Clause |
| colorama | 0.4.6 | BSD License |
| execnet | 2.1.2 | MIT |
| fastapi | 0.168.4 | MIT |
| h11 | 0.16.0 | MIT License |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.18.1 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |
| httpx2 | 2.18.1 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| jiter | 0.21.0 | MIT |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| openai | 3.76.1 | Apache-2.0 |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pluggy | 1.7.0 | MIT License |
| prometheus_client | 0.27.0 | Apache-2.0 AND BSD-2-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-settings | 2.16.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| Pygments | 2.21.1 | BSD-2-Clause |
| pytest | 9.2.0 | MIT |
| pytest-asyncio | 1.5.0 | Apache-2.0 |
| pytest-xdist | 3.9.0 | MIT |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| PyYAML | 6.0.5 | MIT License |
| ruff | 0.17.8 | MIT |
| sniffio | 1.3.1 | MIT License; Apache Software License |
| soxr | 1.2.0 | LGPL-2.1-or-later |
| starlette | 1.11.2 | BSD-3-Clause |
| truststore | 0.10.5 | MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| uvicorn | 0.58.0 | BSD-3-Clause |
| watchfiles | 1.3.0 | MIT License |
| websockets | 17.4 | BSD-3-Clause |

## Kokoro engine

| Package | Version | License |
|---|---|---|
| addict | 2.4.0 | MIT License |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| babel | 2.19.0 | BSD-3-Clause |
| blis | 1.3.4 | BSD License |
| catalogue | 2.0.10 | MIT License |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| cloudpathlib | 0.26.0 | MIT License |
| cloudpickle | 3.1.3 | BSD-3-Clause |
| cn2an | 0.5.24 | MIT License |
| colorama | 0.4.6 | BSD License |
| confection | 1.3.4 | MIT License |
| csvw | 4.2.0 | Apache Software License |
| curated-tokenizers | 0.0.10 | MIT License |
| curated-transformers | 0.1.1 | MIT |
| cymem | 2.0.16 | MIT License |
| dlinfo | 2.0.0 | MIT |
| docopt | 0.6.2 | MIT License |
| en_core_web_sm | 3.8.0 | MIT |
| espeakng-loader | 0.2.4 | Not stated by the package. Contains eSpeak NG (GPL 3.0 or later) |
| filelock | 4.7.0 | MIT |
| fsspec | 2026.9.0 | BSD-3-Clause |
| fugashi | 1.5.2 | MIT AND BSD-3-Clause |
| h11 | 0.16.0 | MIT License |
| hf-xet | 1.8.2 | Apache-2.0 |
| httpcore2 | 2.18.1 | BSD-3-Clause |
| httpx2 | 2.18.1 | BSD-3-Clause |
| huggingface_hub | 2.8.0 | Apache Software License |
| idna | 3.22 | BSD-3-Clause |
| isodate | 0.7.2 | BSD License |
| jaconv | 0.5.0 | MIT License |
| jieba | 0.42.1 | MIT License |
| Jinja2 | 3.1.6 | BSD License |
| joblib | 1.6.0 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| kernels | 0.19.3 | Apache-2.0 |
| kokoro | 0.9.4 | Apache Software License |
| language-tags | 1.3.2 | MIT |
| loguru | 0.8.0 | MIT License |
| markdown-it-py | 4.4.0 | MIT License |
| MarkupSafe | 3.0.4 | BSD-3-Clause |
| mdurl | 0.1.2 | MIT License |
| misaki | 0.9.4 | Apache Software License |
| mojimoji | 0.0.13 | Apache Software License |
| mpmath | 1.3.0 | BSD License |
| murmurhash | 1.0.16 | MIT License |
| networkx | 3.7 | BSD-3-Clause |
| num2words | 0.5.14 | GNU Library or Lesser General Public License (LGPL) |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| ordered-set | 4.1.0 | MIT License |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| phonemizer-fork | 3.3.2 | GNU General Public License v3 or later (GPLv3+) |
| preshed | 3.0.16 | MIT License |
| proces | 0.1.7 | MIT License |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| Pygments | 2.21.1 | BSD-2-Clause |
| pyopenjtalk | 0.4.1 | MIT License |
| pyparsing | 3.3.4 | MIT |
| pypinyin | 0.56.0 | MIT License |
| pypinyin-dict | 0.9.0 | MIT License |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| PyYAML | 6.0.5 | MIT License |
| rdflib | 7.6.0 | BSD License |
| referencing | 0.37.0 | MIT |
| regex | 2026.12.19 | Apache-2.0 AND CNRI-Python |
| requests | 2.34.2 | Apache Software License |
| rfc3986 | 1.5.0 | Apache Software License |
| rich | 15.0.0 | MIT License |
| rpds-py | 2026.9.1 | MIT |
| safetensors | 0.8.0 | Apache Software License |
| segments | 2.4.0 | Apache Software License |
| setuptools | 81.0.0 | MIT |
| shellingham | 1.5.4 | ISC License (ISCL) |
| smart_open | 10.0.6 | MIT |
| spacy | 3.8.21 | MIT License |
| spacy-curated-transformers | 0.3.1 | MIT |
| spacy-legacy | 3.0.12 | MIT License |
| spacy-loggers | 1.0.5 | MIT |
| srsly | 2.5.6 | MIT License |
| sympy | 1.14.0 | BSD License |
| termcolor | 3.4.0 | MIT |
| thinc | 10.0.0 | MIT License |
| tokenizers | 0.23.3 | Apache Software License |
| tomlkit | 0.15.3 | MIT |
| torch | 2.11.0+cu128 | BSD-3-Clause |
| tqdm | 4.70.2 | MPL-2.0 AND MIT |
| transformers | 5.27.1 | Apache 2.0 License |
| truststore | 0.10.5 | MIT |
| typer | 0.29.5 | MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| unidic-lite | 1.0.8 | MIT License |
| uritemplate | 4.2.0 | BSD 3-Clause OR Apache-2.0 |
| urllib3 | 2.8.1 | MIT |
| wasabi | 0.10.1 | MIT |
| weasel | 1.1.0 | MIT License |
| win32_setctime | 1.2.1 | MIT License |
| wrapt | 2.5.2 | BSD-2-Clause |
