"""Neural Text-to-Speech helper using Microsoft Edge TTS (free, zero API key)."""

import logging
import os
import uuid
from typing import Optional
from db import RECORDINGS_DIR

logger = logging.getLogger(__name__)
DEFAULT_TTS_VOICE = os.getenv("DEFAULT_TTS_VOICE", "hi-IN-SwaraNeural")


async def synthesize_speech(text: str, voice: Optional[str] = None) -> Optional[str]:
    """Generate an MP3 audio file for StaySathi's reply and return its static URL."""
    if not text or not text.strip():
        return None

    chosen_voice = voice or DEFAULT_TTS_VOICE
    filename = f"tts_{uuid.uuid4().hex[:12]}.mp3"
    filepath = RECORDINGS_DIR / filename

    try:
        import edge_tts

        communicate = edge_tts.Communicate(text, voice=chosen_voice)
        await communicate.save(str(filepath))
        return f"/storage/recordings/{filename}"
    except Exception as e:
        logger.warning(f"TTS synthesis skipped: {e}")
        return None
