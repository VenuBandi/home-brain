"""
WhatsApp messenger via Beeper Desktop MCP.
Posts to the "Agent Council" group only — never touches other chats.

Setup:
1. Create a WhatsApp group called "Agent Council" in Beeper, add yourself
2. Set BEEPER_TOKEN and AGENT_COUNCIL_CHAT_ID in your .env
   (get token from: Beeper Desktop → settings → developer → Authorization header)
"""
import httpx
import os


BEEPER_API = os.getenv("BEEPER_MCP_URL", "http://localhost:23373").rstrip("/")


def _headers() -> dict:
    token = os.environ.get("BEEPER_TOKEN", "")
    if not token:
        raise RuntimeError("Set BEEPER_TOKEN in .env — get it from Beeper Desktop settings → developer → Authorization header")
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


class WhatsAppMessenger:
    def __init__(self):
        self.chat_id = os.environ.get("AGENT_COUNCIL_CHAT_ID", "")
        if not self.chat_id:
            print("[whatsapp] WARNING: AGENT_COUNCIL_CHAT_ID not set")

    async def send(self, text: str) -> bool:
        if os.getenv("ENABLE_WHATSAPP", "true").strip().lower() in {"0", "false", "no", "off"}:
            return False
        if not self.chat_id:
            print(f"[whatsapp] NO CHAT ID — message:\n{text}")
            return False
        try:
            # Beeper accepts localChatID (numeric like "11") or full matrix ID
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    f"{BEEPER_API}/v1/chats/{self.chat_id}/messages",
                    headers=_headers(), json={"text": text},
                )
            if resp.status_code in (200, 201):
                print(f"[whatsapp] ✓ sent ({len(text)} chars)")
                return True
            print(f"[whatsapp] failed {resp.status_code}: {resp.text[:200]}")
            return False
        except Exception as e:
            print(f"[whatsapp] error: {e}")
            return False


async def find_agent_council():
    """Search Beeper for 'Agent Council' and print the chat ID to set in .env"""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{BEEPER_API}/v1/chats/search?q=Agent+Council", headers=_headers(),
        )
        resp.raise_for_status()
    data = resp.json()
    # Beeper API returns 'items' not 'chats'
    all_chats = data.get("items", data.get("chats", []))
    matches = [c for c in all_chats if "agent council" in (c.get("title","") or "").lower()]
    if not matches:
        print(f"No 'Agent Council' chat found among {len(all_chats)} chats.")
        print("Create it in Beeper (WhatsApp group), send one message to it, then run again.")
        print("\nAll chats:")
        for c in all_chats:
            print(f"  [{c.get('localChatID','?')}] {c.get('network','?'):12s} {c.get('title','')!r}")
        return
    for c in matches:
        cid = c.get("localChatID") or c.get("id")
        print(f"FOUND: id={cid}  name={c.get('title','')}  network={c.get('network','')}")
        print(f"  → Add to .env:  AGENT_COUNCIL_CHAT_ID={cid}")
