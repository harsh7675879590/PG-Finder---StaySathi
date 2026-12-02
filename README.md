# PG Finder — StaySathi Voice AI Agent

**StaySathi** is a self-contained **Hinglish & English Voice AI lead qualification agent** built for **PG Finder** (relocation and paying-guest accommodation across Gurgaon, Bangalore, and Chennai).

It handles outbound lead verification, collects missing stay requirements one question at a time, adapts to mid-call corrections and interruptions, speaks via neural Hindi/English text-to-speech, and extracts structured post-call CRM records into SQLite.

---

## Key Capabilities

- **Dynamic Metadata Handling:** Confirms pre-filled lead fields (`customer_name`, `city`, `gender`, `budget`) without reading out blank/null values, and collects only what is missing.
- **Trained Hinglish/English Intent Classifier:** `scikit-learn` pipeline combining word `(1,2)` and character `(3,5)` TF-IDF features with Logistic Regression, trained on 164 labeled utterances across 9 intents (`89.07%` 5-fold cross-validation accuracy).
- **Stateful Slot-Filling & Corrections:** Handles short contextual replies, multi-slot answers in one turn, negation-based corrections (e.g., *"Pehle Chennai socha tha, ab Bangalore chahiye"*), and automatic English mirroring when the caller speaks English.
- **Edge-Case Resilience:** Cleanly handles `busy_callback`, `wrong_number`, `not_interested`, `bot_question`, `faq_question`, out-of-scope cities, and abrupt empty hangups (`no_answer`).
- **Neural Voice & Barge-In Support:** Synthesizes `hi-IN-SwaraNeural` audio via `edge-tts`, supports browser microphone input via Web Speech API, and interrupts audio playback immediately when the caller starts speaking.
- **Post-Call CRM Intelligence:** Extracts standardized JSON (`caller_name`, `city`, `preferred_locality`, `gender_pg_type`, `monthly_budget`, `move_in_date`, `stay_duration`, `call_outcome`, `callback_time`, `language_used`, `call_summary`) and updates lead statuses in SQLite.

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
├── .env.example            # Optional OpenAI / Groq & voice configuration
└── requirements.txt        # Python dependencies
```

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the Web Console (`templates/index.html`) |
| `GET` | `/api/leads` | Lists all CRM leads |
| `POST` | `/api/leads` | Creates a new lead |
| `DELETE` | `/api/leads/{lead_id}` | Deletes a lead |
| `POST` | `/api/voice/initiate` | Starts a call from `lead_id` or inline metadata and returns opening audio |
| `POST` | `/api/voice/turn` | Processes a user turn and returns reply, intent, live slots, `should_end`, and audio |
| `POST` | `/api/voice/complete` | Runs post-call extraction, saves `CallRecord`, and updates `Lead` status |
| `GET` | `/api/calls` | Lists recorded calls with extracted CRM summaries |
| `GET` | `/api/calls/{call_id}` | Returns full transcript, audio path, and extracted JSON for a call |

---

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Train the intent classifier
```bash
python train.py
```

### 3. Run the automated test suite
```bash
python test_agent.py
```

### 4. Launch the Web Console
```bash
python app.py
```
Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser (API docs available at `/docs`).

### 5. Or run in the terminal
```bash
python cli.py
```

### Optional: Enable Cloud LLM (OpenAI or Groq)
Copy `.env.example` to `.env` and set either `OPENAI_API_KEY` (defaults to `gpt-4o-mini`) or `GROQ_API_KEY` (defaults to `llama-3.3-70b-versatile`). Without an API key, StaySathi runs locally using the trained intent classifier and slot-filling state machine.
