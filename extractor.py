"""Entity extraction and post-call CRM intelligence for PG Finder."""

import json
import logging
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

SUPPORTED_CITIES = {
    "gurgaon": "Gurgaon",
    "gurugram": "Gurgaon",
    "bangalore": "Bangalore",
    "bengaluru": "Bangalore",
    "chennai": "Chennai",
}

OTHER_CITIES = [
    "pune", "mumbai", "delhi", "new delhi", "noida", "greater noida",
    "hyderabad", "kolkata", "jaipur", "ahmedabad", "chandigarh", "indore",
]

KNOWN_LOCALITIES = [
    "cyber city", "dlf phase 1", "dlf phase 2", "dlf phase 3", "dlf phase 4", "dlf phase 5",
    "sohna road", "mg road", "golf course road", "udyog vihar", "iffco chowk", "huda city centre",
    "koramangala", "hsr layout", "indiranagar", "whitefield", "btm layout", "electronic city",
    "marathahalli", "bellandur", "jp nagar", "jayanagar", "yelahanka", "hebbal",
    "omr", "velachery", "guindy", "adyar", "t nagar", "anna nagar", "sholinganallur", "thoraipakkam",
]

HINGLISH_MARKERS = {
    "haan", "haanji", "nahi", "nahin", "kya", "hai", "hain", "chahiye", "hazaar", "hazar",
    "aap", "main", "mera", "meri", "kar", "raha", "rahi", "hoon", "ji", "baje", "mahine",
    "saal", "paas", "pe", "mein", "me", "se", "ko", "ka", "ki", "bataiye", "boliye",
    "theek", "chalega", "kitna", "kab", "shaam", "kal", "abhi", "mil", "gaya", "galat",
}

STOPWORDS_NOT_NAMES = {
    "yes", "no", "haan", "haanji", "nahi", "ok", "okay", "sure", "hi", "hello",
    "gurgaon", "bangalore", "chennai", "pune", "delhi", "noida", "mumbai",
    "single", "double", "triple", "sharing", "male", "female", "boys", "girls",
    "busy", "meeting", "driving", "wrong", "thanks", "thank", "bye",
}


def detect_language(user_texts: List[str]) -> str:
    combined = " ".join(user_texts).lower()
    words = set(re.findall(r"[a-z]+", combined))
    if not words:
        return "Hinglish"
    if words & HINGLISH_MARKERS:
        return "Hinglish"
    return "English"


def _strip_negated_phrases(text: str, candidates: List[str]) -> str:
    """Remove negated values like 'gurgaon nahi' or 'not chennai' so corrections pick the new value."""
    cleaned = text.lower()
    for word in candidates:
        cleaned = re.sub(rf"\b{re.escape(word)}\s+(?:nahi|nahin)\b", " ", cleaned)
        cleaned = re.sub(rf"\b(?:not|pehle|earlier)\s+{re.escape(word)}\b", " ", cleaned)
    return cleaned


def extract_city(text: str) -> Optional[str]:
    all_city_keys = list(SUPPORTED_CITIES.keys()) + OTHER_CITIES
    cleaned = _strip_negated_phrases(text, all_city_keys)

    # Check supported cities from right to left (latest mention wins on corrections)
    matches = []
    for key, canonical in SUPPORTED_CITIES.items():
        for m in re.finditer(rf"\b{re.escape(key)}\b", cleaned):
            matches.append((m.start(), canonical))
    for other in OTHER_CITIES:
        for m in re.finditer(rf"\b{re.escape(other)}\b", cleaned):
            matches.append((m.start(), "Other"))

    if not matches:
        return None
    matches.sort(key=lambda x: x[0])
    return matches[-1][1]


def extract_locality(text: str) -> Optional[str]:
    lower = text.lower()
    for loc in KNOWN_LOCALITIES:
        if re.search(rf"\b{re.escape(loc)}\b", lower):
            return loc.title()
    sec_match = re.search(r"\bsector[\s-]*(\d{1,3})\b", lower)
    if sec_match:
        return f"Sector {sec_match.group(1)}"
    return None


