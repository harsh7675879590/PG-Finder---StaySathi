"""StaySathi Conversational Voice AI Agent (Trained Intent Model + State Machine + Optional LLM)."""

import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib

from extractor import detect_language, extract_slots_from_transcript
from train import MODEL_PATH, train_and_save

logger = logging.getLogger(__name__)


class StaySathiAgent:
    def __init__(self):
        self.provider = os.getenv("LLM_PROVIDER", "openai").lower()
        self.model = os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.client = self._init_llm_client()
        self.intent_model = self._load_intent_model()

    def _init_llm_client(self):
        openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        groq_key = os.getenv("GROQ_API_KEY", "").strip()

        if openai_key and (self.provider == "openai" or not groq_key):
            try:
                from openai import OpenAI

                self.provider = "openai"
                self.model = os.getenv("LLM_MODEL", "gpt-4o-mini")
                return OpenAI(api_key=openai_key)
            except Exception as e:
                logger.warning(f"OpenAI init failed: {e}")

        if groq_key:
            try:
                from openai import OpenAI

                self.provider = "groq"
                self.model = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
                return OpenAI(api_key=groq_key, base_url="https://api.groq.com/openai/v1")
            except Exception as e:
                logger.warning(f"Groq init failed: {e}")

        return None

    def _load_intent_model(self):
        if not Path(MODEL_PATH).exists():
            logger.info("Intent model not found. Training from dataset...")
            train_and_save()
        try:
            return joblib.load(MODEL_PATH)
        except Exception as e:
            logger.warning(f"Could not load intent model: {e}")
            return None

    def build_first_message(self, metadata: Optional[Dict[str, Any]] = None) -> str:
        metadata = metadata or {}
        name = (metadata.get("customer_name") or "").strip()
        if name:
            return f"Hello, kya meri baat {name} ji se ho rahi hai? Main PG Finder se StaySathi bol rahi hoon."
        return (
            "Hello, main PG Finder se StaySathi bol rahi hoon. "
            "Aapne recently hamari website par PG search kiya tha, kya main aapka shubh naam jaan sakti hoon?"
        )

    def build_system_prompt(self, metadata: Optional[Dict[str, Any]] = None, slots: Optional[Dict[str, Any]] = None) -> str:
        metadata = metadata or {}
        slots = slots or {}

        known_lines = []
        for label, key in [
            ("Customer Name", "caller_name"),
            ("Phone Number", "phone_number"),
            ("City", "city"),
            ("Locality", "preferred_locality"),
            ("Gender / Room Type", "gender_pg_type"),
            ("Monthly Budget", "monthly_budget"),
            ("Move-in Date", "move_in_date"),
            ("Stay Duration", "stay_duration"),
        ]:
            val = slots.get(key) or metadata.get(key if key != "caller_name" else "customer_name")
            if val:
                known_lines.append(f"- {label}: {val}")
            else:
                known_lines.append(f"- {label}: [NOT YET COLLECTED]")

        return (
            "You are StaySathi, a friendly female customer success executive at PG Finder.\n"
            "Rules:\n"
            "1. Ask strictly ONE question per turn in 1-2 short sentences.\n"
            "2. Speak natural North Indian Hinglish (Latin script) or mirror English if the caller uses English.\n"
            "3. Never read out missing or blank fields.\n"
            "4. Never re-ask a slot already collected below.\n"
            "5. Handle busy, wrong number, not interested, bot questions, and corrections politely.\n\n"
            "CURRENT LEAD & SLOT STATE:\n" + "\n".join(known_lines)
        )

    def predict_intent(self, text: str) -> Tuple[str, float]:
        lower = text.strip().lower()
        # High-precision guardrails for unambiguous edge triggers
        if any(k in lower for k in ["wrong number", "galat number", "wrong person"]):
            return "wrong_number", 0.99
        if any(k in lower for k in ["not interested", "nahi chahiye", "already pg", "already flat", "flat mil gaya", "pg mil gaya", "found a place", "cancel ho gaya"]):
            return "not_interested", 0.98
        if any(k in lower for k in ["are you a bot", "ai bot", "robot ho", "ai ho", "human or ai", "machine"]):
            return "bot_question", 0.98
        if any(k in lower for k in ["busy", "meeting", "driving", "drive kar", "baad me", "baad mein", "call later", "time nahi"]):
            return "busy", 0.97

        if self.intent_model is not None and lower:
            probs = self.intent_model.predict_proba([lower])[0]
            idx = int(probs.argmax())
            return str(self.intent_model.classes_[idx]), float(probs[idx])
        return "provide_info", 0.5

    def _next_question(self, slots: Dict[str, Any], metadata: Dict[str, Any], lang: str, assistant_turns: List[str]) -> Tuple[str, bool]:
        """Return (question_or_closing_text, should_end_call)."""
        is_en = lang == "English"
        history_text = " ".join(assistant_turns).lower()

        # 1. Missing name
        if not slots["caller_name"]:
            return (
                ("May I know your good name please?" if is_en else "Kya main aapka shubh naam jaan sakti hoon?"),
                False,
            )

        # 2. Ask 2-minute permission once if no substantive stay slot has been discussed yet
        asked_permission = any(k in history_text for k in ["2 minute", "2 quick minutes", "convenient time"])
        has_any_requirement = any(
            [slots["city_confirmed"], slots["gender_confirmed"], slots["budget_confirmed"], slots["move_in_date"], slots["stay_duration"]]
        )
        if not asked_permission and not has_any_requirement:
            name_part = f" {slots['caller_name']}" if slots["caller_name"] else ""
            if is_en:
                return f"Hi{name_part}! I'm calling from PG Finder regarding your PG inquiry. Do you have 2 quick minutes to talk?", False
            return f"Hi{name_part} ji! Kya abhi 2 minute baat karne ka convenient time hai?", False

        # 3. City (confirm if from metadata, or collect if missing)
        if not slots["city"]:
            return (
                ("Which city are you looking for a PG in — Gurgaon, Bangalore, or Chennai?" if is_en else "Aap kis city mein PG dhoondh rahe hain — Gurgaon, Bangalore ya Chennai?"),
                False,
            )
        if not slots["city_confirmed"] and (metadata.get("city") or "").strip():
            return (
                (f"You inquired for a PG in {slots['city']}, is that right?" if is_en else f"Aapne {slots['city']} ke liye PG enquire kiya tha, right?"),
                False,
            )

        # 4. Gender / Room sharing preference
        if not slots["gender_pg_type"]:
            return (
                ("Are you looking for a single private room or sharing accommodation?" if is_en else "Aapko single private room chahiye ya sharing option chalega?"),
                False,
            )
        if not slots["gender_confirmed"] and (metadata.get("gender") or "").strip():
            return (
                (f"Just to confirm, you're looking for {slots['gender_pg_type']} accommodation, right?" if is_en else f"Aap {slots['gender_pg_type']} PG dekh rahe hain, right?"),
                False,
            )

        # 5. Monthly budget
        if not slots["monthly_budget"]:
            return (
                ("What is your approximate monthly budget in INR?" if is_en else "Aapka approximate monthly budget kitna rahega?"),
                False,
            )
        if not slots["budget_confirmed"] and (metadata.get("budget") or "").strip():
            return (
                (f"And your monthly budget is around {slots['monthly_budget']}, correct?" if is_en else f"Aur aapka monthly budget around {slots['monthly_budget']} hai, correct?"),
                False,
            )

        # 6. Move-in date
        if not slots["move_in_date"]:
            return (
                ("When are you planning to move in?" if is_en else "Aap kab tak shift karne ka plan kar rahe hain?"),
                False,
            )

        # 7. Stay duration
        if not slots["stay_duration"]:
            return (
                ("How long do you plan to stay, like 3 months, 6 months, or longer?" if is_en else "Aapka stay approximately kitne months ka rahega, jaise 3 ya 6 months?"),
                False,
            )

        # 8. All slots collected -> clean summary and close
        summary_items = [slots["city"]]
        if slots["preferred_locality"]:
            summary_items[0] = f"{slots['city']} ({slots['preferred_locality']})"
        summary_items.extend([slots["gender_pg_type"], f"budget {slots['monthly_budget']}", slots["move_in_date"], f"{slots['stay_duration']}"])
        summary_str = ", ".join(summary_items)

        if is_en:
            closing = (
                f"Perfect! I've noted down your requirements — {summary_str}. "
                "Our team will share verified PG photos and details on your WhatsApp within an hour. "
                "Thank you so much for your time, have a wonderful day ahead!"
            )
        else:
            closing = (
                f"Awesome! Maine aapki requirements note kar li hain — {summary_str}. "
                "Hamari property team verified PGs ki photos aur details 1 ghante mein aapke WhatsApp par share kar degi. "
                "Thank you so much for your time, have a wonderful day ahead!"
            )
        return closing, True

    def _state_machine_reply(
        self,
        messages: List[Dict[str, str]],
        metadata: Dict[str, Any],
        slots: Dict[str, Any],
        lang: str,
    ) -> Tuple[str, str, bool]:
        user_turns = [m["content"].strip() for m in messages if m.get("role") == "user" and m.get("content")]
        assistant_turns = [m["content"].strip() for m in messages if m.get("role") == "assistant" and m.get("content")]
        is_en = lang == "English"

        if not user_turns:
            return self.build_first_message(metadata), "greeting", False

        last_user = user_turns[-1]
        last_assistant = assistant_turns[-1] if assistant_turns else ""
        intent, _ = self.predict_intent(last_user)

        # If StaySathi just asked for callback time after user was busy
        if any(k in last_assistant.lower() for k in ["shaam ko call", "whatsapp par bhej", "call you back"]):
            cb = slots["callback_time"] or ("WhatsApp" if "whatsapp" in last_user.lower() else "a convenient time")
            msg = (
                f"Got it! I'll follow up around {cb}. Sorry for the disturbance, have a great day!"
                if is_en
                else f"Noted ji! Main {cb} par follow up karungi. Sorry for disturbing, have a great day!"
            )
            return msg, "busy", True

        if intent == "wrong_number":
            msg = (
                "Oh, I am really sorry for disturbing you! I will remove this number from our system right away. Have a good day!"
                if is_en
                else "Oh, I am really sorry for disturbing you! Main hamare system se ye number abhi hata deti hoon. Have a good day!"
            )
            return msg, intent, True

        if intent == "not_interested":
            msg = (
                "No problem at all! If you ever need PG accommodation in the future, feel free to check PG Finder. Thank you!"
                if is_en
                else "Koi problem nahi ji! Agar future mein kabhi PG ki requirement ho, toh PG Finder zaroor check kariyega. Thank you!"
            )
            return msg, intent, True

        if intent == "busy":
            if slots["callback_time"]:
                msg = (
                    f"Got it! I'll reach out via {slots['callback_time']}. Sorry for the disturbance, have a great day!"
                    if is_en
                    else f"Noted ji! Main {slots['callback_time']} par follow up karungi. Sorry for disturbing, have a great day!"
                )
                return msg, intent, True
            msg = (
                "No problem at all! Should I call you back in the evening or send the details on WhatsApp?"
                if is_en
                else "Arre bilkul koi baat nahi ji! Kya main aapko shaam ko call karu ya details WhatsApp par bhej doon?"
            )
            return msg, intent, False

        if intent == "goodbye":
            return "Thank you so much for your time, have a wonderful day ahead!", intent, True

        next_q, should_end = self._next_question(slots, metadata, lang, assistant_turns)

        if intent == "bot_question":
            prefix = (
                "Yes, I'm PG Finder's AI voice assistant to help you quickly find matching PGs. "
                if is_en
                else "Haanji, main PG Finder ki AI voice assistant hoon taaki aapko bina delay ke best options mil sakein. "
            )
            return prefix + next_q, intent, should_end

        if intent == "faq_question":
            prefix = (
                "Rent, deposit, and food amenities vary by property, and our team will share full details on WhatsApp. "
                if is_en
                else "Deposit, food aur amenities property pe depend karte hain ji, hamari team WhatsApp list mein sab details bhej degi. "
            )
            return prefix + next_q, intent, should_end

        # Acknowledge corrections or out-of-scope city smoothly
        if intent == "correction" and slots["city"]:
            ack = (
                f"Got it, I've updated your city to {slots['city']}. "
                if is_en
                else f"Noted ji, maine {slots['city']} update kar liya hai. "
            )
            return ack + next_q, intent, should_end

        if slots["city"] == "Other" and "gurgaon, bangalore" not in " ".join(assistant_turns).lower():
            ack = (
                "Currently we're live in Gurgaon, Bangalore, and Chennai, though I've noted your city preference. "
                if is_en
                else "Currently hum Gurgaon, Bangalore aur Chennai mein live hain, par maine aapki preference note kar li hai. "
            )
            return ack + next_q, intent, should_end

        # Crisp conversational acknowledgement before next question (unless closing)
        if not should_end and not next_q.startswith(("Hi", "Awesome", "Perfect")):
            ack = "Got it! " if is_en else "Theek hai ji. "
            return ack + next_q, intent, should_end

        return next_q, intent, should_end

    def reply(self, messages: List[Dict[str, str]], metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate StaySathi's next conversational turn with intent, slot state, and end flag."""
        metadata = metadata or {}
        slots = extract_slots_from_transcript(messages, metadata)
        user_turns = [m.get("content", "") for m in messages if m.get("role") == "user"]
        lang = detect_language(user_turns)

        last_user = user_turns[-1] if user_turns else ""
        intent, confidence = self.predict_intent(last_user)

        if self.client is not None:
            try:
                sys_prompt = self.build_system_prompt(metadata, slots)
                llm_messages = [{"role": "system", "content": sys_prompt}] + [
                    {"role": m["role"], "content": m["content"]}
                    for m in messages
                    if m.get("role") in ("user", "assistant")
                ]
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=llm_messages,
                    temperature=0.35,
                    max_tokens=140,
                )
                text = resp.choices[0].message.content.strip()
                should_end = any(
                    k in text.lower()
                    for k in ["wonderful day", "great day", "good day", "hata deti hoon", "remove this number"]
                )
                return {
                    "reply": text,
                    "intent": intent,
                    "confidence": round(confidence, 3),
                    "slots": slots,
                    "should_end": should_end,
                    "engine": f"{self.provider}:{self.model}",
                }
            except Exception as e:
                logger.warning(f"LLM API failed, falling back to trained state machine: {e}")

        text, sm_intent, should_end = self._state_machine_reply(messages, metadata, slots, lang)
        return {
            "reply": text,
            "intent": sm_intent,
            "confidence": round(confidence, 3),
            "slots": slots,
            "should_end": should_end,
            "engine": "trained-intent-state-machine",
        }


agent = StaySathiAgent()
