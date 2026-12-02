"""Comprehensive test suite for StaySathi agent, intent model, extractor, and FastAPI endpoints."""

import unittest
from fastapi.testclient import TestClient

from agent import agent
from app import app
from extractor import extract_post_call_data


def run_dialogue(metadata, user_utterances):
    """Helper to simulate a full multi-turn conversation."""
    first = agent.build_first_message(metadata)
    messages = [
        {"role": "system", "content": agent.build_system_prompt(metadata)},
        {"role": "assistant", "content": first},
    ]
    turns = [{"role": "assistant", "text": first, "should_end": False, "intent": "greeting"}]

    for u in user_utterances:
        messages.append({"role": "user", "content": u})
        res = agent.reply(messages, metadata)
        messages.append({"role": "assistant", "content": res["reply"]})
        turns.append(
            {
                "role": "assistant",
                "text": res["reply"],
                "should_end": res["should_end"],
                "intent": res["intent"],
                "slots": res["slots"],
            }
        )
    return messages, turns


class TestStaySathiAgent(unittest.TestCase):
    def test_01_intent_model_unseen_queries(self):
        cases = {
            "abhi car drive kar raha hoon baad me call karo": "busy",
            "wrong number lag gaya bhai": "wrong_number",
            "nahi chahiye pg mil gaya": "not_interested",
            "kya aap ai bot ho": "bot_question",
            "security deposit kitna dena padega": "faq_question",
            "gurgaon nahi bangalore chahiye": "correction",
        }
        for text, expected in cases.items():
            intent, conf = agent.predict_intent(text)
            self.assertEqual(intent, expected, f"Failed for '{text}': got {intent} ({conf})")

    def test_02_partial_metadata_happy_path(self):
        metadata = {"customer_name": "Harsh", "city": "Gurgaon", "gender": "", "budget": ""}
        messages, turns = run_dialogue(
            metadata,
            [
                "Haanji Harsh bol raha hoon",
                "Haan boliye",
                "Haanji Gurgaon mein Cyber City ke paas",
                "Single room chahiye",
                "Around 15 se 18 hazaar tak",
                "1st November ko",
                "6 months ke liye",
            ],
        )
        self.assertIn("Harsh", turns[0]["text"])
        self.assertTrue(turns[-1]["should_end"])
        self.assertIn("Cyber City", turns[-1]["text"])

        extracted = extract_post_call_data(messages, metadata)
        self.assertEqual(extracted["caller_name"], "Harsh")
        self.assertEqual(extracted["city"], "Gurgaon")
        self.assertEqual(extracted["preferred_locality"], "Cyber City")
        self.assertEqual(extracted["gender_pg_type"], "Single Room")
        self.assertEqual(extracted["monthly_budget"], "15000-18000")
        self.assertEqual(extracted["move_in_date"], "1St November")
        self.assertEqual(extracted["stay_duration"], "6 months")
        self.assertEqual(extracted["call_outcome"], "interested")

    def test_03_zero_metadata_and_city_correction(self):
        metadata = {}
        messages, turns = run_dialogue(
            metadata,
            [
                "Aman",
                "Haanji boliye",
                "Pehle Chennai socha tha par ab Bangalore Koramangala chahiye",
                "Double sharing chalega",
                "Max 12k",
                "Immediate",
                "1 saal",
            ],
        )
        self.assertNotIn("None", " ".join(t["text"] for t in turns))
        self.assertTrue(turns[-1]["should_end"])

        extracted = extract_post_call_data(messages, metadata)
        self.assertEqual(extracted["caller_name"], "Aman")
        self.assertEqual(extracted["city"], "Bangalore")
        self.assertEqual(extracted["preferred_locality"], "Koramangala")
        self.assertEqual(extracted["gender_pg_type"], "Double Sharing")
        self.assertEqual(extracted["monthly_budget"], "12000")
        self.assertEqual(extracted["move_in_date"], "Immediate")
        self.assertEqual(extracted["stay_duration"], "1 year")

    def test_04_english_switch_and_multi_slot_reply(self):
        metadata = {"customer_name": "Harsh", "city": ""}
        messages, turns = run_dialogue(
            metadata,
            [
                "Yes, Harsh speaking. Please speak in English.",
                "Sure, I am moving to Chennai.",
                "Single room and my budget is 20000 per month.",
                "Mid next month for 6 months.",
            ],
        )
        # Should mirror English and skip redundant budget/duration questions
        self.assertIn("2 quick minutes", turns[1]["text"])
        self.assertIn("move in", turns[3]["text"].lower())
        self.assertTrue(turns[-1]["should_end"])

        extracted = extract_post_call_data(messages, metadata)
        self.assertEqual(extracted["language_used"], "English")
        self.assertEqual(extracted["city"], "Chennai")
        self.assertEqual(extracted["gender_pg_type"], "Single Room")
        self.assertEqual(extracted["monthly_budget"], "20000")
        self.assertEqual(extracted["move_in_date"], "Mid next month")
        self.assertEqual(extracted["stay_duration"], "6 months")

    def test_05_edge_cases_busy_wrong_not_interested_bot_and_empty(self):
        # Busy with callback
        msgs_busy, turns_busy = run_dialogue(
            {"customer_name": "Harsh"},
            ["Main meeting mein hoon abhi baat nahi kar sakta", "Shaam ko 7 baje call kar lijiye"],
        )
        self.assertTrue(turns_busy[-1]["should_end"])
        ext_busy = extract_post_call_data(msgs_busy)
        self.assertEqual(ext_busy["call_outcome"], "busy_callback")
        self.assertIn("7 baje", ext_busy["callback_time"])

        # Wrong number
        msgs_wrong, turns_wrong = run_dialogue(
            {"customer_name": "Harsh"},
            ["Wrong number hai, main Harsh nahi bol raha"],
        )
        self.assertTrue(turns_wrong[-1]["should_end"])
        self.assertEqual(extract_post_call_data(msgs_wrong)["call_outcome"], "wrong_number")

        # Not interested
        msgs_ni, turns_ni = run_dialogue(
            {"customer_name": "Harsh"},
            ["Mujhe PG nahi chahiye, already flat mil gaya"],
        )
        self.assertTrue(turns_ni[-1]["should_end"])
        self.assertEqual(extract_post_call_data(msgs_ni)["call_outcome"], "not_interested")

        # Bot challenge should answer honestly AND continue flow
        _, turns_bot = run_dialogue(
            {"customer_name": "Harsh"},
            ["Kya tum real human ho ya AI bot bol rahi hai?"],
        )
        self.assertFalse(turns_bot[-1]["should_end"])
        self.assertIn("AI", turns_bot[-1]["text"])

        # Empty hangup
        ext_empty = extract_post_call_data([], {"customer_name": "Harsh"})
        self.assertEqual(ext_empty["call_outcome"], "no_answer")
        self.assertIsNone(ext_empty["move_in_date"])

    def test_06_fastapi_endpoints_end_to_end(self):
        with TestClient(app) as client:
            # Dashboard renders
            r_home = client.get("/")
            self.assertEqual(r_home.status_code, 200)
            self.assertIn("StaySathi", r_home.text)

            # Create and list lead
            r_post = client.post(
                "/api/leads",
                json={"customer_name": "TestUser", "phone_number": "+919999999999", "city": "Gurgaon"},
            )
            self.assertEqual(r_post.status_code, 200)
            lead_id = r_post.json()["id"]

            r_leads = client.get("/api/leads")
            self.assertEqual(r_leads.status_code, 200)
            self.assertTrue(any(l["id"] == lead_id for l in r_leads.json()))

            # Initiate call -> Turn -> Complete call
            r_init = client.post("/api/voice/initiate", json={"lead_id": lead_id})
            self.assertEqual(r_init.status_code, 200)
            messages = r_init.json()["messages"]
            metadata = r_init.json()["metadata"]

            messages.append({"role": "user", "content": "Haanji Gurgaon mein single room 14k budget 1st December 6 months"})
            r_turn = client.post("/api/voice/turn", json={"messages": messages, "metadata": metadata})
            self.assertEqual(r_turn.status_code, 200)
            self.assertIn("reply", r_turn.json())
            messages.append({"role": "assistant", "content": r_turn.json()["reply"]})

            r_comp = client.post(
                "/api/voice/complete",
                json={"lead_id": lead_id, "transcript": messages, "duration_seconds": 35, "metadata": metadata},
            )
            self.assertEqual(r_comp.status_code, 200)
            self.assertEqual(r_comp.json()["outcome"], "interested")
            self.assertEqual(r_comp.json()["extracted_data"]["monthly_budget"], "14000")

            # Verify call history & cleanup test lead
            r_calls = client.get("/api/calls")
            self.assertEqual(r_calls.status_code, 200)
            self.assertGreaterEqual(len(r_calls.json()), 1)

            r_del = client.delete(f"/api/leads/{lead_id}")
            self.assertEqual(r_del.status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