def extract_name(text: str, last_agent_prompt: str = "") -> Optional[str]:
    patterns = [
        r"(?:mera naam|my name is|this is|i am|i'm)\s+([a-zA-Z]{2,20}(?:\s+[a-zA-Z]{2,20})?)",
        r"\b([a-zA-Z]{2,20})\s+(?:bol raha|bol rahi|speaking)\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            # Drop trailing filler words
            candidate = re.sub(r"\s+(?:hai|hoon|ji|here|from)$", "", candidate, flags=re.IGNORECASE)
            if candidate.lower() not in STOPWORDS_NOT_NAMES:
                return candidate.title()

    # If the agent just asked for their name, accept a short 1-2 word answer
    prompt_l = last_agent_prompt.lower()
    if any(k in prompt_l for k in ["shubh naam", "your name", "naam jaan", "may i know who"]):
        words = re.findall(r"[a-zA-Z]+", text.strip())
        if 1 <= len(words) <= 2 and all(w.lower() not in STOPWORDS_NOT_NAMES for w in words):
            return " ".join(words).title()

    return None


def extract_budget(text: str, last_agent_prompt: str = "") -> Optional[str]:
    lower = text.lower().replace(",", "")
    # Handle corrections like "15k nahi 12k" -> take segment after "nahi" if another budget follows
    if "nahi" in lower:
        parts = lower.split("nahi")
        if re.search(r"\d", parts[-1]):
            lower = parts[-1]

    # Range like "15 se 18 hazaar" or "12-15k" or "12k to 15k"
    range_m = re.search(
        r"(\d+(?:\.\d+)?)\s*(k|hazaar|hazar|thousand)?\s*(?:se|to|-)\s*(\d+(?:\.\d+)?)\s*(k|hazaar|hazar|thousand)?",
        lower,
    )
    if range_m:
        n1 = float(range_m.group(1))
        u1 = range_m.group(2)
        n2 = float(range_m.group(3))
        u2 = range_m.group(4)
        if u2 and not u1 and n1 < 100:
            n1 *= 1000
        elif u1 or n1 < 100:
            n1 = n1 * 1000 if n1 < 100 else n1
        if u2 or n2 < 100:
            n2 = n2 * 1000 if n2 < 100 else n2
        return f"{int(n1)}-{int(n2)}"

    # Single value with unit: 15k, 12 hazaar, 20000
    single_unit = re.search(r"\b(\d+(?:\.\d+)?)\s*(k|hazaar|hazar|thousand)\b", lower)
    if single_unit:
        val = float(single_unit.group(1))
        if val < 500:
            val *= 1000
        return str(int(val))

    # Plain 4-5 digit INR number (e.g. 8000, 12000, 25000)
    plain_num = re.search(r"\b(\d{4,5})\b", lower)
    if plain_num:
        return plain_num.group(1)

    # Short answer when agent specifically asked for budget (e.g. "around 15")
    if "budget" in last_agent_prompt.lower():
        short_num = re.search(r"\b(\d{1,2})\b", lower)
        if short_num:
            return str(int(short_num.group(1)) * 1000)

    return None


def extract_gender_or_room(text: str) -> Optional[str]:
    lower = _strip_negated_phrases(
        text, ["single", "double", "triple", "sharing", "male", "female", "boys", "girls"]
    )
    if any(k in lower for k in ["single room", "single private", "private room", "single"]):
        return "Single Room"
    if any(k in lower for k in ["double sharing", "2 sharing"]):
        return "Double Sharing"
    if any(k in lower for k in ["triple sharing", "3 sharing"]):
        return "Triple Sharing"
    if "sharing" in lower:
        return "Sharing"
    if any(k in lower for k in ["boys pg", "boys", "male", "gents"]):
        return "Male"
    if any(k in lower for k in ["girls pg", "girls", "female", "ladies"]):
        return "Female"
    if any(k in lower for k in ["co-ed", "coed", "unisex"]):
        return "Co-ed"
    return None


def extract_move_in_date(text: str, last_agent_prompt: str = "") -> Optional[str]:
    lower = text.lower()
    if any(k in lower for k in ["immediate", "immediately", "turant", "asap"]):
        return "Immediate"
    if any(k in lower for k in ["within a week", "this week", "is hafte", "ek hafte"]):
        return "Within 1 week"
    if any(k in lower for k in ["next week", "agle hafte"]):
        return "Next week"

    date_m = re.search(
        r"\b(\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|aug|august|sep|sept|september|oct|october|nov|november|dec|december))\b",
        lower,
    )
    if date_m:
        return date_m.group(1).title()

    if "mid" in lower and "month" in lower:
        return "Mid next month"
    if "next month" in lower or "agla mahina" in lower:
        if "first" in lower or "1st" in lower:
            return "1st of next month"
        return "Next month"

    return None


def extract_stay_duration(text: str, last_agent_prompt: str = "") -> Optional[str]:
    lower = text.lower()
    m = re.search(r"\b(\d{1,2})\s*(months?|mahine|mahina|years?|saal|yrs?)\b", lower)
    if m:
        num = m.group(1)
        unit = m.group(2)
        if unit.startswith(("y", "saal")):
            return f"{num} year" if num == "1" else f"{num} years"
        return f"{num} month" if num == "1" else f"{num} months"

    if "ek saal" in lower:
        return "1 year"
    if "short term" in lower:
        return "Short term"
    if "long term" in lower:
        return "Long term"
    return None


def extract_callback_time(text: str) -> Optional[str]:
    lower = text.lower()
    parts = []
    time_m = re.search(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm|baje))\b", lower)
    if time_m:
        parts.append(time_m.group(1))
    elif any(k in lower for k in ["shaam", "evening"]):
        parts.append("Evening")
    elif any(k in lower for k in ["kal", "tomorrow"]):
        parts.append("Tomorrow")
    elif any(k in lower for k in ["subah", "morning"]):
        parts.append("Morning")

    if "whatsapp" in lower:
        parts.append("WhatsApp")

    return " / ".join(parts) if parts else None


