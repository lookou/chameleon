# Promo videos and PDFs

Scripts that build the marketing videos and PDFs. Every screen uses the fictional sample project (`chameleon/sample.py`), in a temporary folder, with an in-memory keychain. They never touch real projects, the real keychain or the real config folder.

Outputs go to `dist/` and the working files go to `build/promo/`. Git ignores both folders.

| Script | Makes |
|---|---|
| `rec_process.py` | `脱敏与还原-使用流程.mp4`: the step-by-step walkthrough (about 3.5 min) |
| `rec_promo.py` | `脱敏与还原-功能介绍.mp4`: the feature video (about 2.5 min) |
| `run_videos.py` | Runs both scripts and copies the videos to `dist/videos/` |
| `make_guide_pdf.py` | `dist/pdf/脱敏与还原-使用指南.pdf` and `Masking-and-Restore-User-Guide.pdf`, from `docs/guide.*.md` |
| `make_brochure.py` | `dist/pdf/脱敏与还原-功能介绍.pdf`: the 2-page brochure, from `brochure.html` |
| `make_how_pdf.py` | `dist/pdf/脱敏与还原-工作原理.pdf`: the how-it-works page, from `how-it-works.html` |
| `pdfpng.py` | Puts PDF pages on one contact sheet, for checking the layout |
| `vidlib.py`, `volc.py` | Shared helpers: frames to ffmpeg, voice-over, subtitles, mixing |

## Setup (once)

```sh
python3 -m venv build/promo/vid
build/promo/vid/bin/pip install imageio-ffmpeg markdown pypdfium2 pillow
```

The PDFs also need Google Chrome in `/Applications`.

## Run, from the repo root

```sh
# PDFs
build/promo/vid/bin/python docs/promo/make_guide_pdf.py
build/promo/vid/bin/python docs/promo/make_brochure.py
build/promo/vid/bin/python docs/promo/make_how_pdf.py

# Videos (run with the app's own venv)
VOLC_KEY=... .venv/bin/python docs/promo/run_videos.py
```

`rec_promo.py` reuses still frames that `rec_process.py` saves in `build/promo/video/stills/`, so run the walkthrough first. `run_videos.py` does this in that order.

The voice-over uses Volcengine (Doubao) TTS. You can choose the voice with `VOLC_VOICE`.

The key is read only from the `VOLC_KEY` environment variable. Never put it in a file or a commit.

Without a key, voice lines that were made before are reused from `build/promo/voice_cache/`, and new lines use the macOS voice.

Before the screenshots change, refresh them with `docs/make_screenshots.py`, so the PDFs pick up the new images.
