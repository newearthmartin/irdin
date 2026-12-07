# IRDIN Scraper

Scraper for https://www.irdin.org.br/ lecture audio files and metadata.

## Project Structure

- **Django project**: `irdin/` (settings, urls, views)
- **Django app**: `palestras/` (models, views, management commands)
- **Frontend**: `frontend/` (React 19 + Vite, builds to `static/frontend/`)
- **Audio files**: `audios/` (gitignored, downloaded MP3s)
- **Transcriptions**: `transcriptions/` (plain and timecoded text files)

## Commands

```bash
# Run with uv
uv run python manage.py scrape_urls        # Phase A: collect product URLs (~1983)
uv run python manage.py scrape_products     # Phase B: scrape metadata from each product page
uv run python manage.py download_audios     # Phase C: download MP3 files
uv run python manage.py verify_audios       # Check MP3 integrity via HEAD requests
uv run python manage.py verify_transcriptions  # Sanity-check transcribed tracks
uv run python manage.py transcribe          # Transcribe audio tracks
uv run python manage.py extract_concepts    # Extract concepts from transcriptions via Ollama

# Common options
--delay 1.0       # seconds between requests (scrape commands)
--limit 10        # max items to process (scrape_products, download_audios, transcribe, extract_concepts)
--start-page 5    # resume from page N (scrape_urls)
--workers 4       # parallel workers (scrape_products)

# Transcribe options
--backend faster-whisper|mlx-whisper|groq|whisper-cpp|openai  # default: faster-whisper
--model <name>    # override default model for chosen backend
--retranscribe    # re-transcribe tracks done with a different method

# verify_transcriptions options
--no-ffprobe      # skip audio duration checks (faster)
--method <str>    # filter by transcription_method substring
```

## API Endpoints

- `/api/search` — full-text search with pagination and field filtering
- `/api/palestras/<slug>` — palestra detail with tracks and metadata
- `/media/<path>` — media file serving with Range request support

## Models

- `Author`: name, slug, photo (ImageField), wikipedia_search
- `Palestra`: title, slug, url, description, sku, categories, tags, weight, dimensions, media_format, authors (M2M), scraped_on (DateTimeField)
- `AudioTrack`: palestra (FK), name, mp3_url, local_path (FileField, set when downloaded), transcription, transcription_search (unaccented lowercase copy, synced on save), transcription_timecoded, transcription_method, transcribed_on, concepts (JSONField)

## Conventions

- Python managed with `uv` (no pip, no venv activation needed)
- All commands are resumable — they skip already-processed records
- SQLite database at `db.sqlite3`
- Keep this AGENTS.md updated when adding new commands, models, or conventions
- Do not include "Co-Authored-By" or any Claude references in git commit messages
- Commit messages are a single line, no body
- Follow the DRY principle — extract shared logic into modules (e.g. `palestras/audio_download.py`) rather than duplicating code across commands and admin actions
- Prefer `None` over empty strings for empty field values (use `null=True` on model fields)
- NEVER read, print, or echo secrets. `irdin/local_settings.py` contains API keys and other secrets — do not `cat`/`Read` it, and exclude it from any `grep`/search (e.g. `--exclude=local_settings.py`). Never output secret values into the conversation under any circumstance.