def extract_slots_from_transcript(
    transcript: List[Dict[str, str]], metadata: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Build current slot state from incoming metadata and conversation history."""
    metadata = metadata or {}
    slots = {
        "caller_name": (metadata.get("customer_name") or "").strip() or None,
        "phone_number": (metadata.get("phone_number") or "").strip() or None,
        "city": extract_city(metadata.get("city") or "") if metadata.get("city") else None,
        "preferred_locality": None,
        "gender_pg_type": (metadata.get("gender") or "").strip() or None,
        "monthly_budget": (metadata.get("budget") or "").strip() or None,
        "move_in_date": None,
        "stay_duration": None,
        "callback_time": None,
        "city_confirmed": False,
        "budget_confirmed": False,
        "gender_confirmed": False,
    }

    last_agent_msg = ""
    for turn in transcript:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if not content:
            continue

        if role == "assistant":
            last_agent_msg = content
            continue
        if role != "user":
            continue

        name = extract_name(content, last_agent_msg)
        if name:
            slots["caller_name"] = name

        city = extract_city(content)
        if city:
            slots["city"] = city
            slots["city_confirmed"] = True

        locality = extract_locality(content)
        if locality:
            slots["preferred_locality"] = locality

        room = extract_gender_or_room(content)
        if room:
            slots["gender_pg_type"] = room
            slots["gender_confirmed"] = True

        budget = extract_budget(content, last_agent_msg)
        if budget:
            slots["monthly_budget"] = budget
            slots["budget_confirmed"] = True

        move_in = extract_move_in_date(content, last_agent_msg)
        if move_in:
            slots["move_in_date"] = move_in

        duration = extract_stay_duration(content, last_agent_msg)
        if duration:
            slots["stay_duration"] = duration

        cb = extract_callback_time(content)
        if cb:
            slots["callback_time"] = cb

        # If agent asked to confirm an existing metadata field and user said yes
        lower_u = content.lower()
        affirmed = bool(re.search(r"\b(haan|haanji|ha|yes|right|correct|sahi|bilkul|ji)\b", lower_u))
        if affirmed:
            prompt_l = last_agent_msg.lower()
            if slots["city"] and slots["city"].lower() in prompt_l:
                slots["city_confirmed"] = True
            if slots["monthly_budget"] and str(slots["monthly_budget"]).lower() in prompt_l:
                slots["budget_confirmed"] = True
            if slots["gender_pg_type"] and slots["gender_pg_type"].lower() in prompt_l:
                slots["gender_confirmed"] = True

    return slots


def extract_post_call_data(
    transcript: List[Dict[str, str]],
    metadata: Optional[Dict[str, Any]] = None,
    llm_client: Any = None,
) -> Dict[str, Any]:
    """Extract clean, structured post-call CRM variables from the call transcript."""
    metadata = metadata or {}
    user_turns = [t.get("content", "").strip() for t in transcript if t.get("role") == "user" and t.get("content")]

    if not user_turns:
        return {
            "caller_name": (metadata.get("customer_name") or "").strip() or None,
            "city": (metadata.get("city") or "").strip() or None,
            "preferred_locality": None,
            "gender_pg_type": (metadata.get("gender") or "").strip() or None,
            "monthly_budget": (metadata.get("budget") or "").strip() or None,
            "move_in_date": None,
            "stay_duration": None,
            "call_outcome": "no_answer",
            "callback_time": None,
            "language_used": "Hinglish",
            "call_summary": "No conversation recorded (caller disconnected before speaking).",
        }

    slots = extract_slots_from_transcript(transcript, metadata)
    user_joined = " ".join(user_turns).lower()
    lang = detect_language(user_turns)

    # Determine outcome from user turns
    if any(k in user_joined for k in ["wrong number", "galat number", "wrong person"]):
        outcome = "wrong_number"
        summary = "Wrong number reached; caller does not match lead record."
    elif any(k in user_joined for k in ["not interested", "nahi chahiye", "already pg", "already flat", "flat mil gaya", "pg mil gaya", "cancel", "zaroorat nahi", "found a place"]):
        outcome = "not_interested"
        summary = "Caller is no longer looking for a PG or already found accommodation."
    elif any(k in user_joined for k in ["busy", "meeting", "drive", "driving", "baad me", "baad mein", "call later", "time nahi"]):
        outcome = "busy_callback"
        cb = slots["callback_time"] or "Callback requested"
        summary = f"Caller was busy during the call ({cb})."
    else:
        outcome = "interested"
        parts = []
        if slots["city"]:
            loc = f" ({slots['preferred_locality']})" if slots["preferred_locality"] else ""
            parts.append(f"{slots['city']}{loc}")
        if slots["gender_pg_type"]:
            parts.append(slots["gender_pg_type"])
        if slots["monthly_budget"]:
            parts.append(f"budget INR {slots['monthly_budget']}")
        if slots["move_in_date"]:
            parts.append(f"move-in {slots['move_in_date']}")
        if slots["stay_duration"]:
            parts.append(f"for {slots['stay_duration']}")
        detail_str = ", ".join(parts) if parts else "details partially collected"
        summary = f"Lead interested in PG accommodation: {detail_str}."

    result = {
        "caller_name": slots["caller_name"] or "Unspecified",
        "city": slots["city"] or "Other",
        "preferred_locality": slots["preferred_locality"],
        "gender_pg_type": slots["gender_pg_type"] or "Unspecified",
        "monthly_budget": slots["monthly_budget"] or "Unspecified",
        "move_in_date": slots["move_in_date"] or "Unspecified",
        "stay_duration": slots["stay_duration"] or "Unspecified",
        "call_outcome": outcome,
        "callback_time": slots["callback_time"],
        "language_used": lang,
        "call_summary": summary,
    }

    # If an external LLM client is configured, let it refine summary/fields while preserving schema
    if llm_client is not None and getattr(llm_client, "client", None) is not None:
        try:
            formatted = "\n".join(
                f"{t.get('role', 'speaker').upper()}: {t.get('content', '')}"
                for t in transcript
                if t.get("role") in ("user", "assistant")
            )
            prompt = (
                "Extract PG Finder CRM JSON with keys: caller_name, city (Gurgaon/Bangalore/Chennai/Other), "
                "preferred_locality, gender_pg_type, monthly_budget, move_in_date, stay_duration, "
                "call_outcome (interested/busy_callback/wrong_number/not_interested), callback_time, "
                "language_used (Hinglish/English/Hindi), call_summary.\n\n"
                f"METADATA: {json.dumps(metadata)}\nTRANSCRIPT:\n{formatted}"
            )
            resp = llm_client.client.chat.completions.create(
                model=llm_client.model,
                messages=[
                    {"role": "system", "content": "Output valid JSON only."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
            )
            raw = resp.choices[0].message.content.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1].rsplit("\n", 1)[0].strip()
            parsed = json.loads(raw)
            for k in result:
                if parsed.get(k) not in (None, ""):
                    result[k] = parsed[k]
        except Exception as e:
            logger.warning(f"LLM extraction skipped, using deterministic extractor: {e}")

    return result
