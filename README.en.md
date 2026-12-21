# Dasigieok (다시기억): "Remember It Again"

**A private, on-device lecture memory assistant.** It records lectures and whiteboard photos. Later you can ask
*"When did the professor say the report is due?"* and jump straight to that moment in the recording, with the
whiteboard photo taken at that time.

Everything runs locally on a MacBook Air (Apple Silicon, 8 GB RAM). There are no cloud APIs and nothing to pay for,
and no recordings ever leave the device.

> 🇰🇷 [한국어 README](README.md)

---

## Why I built it

I first wrote this idea as a business plan for my *AI Startup Practice* course. The plan was a personal
memory service that captures audio and images and lets you search them in natural language. My professor liked
the idea but raised two concerns:

1. If you have to open the app manually every class, people will forget, so capture has to be automatic.
2. Storing everyone's data on a central server is expensive, while storing it on the user's own device costs nothing.

So I built the smallest version that answers both concerns and that I could use myself: automatic capture on my
iPhone, with processing and storage on my own Mac.

## What it does

| | |
|---|---|
| 🎙 **Auto-record** | An iOS Shortcut starts recording at class time and saves `20261209_1005.m4a` to iCloud |
| 📝 **Transcribe** | Whisper large-v3-turbo on Apple's MLX (Mac GPU), Korean, with timestamps |
| 🏷 **Auto-label** | The recording time is matched against my timetable to assign the course |
| 🔎 **Semantic search** | Asking about an *"assignment deadline"* finds *"the report is due next Friday"*, even though the two share no words |
| 🖼 **Whiteboard linking** | Each photo's EXIF timestamp places it at the matching minute of the matching lecture |
| 👁 **Multimodal understanding** | A vision-language model describes each whiteboard photo (diagrams, arrows, tables) so photos are searchable by content, not only by the text in them |
| 🤖 **Grounded answers** | Answers cite numbered evidence `[1]`, and tapping a citation plays that moment of the recording |
| 📱 **Mobile web UI** | Works on iPhone Safari over home Wi-Fi (key-protected), and audio seeks to the exact second |

## Architecture

```mermaid
flowchart LR
    subgraph iPhone
        A[Shortcut automation<br/>at class time] --> B[Record audio<br/>name = start time]
        C[Camera:<br/>whiteboard photos]
    end
    B -->|iCloud Drive| D
    C -->|AirDrop / iCloud| D
    subgraph Mac["MacBook Air (all local)"]
        D[inbox.py<br/>launchd every 15 min] --> E[Whisper MLX<br/>transcription]
        E --> F[30 s chunks<br/>+ e5 embeddings]
        D --> G[EXIF time → lecture + offset<br/>Apple Vision OCR]
        G --> H[Qwen3-VL caption<br/>separate process]
        F --> DB[(SQLite<br/>single file)]
        H --> DB
        DB --> S[Hybrid search<br/>vector + keyword]
        S --> Q[ask.py<br/>evidence → VLM answer]
        S --> W[FastAPI web UI]
        Q --> W
    end
```

## Design decisions (and why)

**Local-first, zero cost.** Lecture audio is personal data, and a student project has no budget. Each component
was chosen to fit on an 8 GB MacBook Air:

| Task | Model | Size | Why this one |
|---|---|---|---|
| Speech-to-text | `whisper-large-v3-turbo` (MLX) | ~1.6 GB | Best accuracy/speed/memory balance on Apple Silicon |
| Embeddings | `multilingual-e5-small` | ~0.5 GB | Handles Korean well and runs fast on CPU |
| OCR | Apple Vision (built-in) | 0 | Already on every Mac, and it reads Korean and English |
| Vision-language | `Qwen3-VL-2B-Instruct` 4-bit (MLX) | ~1.8 GB | Smallest model with usable Korean and diagram understanding. Chosen over a 3 GB model because of slow campus Wi-Fi |

**Chunking: 30-second windows with one overlapping sentence.** A single Whisper segment is too short to carry
meaning, while a whole lecture mixes topics. Overlapping by one sentence keeps a statement from being split
across a chunk boundary.

**Hybrid ranking with a relative cutoff.** e5 gives even unrelated sentences cosine scores around 0.7, so a fixed
threshold doesn't work. Results are kept only if they are within a margin of the top score. A small keyword
bonus, which also checks the word with its last character removed to handle Korean particles (`과제는` → `과제`),
rescues exact-term queries.

