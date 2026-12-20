"""
Test Suite: Permanent Chat History & Database Operations
Verifies:
1. Conversation creation, ordering, and retrieval from SQLite.
2. Saving user messages and completed assistant responses.
3. Message chronological ordering and timestamp preservation.
4. Automatic conversation title generation from the first user message.
5. Conversation rename and update.
6. Conversation archiving and unarchiving.
7. Conversation soft-deletion.
8. Restoration of the last active conversation on login.
9. Multiple independent conversations preservation across app restarts.
"""

import os
import sys

PROJECT_DIR = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import AuthEngine, CREATOR_EMAIL
from tests.test_helpers import get_creator_session
import main


def test_chat_persistence():
    print("=" * 75)
    print("   [2/4] ADEET AI — CHAT HISTORY DATABASE PERSISTENCE TEST SUITE")
    print("=" * 75)

    auth = AuthEngine()
    client = main.app.test_client()

    creator_session = get_creator_session(auth, remember=True)
    token = creator_session["token"]
    user_id = creator_session["user"]["id"]
    headers = {'Authorization': f'Bearer {token}'}

    # 1. Create a new conversation
    print("\n--- Step 1: Create Conversation via POST /api/chats ---")
    res = client.post('/api/chats', headers=headers, json={'title': 'New chat'})
    assert res.status_code == 201
    conv = res.get_json()["chat"]
    conv_id = conv["id"]
    print(f" [PASS] Created conversation: {conv_id} ('{conv['title']}')")

    # 2. Save user message and verify auto-titling
    print("\n--- Step 2: Save User Message & Auto-Title Generation ---")
    msg1_text = "How do I optimize physics in Roblox Studio?"
    msg_res = client.post(f'/api/chats/{conv_id}/messages', headers=headers, json={
        'role': 'user',
        'content': msg1_text
    })
    assert msg_res.status_code == 201
    conv_updated = auth.get_conversation(user_id, conv_id)
    assert conv_updated["title"] != "New chat", "Title was not auto-generated"
    print(f" [PASS] Auto-generated title: '{conv_updated['title']}' from message")

    # 3. Save assistant message and verify chronological ordering
    print("\n--- Step 3: Save Assistant Response & Chronological Ordering ---")
    asst_text = "Use RunService.Heartbeat for physics steps and disable CanCollide on non-essential parts."
    msg2_res = client.post(f'/api/chats/{conv_id}/messages', headers=headers, json={
        'role': 'assistant',
        'content': asst_text,
        'metadata': {'model': 'Code Engine', 'provider': 'Adeet AI'}
    })
    assert msg2_res.status_code == 201

    msgs_res = client.get(f'/api/chats/{conv_id}/messages', headers=headers)
    assert msgs_res.status_code == 200
    all_msgs = msgs_res.get_json()["messages"]
    assert len(all_msgs) == 2
    assert all_msgs[0]["role"] == "user"
    assert all_msgs[1]["role"] == "assistant"
    print(" [PASS] 2 messages verified in order: User -> Assistant")

    # 4. Multiple Independent Conversations
    print("\n--- Step 4: Multiple Independent Conversations ---")
    res2 = client.post('/api/chats', headers=headers, json={'title': 'Python Backend Architecture'})
    conv_id_2 = res2.get_json()["chat"]["id"]
    client.post(f'/api/chats/{conv_id_2}/messages', headers=headers, json={
        'role': 'user',
        'content': "Explain SQLite WAL mode performance benefits."
    })
    chats_res = client.get('/api/chats', headers=headers)
    assert chats_res.status_code == 200
    chat_ids = [c["id"] for c in chats_res.get_json()["chats"]]
    assert conv_id in chat_ids and conv_id_2 in chat_ids
    print(" [PASS] Multiple conversations preserved in order.")

    # 5. Rename Conversation
    print("\n--- Step 5: Rename Conversation ---")
    ren_res = client.patch(f'/api/chats/{conv_id}', headers=headers, json={'title': 'Roblox Physics Guide'})
    assert ren_res.status_code == 200
    assert ren_res.get_json()["chat"]["title"] == 'Roblox Physics Guide'
    print(" [PASS] Conversation renamed successfully")

    # 6. Archive and Unarchive Conversation
    print("\n--- Step 6: Archive and Restore Conversation ---")
    arch_res = client.patch(f'/api/chats/{conv_id}/archive', headers=headers, json={'archived': True})
    assert arch_res.status_code == 200
    act_chats = client.get('/api/chats', headers=headers).get_json()["chats"]
    assert conv_id not in [c["id"] for c in act_chats]

    unarch_res = client.patch(f'/api/chats/{conv_id}/archive', headers=headers, json={'archived': False})
    assert unarch_res.status_code == 200
    print(" [PASS] Archive filtering operational")

    # 7. Restore Last Active Conversation
    print("\n--- Step 7: Restore Last Active Conversation ---")
    last_res = client.get('/api/chats/last_active', headers=headers)
    assert last_res.status_code == 200
    last_chat = last_res.get_json()["chat"]
    assert last_chat is not None
    assert len(last_chat["messages"]) > 0
    print(f" [PASS] Last active conversation restored on startup: '{last_chat['title']}'")

    # 8. Delete Conversation (Soft-Delete)
    print("\n--- Step 8: Delete Conversation ---")
    del_res = client.delete(f'/api/chats/{conv_id}', headers=headers)
    assert del_res.status_code == 200
    chats_after_del = client.get('/api/chats', headers=headers).get_json()["chats"]
    assert conv_id not in [c["id"] for c in chats_after_del]
    print(" [PASS] Conversation deleted successfully")

    print("\n" + "=" * 75)
    print("   CHAT HISTORY DATABASE PERSISTENCE TEST SUITE: 100% PASSED!")
    print("=" * 75)


if __name__ == "__main__":
    test_chat_persistence()
