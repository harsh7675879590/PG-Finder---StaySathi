# PG Finder - StaySathi Voice AI Agent

A clean, self-contained **Hinglish / English Voice AI lead qualification agent** for **PG Finder** (Gurgaon, Bangalore, and Chennai).

## Project Structure

```
PG Finder - StaySathi/
├── app.py                  # FastAPI server, CRM APIs, and voice endpoints
├── agent.py                # StaySathi agent (trained intent model + slot-filling state machine + optional LLM)
├── extractor.py            # Entity & post-call CRM data extractor
├── db.py                   # SQLite ORM models (Lead, CallRecord)
├── voice.py                # Neural Hindi/English TTS via edge-tts
├── train.py                # Trains & cross-validates the Hinglish/English intent classifier
├── cli.py                  # Terminal conversation simulator
├── test_agent.py           # Full unit + multi-turn dialogue + API integration tests
├── data/
│   └── training_data.json  # Labeled Hinglish & English training dataset (9 intents)
├── templates/
│   └── index.html          # Web UI (Voice Simulator, Live Slot Tracker, CRM Leads, Call History)
└── storage/                # Trained model (.joblib), SQLite DB, and generated audio (.mp3)
```

## Quick Start

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Train the intent classifier:**
   ```bash
   python train.py
   ```

3. **Run the automated test suite:**
   ```bash
   python test_agent.py
   ```

4. **Start the web app:**
   ```bash
   python app.py
   ```
   Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

5. **Or test in the terminal:**
   ```bash
   python cli.py
   ```

*(Optional)* Copy `.env.example` to `.env` and add `OPENAI_API_KEY` or `GROQ_API_KEY` to enable cloud LLM generation on top of the local slot tracker.
