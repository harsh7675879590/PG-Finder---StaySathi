"""Simple terminal simulator for StaySathi Voice AI."""

import json
from agent import agent
from extractor import extract_post_call_data


def main():
    print("=" * 55)
    print("  PG Finder - StaySathi CLI Simulator")
    print("=" * 55)

    name = input("Customer name [Enter for 'Harsh', '-' for blank]: ").strip()
    name = "" if name == "-" else (name or "Harsh")

    city = input("City [Enter for 'Gurgaon', '-' for blank]: ").strip()
    city = "" if city == "-" else (city or "Gurgaon")

    budget = input("Budget [Enter to leave blank]: ").strip()

    metadata = {
        "customer_name": name,
        "phone_number": "+91 98112 34567",
        "city": city,
        "gender": "",
        "budget": budget,
    }

    first_msg = agent.build_first_message(metadata)
    messages = [
        {"role": "system", "content": agent.build_system_prompt(metadata)},
        {"role": "assistant", "content": first_msg},
    ]

    print(f"\nStaySathi: {first_msg}")

    while True:
        try:
            user_text = input("\nYou: ").strip()
        except (KeyboardInterrupt, EOFError):
            break

        if not user_text or user_text.lower() in {"exit", "quit"}:
            break

        messages.append({"role": "user", "content": user_text})
        res = agent.reply(messages, metadata)
        messages.append({"role": "assistant", "content": res["reply"]})

        print(f"StaySathi [{res['intent']}]: {res['reply']}")
        if res["should_end"]:
            print("\n[Call concluded naturally]")
            break

    print("\n--- Post-Call Extracted CRM Data ---")
    extracted = extract_post_call_data(messages, metadata, llm_client=agent)
    print(json.dumps(extracted, indent=2))


if __name__ == "__main__":
    main()