**Time is the join key between modalities.** Audio and photos are never compared by content to link them. The
iPhone stamps both, so `photo_time − recording_start = offset` places every photo at a precise moment in a
lecture. The file-name timestamp is preferred over file metadata because iCloud sync rewrites modification times.

**Grounded answers, not a chatbot.** `ask.py` retrieves the top lecture chunks and the whiteboard photos taken
near them, numbers each piece of evidence, and passes both the text and the images to the VLM. The VLM is told
to answer only from the evidence and to cite numbers. The UI shows every source so the answer can be verified.

**Do the arithmetic in code, not in the model.** Small models often get relative dates wrong. Before the
evidence reaches the model, phrases like *"next Friday"* are resolved against the recording date in code
(`다음 주 금요일` → `(=12/18 Fri)`), so the model only has to copy the result.

## Problems I hit and fixed

- **Hard crash (`NSException`) right after the first transcription.** MLX (Whisper) and PyTorch's MPS backend
  (embeddings) were both claiming the Mac GPU in the same process. I pinned the small embedding model to the CPU
  and added recovery so that a lecture transcribed but not yet indexed is indexed on the next run.
- **Recordings lost on interruption.** Files were moved to `archive/` before processing, so pressing Ctrl+C left
  them nowhere. Now any exception or interrupt moves the file back to the inbox.
- **MLX thread affinity in the web server.** MLX GPU streams are per-thread, but FastAPI runs requests on a thread
  pool. All model work now goes through a single dedicated worker thread, which also serializes GPU use on 8 GB.
- **Memory on 8 GB.** Whisper and the VLM never share a process. Photo understanding runs in a separate process
  after transcription finishes.
- **Overlapping automatic runs.** A one-hour transcription can take longer than the 15-minute launchd interval,
  so a file lock (`flock`) prevents two runs from overlapping.

## Status

- [x] Recording → timestamped transcript → semantic search (tested end-to-end on my MacBook Air)
- [x] Whiteboard photo linking + OCR, mobile web UI, iPhone automation
- [x] Multimodal captions + grounded answers (code complete; first on-device model run pending)
- [x] Evaluation harness (`eval.py`): retrieval hit@1/3/5 and MRR (hybrid vs. vector-only), transcription CER
- [x] Unit tests (chunking, hybrid search, timetable, date resolution, photo linking, metrics) on GitHub Actions,
      using a deterministic fake embedder and a temporary database so they run in seconds without models
- [ ] Evaluation numbers from real one-hour lectures
- [ ] Smart-glasses capture (the long-term vision from the business plan)

## Evaluation

`eval.py` measures the system against my own lectures instead of relying on impressions:

- **Retrieval**: I write 10–20 questions with the timestamp where the answer was actually said. A question
  counts as a hit if a returned 30-second chunk covers that moment (±10 s). It reports hit@1/3/5 and MRR for the
  hybrid ranker *and* for vector-only search, so the value of the keyword bonus is measured rather than assumed.
  Misses print what ranked first instead, which makes failure analysis quick.
- **Transcription**: character error rate (CER) on hand-corrected excerpts, ignoring spaces and punctuation,
  because Korean spacing varies between writers and would inflate a word-level error rate. It also lists
  misheard words, which feed back into Whisper's `initial_prompt`.

I report hit@k and MRR instead of precision@k because each question usually has a single correct moment, so
precision@k would mostly measure how many results are shown rather than ranking quality.

## Stack

Python · pytest + GitHub Actions · MLX / mlx-whisper / mlx-vlm · sentence-transformers · SQLite (FTS5) · FastAPI · vanilla JS ·
Apple Vision (ocrmac) · launchd · iOS Shortcuts

## Quick start

```bash
git clone https://github.com/wldnjs0122/dasigieok && cd dasigieok
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python inbox.py                       # process recordings/photos in ./inbox
python search.py 과제 마감 언제야        # "when is the assignment due"
python app.py                         # http://localhost:8000

# optional multimodal features
pip install -r requirements-ai.txt && python vlm.py --download
python ask.py 과제 마감 언제야
```

Edit `timetable.json` to match your schedule. See [SHORTCUTS.md](SHORTCUTS.md) (Korean) for the iPhone automation.

---

Built by **Jiwon Yang**, a second-year undergraduate studying AI and software, with Claude as a pair programmer.
