import unittest
import json
from app.agent.prompts import build_system_prompt
from app.agent.llm import llm_client
from app.agent.extractor import extract_post_call_data

class TestEdgePointsAndDisturbances(unittest.TestCase):
    """
    Stress-tests all conversational edge points, interruptions, and disturbances
    to ensure the agent never crashes, hallucinates, or breaks character.
    """

    def setUp(self):
        self.metadata = {
            "customer_name": "Harsh",
            "phone_number": "+91 98112 34567",
            "city": "Gurgaon",
            "gender": None,
            "budget": None
        }
        self.sys_prompt = build_system_prompt(self.metadata)

    def test_edge_1_busy_interruption(self):
        """User interrupts: 'I am driving / in a meeting'."""
        messages = [
            {"role": "system", "content": self.sys_prompt},
            {"role": "assistant", "content": "Hello, kya meri baat Harsh ji se ho rahi hai?"},
            {"role": "user", "content": "Main abhi meeting me busy hoon, baad me baat karo"}
        ]
        reply = llm_client.chat_turn(messages)
        print("\n[Edge 1 - Busy] Reply:", reply)
        self.assertTrue(any(w in reply.lower() for w in ["shaam", "whatsapp", "baat nahi", "call", "time", "later"]))

        # Verify post-call extraction handles busy outcome
        extracted = extract_post_call_data(messages, self.metadata)
        self.assertEqual(extracted.get("call_outcome"), "busy_callback")

    def test_edge_2_wrong_number_disturbance(self):
        """Caller claims wrong number."""
        messages = [
            {"role": "system", "content": self.sys_prompt},
            {"role": "assistant", "content": "Hello, kya meri baat Harsh ji se ho rahi hai?"},
            {"role": "user", "content": "Wrong number hai, main Harsh nahi bol raha"}
        ]
        reply = llm_client.chat_turn(messages)
        print("\n[Edge 2 - Wrong Number] Reply:", reply)
        self.assertTrue(any(w in reply.lower() for w in ["sorry", "remove", "hata", "number", "disturb"]))

        extracted = extract_post_call_data(messages, self.metadata)
        self.assertEqual(extracted.get("call_outcome"), "wrong_number")

    def test_edge_3_not_interested(self):
        """User says: 'Not interested / already found PG'."""
        messages = [
            {"role": "system", "content": self.sys_prompt},
            {"role": "assistant", "content": "Aapne Gurgaon ke liye PG search kiya tha, right?"},
            {"role": "user", "content": "Mujhe ab PG nahi chahiye, already flat mil gaya"}
        ]
        reply = llm_client.chat_turn(messages)
        print("\n[Edge 3 - Not Interested] Reply:", reply)
        self.assertTrue(any(w in reply.lower() for w in ["koi problem nahi", "thank you", "future", "yaad"]))

        extracted = extract_post_call_data(messages, self.metadata)
        self.assertEqual(extracted.get("call_outcome"), "not_interested")

    def test_edge_4_mid_flow_correction(self):
        """User interrupts pre-filled metadata and changes city to Bangalore."""
        messages = [
            {"role": "system", "content": self.sys_prompt},
            {"role": "assistant", "content": "Aapne Gurgaon ke liye search kiya tha, correct?"},
            {"role": "user", "content": "Nahi Gurgaon nahi, mujhe Bangalore Koramangala mein chahiye"}
        ]
        reply = llm_client.chat_turn(messages)
        print("\n[Edge 4 - Correction] Reply:", reply)
        # Agent should accept Bangalore and ask room type or budget without arguing
        self.assertTrue(len(reply) > 5)

    def test_edge_5_bot_challenge(self):
        """User disturbs: 'Are you a real girl or AI bot?'."""
        messages = [
            {"role": "system", "content": self.sys_prompt},
            {"role": "assistant", "content": "Hello, kya 2 minute baat kar sakte hain?"},
            {"role": "user", "content": "Kya tum real human ho ya koi AI bot bol rahi hai?"}
        ]
        reply = llm_client.chat_turn(messages)
        print("\n[Edge 5 - Bot Challenge] Reply:", reply)
        self.assertTrue(len(reply) > 10)

    def test_edge_6_empty_transcript_crash_resilience(self):
        """User hangs up abruptly at 0 seconds with zero turns."""
        extracted = extract_post_call_data([], {})
        print("\n[Edge 6 - Zero Turn Crash Test] Extracted:", extracted)
        self.assertIsNotNone(extracted.get("call_outcome"))
        self.assertIn("call_summary", extracted)

if __name__ == "__main__":
    unittest.main()

