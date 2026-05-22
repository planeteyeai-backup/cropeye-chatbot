# Docker image size & deploy speed

## Why the image was ~9 GB

| Cause | Impact |
|--------|--------|
| **`requirements.txt` bloat** | `chromadb`, `kubernetes`, explicit `torch` + `torchaudio`, `langchain-ollama`, Azure Speech, etc. are **not used** in `app/` but still install (~2–4 GB). |
| **`COPY . .`** | Sent entire repo to Docker, including **`cropeye07/`** (frontend + `node_modules`). |
| **`RUN rag_pipeline.py` after `COPY . .`** | Any file change invalidated the layer and **re-downloaded** the HuggingFace embedding model. |
| **No pip cache strategy** | Full reinstall every build without BuildKit cache mounts. |
| **Single-stage image** | Build tools and pip cache stayed in the final layer. |

## What we changed

1. **`requirements-docker.txt`** — production-only dependencies (see comments in file).
2. **`.dockerignore`** — excludes `cropeye07/`, HTML test files, `.git`, etc.
3. **Multi-stage `Dockerfile`** — `deps` → `vectors` → `runtime`; only `app/` in the final image.
4. **BuildKit cache mounts** — pip and HuggingFace caches persist between builds.

## Expected results

- **Image size:** often **~3–5 GB** (ML stack still needs `sentence-transformers`, `faster-whisper`, FAISS). Further reduction needs optional features removed (e.g. FO RAG or local Whisper).
- **Build time:** faster when only Python code changes (vector stage cached).
- **Deploy upload:** much smaller build context (no frontend folder).

## Build commands

```bash
# Enable BuildKit (Docker Desktop / Linux)
export DOCKER_BUILDKIT=1

docker build -t cropeye-chatbot:slim .
docker images cropeye-chatbot:slim
```

## Railway

- Ensure **Dockerfile** path is repo root `Dockerfile`.
- Turn on **BuildKit** if the platform supports it (cache mounts).
- Set env: `WHISPER_MODEL=base`, `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE_TYPE=int8`.

## Further optimizations (optional)

1. **Commit `app/field_officer/guide_vector_db/`** after one local `python app/field_officer/rag_pipeline.py` and remove the `vectors` stage entirely.
2. **Lazy-load Whisper** — load `WhisperModel` once per process, not per request.
3. **Remove FO RAG** — use Gemini-only for field officer → drop `sentence-transformers` / FAISS (~1–2 GB).
4. **Use remote STT** — drop `faster-whisper` if the client always sends text.
5. **Pin CPU-only torch** in requirements-docker if you must pin torch:
   `--extra-index-url https://download.pytorch.org/whl/cpu`

## Verify imports still work

```bash
pip install -r requirements-docker.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
