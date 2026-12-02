<div align="center">

# PG Finder — StaySathi Voice AI Agent

**Production-oriented Hinglish & English Voice AI qualification agent for PG accommodation lead workflows.**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-Intent_Classifier-F7931E?style=for-the-badge&logo=scikit-learn&logoColor=white)](https://scikit-learn.org/)
[![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy_ORM-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Edge TTS](https://img.shields.io/badge/Voice-hi--IN--SwaraNeural-7C3AED?style=for-the-badge)](#system-architecture)
[![Tests](https://img.shields.io/badge/Tests-6%2F6_Passing-16A34A?style=for-the-badge)](#testing--verification)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=for-the-badge)](./LICENSE)

[Overview](#overview) · [Architecture](#system-architecture) · [Call Flow](#end-to-end-call-flow) · [ML Intent Model](#intent-classification--training) · [API Reference](#api-reference) · [Quick Start](#quick-start) · [License](#license)

</div>

---

## Overview

**StaySathi** automates outbound lead qualification calls for **PG Finder** across **Gurgaon**, **Bangalore**, and **Chennai**. Given partial, complete, or empty lead metadata from a web inquiry, the agent verifies existing fields without ever reading out blank/null values, collects missing requirements one question at a time, handles real-world interruptions gracefully, and writes structured post-call CRM intelligence to SQLite.

### Core Engineering Highlights

| Capability | Implementation |
| :--- | :--- |
| **Zero-Hallucination Metadata Handling** | `StaySathiAgent` confirms pre-filled fields (`customer_name`, `city`, `gender`, `budget`) and skips empty ones naturally. |
| **Hybrid Conversational Engine** | Combines a locally trained Hinglish/English intent classifier + stateful slot tracker (`agent.py`) with optional OpenAI / Groq LLM generation. |
| **Contextual & Multi-Slot Extraction** | `extractor.py` parses short replies (e.g., `"Aman"`, `"15"`, `"1 saal"`), multi-slot turns, and negation corrections (e.g., *"Pehle Chennai socha tha, ab Bangalore"*). |
| **Language Mirroring** | Detects Hinglish vs. English per conversation and switches responses seamlessly to match the caller. |
| **Edge-Case & Barge-In Resilience** | Handles `busy_callback`, `wrong_number`, `not_interested`, `bot_question`, `faq_question`, out-of-scope cities, and abrupt empty hangups (`no_answer`). Frontend audio playback stops immediately on user barge-in. |
| **Neural Voice + Web Console** | Synthesizes `hi-IN-SwaraNeural` speech (`voice.py`), supports browser microphone input via Web Speech API, and provides live slot tracking and a CRM Call History inspector. |

---

## System Architecture

```mermaid
flowchart TD
    UI["Web Console (templates/index.html) / CLI (cli.py)"] -->|HTTP JSON| API["FastAPI Server (app.py)"]
    UI <-->|"Mic (Web Speech API) & Audio (.mp3)"| Voice["TTS Engine (voice.py - edge-tts)"]

    API -->|"Initiate / Turn"| Agent["StaySathi Agent (agent.py)"]
    API -->|"Complete Call"| Extractor["CRM Extractor (extractor.py)"]
    API <-->|"CRUD & Logs"| DB["SQLite Database (db.py - storage/staysathi.db)"]

    subgraph Core Intelligence
        Agent -->|"1. Extract Live Slots"| Extractor
        Agent -->|"2. Predict Intent"| Model["Trained Intent Model (storage/intent_model.joblib)"]
        Agent -->|"3a. Optional Cloud LLM"| LLM["OpenAI / Groq via OpenAI SDK"]
        Agent -->|"3b. Local State Machine"| SM["Slot-Filling & Edge Handler"]
    end

    Dataset["Labeled Dataset (data/training_data.json)"] -->|"python train.py"| Model
```

---

## End-to-End Call Flow

```mermaid
sequenceDiagram
    participant C as Caller (Browser / CLI)
    participant S as FastAPI Server (app.py)
    participant A as StaySathiAgent (agent.py)
    participant E as Extractor (extractor.py)
    participant V as Voice TTS (voice.py)
    participant D as SQLite DB (db.py)

    C->>S: POST /api/voice/initiate (lead_id or metadata)
    S->>A: build_first_message(metadata)
    S->>V: synthesize_speech(first_message)
    S-->>C: greeting + audio_url + initial messages

    loop Each Conversation Turn
        C->>S: POST /api/voice/turn (messages, metadata)
        S->>A: reply(messages, metadata)
        A->>E: extract_slots_from_transcript(...)
        A->>A: predict_intent() + state machine / LLM
        S->>V: synthesize_speech(reply)
        S-->>C: reply + intent + live slots + should_end + audio_url
    end

    C->>S: POST /api/voice/complete (transcript, duration, metadata)
    S->>E: extract_post_call_data(transcript, metadata)
    S->>D: Save CallRecord & update Lead status
    S-->>C: call_id + outcome + extracted_data
```

---

## Conversational State Machine

```mermaid
flowchart LR
    Start["Opening Greeting"] -->|"Name missing"| AskName["Collect Caller Name"]
    Start -->|"Name known"| Perm["Confirm Identity & 2-Min Permission"]
    AskName --> Perm

    Perm -->|"Busy / Driving"| Busy["Ask Callback Time or WhatsApp -> End"]
    Perm -->|"Wrong Number"| Wrong["Apologize & Remove Number -> End"]
    Perm -->|"Not Interested"| NotInt["Polite Close -> End"]

    Perm -->|"Confirmed"| City["Confirm or Collect City & Locality"]
    City --> Room["Confirm or Collect Gender / Room Type"]
    Room --> Budget["Confirm or Collect Monthly Budget"]
    Budget --> MoveIn["Collect Move-in Date"]
    MoveIn --> Duration["Collect Stay Duration"]
    Duration --> Close["One-Line Recap & WhatsApp Handoff -> End"]
```

---

## Intent Classification & Training

The local NLU classifier (`train.py`) is trained on [`data/training_data.json`](data/training_data.json) using a scikit-learn `Pipeline` combining:
- **Word TF-IDF** (`ngram_range=(1, 2)`, `sublinear_tf=True`)
- **Character WB TF-IDF** (`ngram_range=(3, 5)`, `sublinear_tf=True`) for Hinglish spelling robustness (e.g., `hazaar` vs. `hazar`, `nahi` vs. `nahin`)
- **Logistic Regression** (`C=8.0`, `class_weight="balanced"`)

| Metric | Value |
| :--- | :--- |
| **Dataset Size** | 164 labeled utterances |
| **Intent Classes (9)** | `confirm_yes`, `busy`, `wrong_number`, `not_interested`, `bot_question`, `faq_question`, `correction`, `provide_info`, `goodbye` |
| **Evaluation Strategy** | 5-Fold Stratified Cross-Validation |
| **Mean CV Accuracy** | **89.07%** (`[0.879, 0.939, 0.909, 0.758, 0.969]`) |

---

## Project Structure

```text
PG Finder - StaySathi/
├── app.py                  # FastAPI server, CRM APIs, and voice orchestration endpoints
├── agent.py                # StaySathi agent (trained intent model + state machine + optional LLM)
├── extractor.py            # Live slot extraction & post-call CRM intelligence
├── db.py                   # SQLAlchemy ORM models (Lead, CallRecord) & SQLite setup
├── voice.py                # Neural Hindi/English TTS via edge-tts
├── train.py                # Trains & 5-fold cross-validates the Hinglish/English intent classifier
├── cli.py                  # Interactive terminal conversation simulator
├── test_agent.py           # Automated unit, multi-turn dialogue, and FastAPI endpoint tests
├── data/
│   └── training_data.json  # Labeled Hinglish & English dataset (164 samples, 9 intents)
├── templates/
│   └── index.html          # Web UI (Voice Simulator, Live Slot Tracker, CRM Leads, Call History)
├── storage/
│   ├── intent_model.joblib # Saved scikit-learn intent model
│   ├── staysathi.db        # SQLite database (auto-created on startup)
│   └── recordings/         # Synthesized TTS audio clips (.mp3)
├── .env.example            # Environment variable template
├── requirements.txt        # Python dependencies
└── LICENSE                 # MIT License
```

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the interactive Web Console (`templates/index.html`) |
| `GET` | `/api/leads` | Lists all CRM leads ordered by newest first |
| `POST` | `/api/leads` | Creates a new PG Finder lead |
| `DELETE` | `/api/leads/{lead_id}` | Deletes a lead and its associated call records |
| `POST` | `/api/voice/initiate` | Starts a call from `lead_id` or inline metadata and returns opening audio |
| `POST` | `/api/voice/turn` | Processes a user turn and returns `reply`, `intent`, `slots`, `should_end`, and `audio_url` |
| `POST` | `/api/voice/complete` | Runs post-call extraction, saves `CallRecord`, and updates `Lead` status |
| `GET` | `/api/calls` | Lists recorded calls with extracted CRM summaries |
| `GET` | `/api/calls/{call_id}` | Returns full transcript, audio path, and extracted CRM JSON for a call |

---

## Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Train the Intent Model
```bash
python train.py
```

### 3. Launch the Web Console
```bash
python app.py
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser (Swagger API docs at `/docs`).

### 4. Or Run the Terminal Simulator
```bash
python cli.py
```

---

## Environment Configuration

Copy `.env.example` to `.env` if you want to customize speech, storage, or connect a cloud LLM:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `OPENAI_API_KEY` | `""` | Optional OpenAI key (uses `gpt-4o-mini` by default) |
| `GROQ_API_KEY` | `""` | Optional Groq key via OpenAI-compatible SDK (`llama-3.3-70b-versatile`) |
| `LLM_PROVIDER` | `openai` | Preferred provider (`openai` or `groq`) |
| `LLM_MODEL` | `gpt-4o-mini` | Model ID for response generation & extraction |
| `DEFAULT_TTS_VOICE` | `hi-IN-SwaraNeural` | Edge-TTS voice for spoken responses |
| `DATABASE_URL` | `sqlite:///./storage/staysathi.db` | SQLAlchemy database URI |

> **Offline-ready by design:** When no LLM API key is configured, StaySathi operates fully locally using the trained `scikit-learn` intent classifier, slot-filling state machine, and `edge-tts` voice synthesis.

---

## Testing & Verification

Run the automated test suite covering intent classification, partial/zero metadata dialogues, city corrections, English mirroring, edge cases, and FastAPI endpoints:

```bash
python test_agent.py
```

Verified result:
```text
Ran 6 tests in 3.021s — OK
```

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](./LICENSE) file for details.
