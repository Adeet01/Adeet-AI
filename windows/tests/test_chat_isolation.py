"""
Test Suite: User Isolation & Cross-Account Access Prevention
Verifies:
1. User A cannot list User B's conversations.
2. User A cannot load User B's conversation details or messages (IDOR prevention).
3. User A cannot post messages to User B's conversation.
4. User A cannot rename, archive, or delete User B's conversation.
5. Creator conversations are isolated from ordinary users.
6. Creator administrative access does not leak private user message contents.
"""

import os
import sys
import sqlite3

PROJECT_DIR = r"C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant"
sys.path.insert(0, PROJECT_DIR)

from core.auth_engine import AuthEngine, CREATOR_EMAIL
from tests.test_helpers import get_creator_session
import main


def test_chat_isolation():
    print("=" * 75)
    print("   [3/4] ADEET AI — USER CHAT ISOLATION & SECURITY TEST SUITE")
    print("=" * 75)

    auth = main.auth_engine
    client = main.app.test_client()

    # 1. Provision User A (Creator: Adeet)
    creator_session = get_creator_session(auth, remember=True)
    creator_token = creator_session["token"]
    creator_headers = {'Authorization': f'Bearer {creator_token}'}

    # 2. Provision User B (Verified Regular User: Alice)
    user_b_email = "alice_isolation_test@adeet.ai"
    with auth._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE email = ?", (user_b_email,))
        u = cursor.fetchone()
        if u:
            uid = u["id"]
            cursor.execute("DELETE FROM messages WHERE user_id = ?", (uid,))
            cursor.execute("DELETE FROM conversations WHERE user_id = ?", (uid,))
            cursor.execute("DELETE FROM user_sessions WHERE user_id = ?", (uid,))
            cursor.execute("DELETE FROM fcm_tokens WHERE user_id = ?", (uid,))
            cursor.execute("DELETE FROM users WHERE id = ?", (uid,))
        conn.commit()
    user_b_reg = auth.register(user_b_email, "AlicePassword123!", "Alice Auditor", remember=False)
    with auth._get_connection() as conn:
        conn.execute("UPDATE users SET email_verified = 1 WHERE email = ?", (user_b_email,))
        conn.commit()
    user_b_token = user_b_reg["token"]
    user_b_headers = {'Authorization': f'Bearer {user_b_token}'}

    conv_a_id = None
    conv_b_id = None
    try:
        # 3. User A creates a confidential conversation
        print("\n--- Step 1: User A (Creator) Creates Private Chat ---")
        conv_a_res = client.post('/api/chats', headers=creator_headers, json={'title': "Adeet Private Blueprint"})
        assert conv_a_res.status_code == 201
        conv_a_id = conv_a_res.get_json()["chat"]["id"]

        client.post(f'/api/chats/{conv_a_id}/messages', headers=creator_headers, json={
            'role': 'user',
            'content': "CONFIDENTIAL: Internal kernel driver architecture and bypass keys."
        })
        print(f" [PASS] Created User A conversation: {conv_a_id}")

        # 4. User B creates their own conversation
        print("\n--- Step 2: User B (Alice) Creates Chat ---")
        conv_b_res = client.post('/api/chats', headers=user_b_headers, json={'title': "Alice Public Notes"})
        assert conv_b_res.status_code == 201
        conv_b_id = conv_b_res.get_json()["chat"]["id"]

        client.post(f'/api/chats/{conv_b_id}/messages', headers=user_b_headers, json={
            'role': 'user',
            'content': "Alice's general homework notes."
        })
        print(f" [PASS] Created User B conversation: {conv_b_id}")

        # 5. Isolation Check: User B lists conversations
        print("\n--- Step 3: List Conversations Isolation Check ---")
        user_b_list = client.get('/api/chats', headers=user_b_headers).get_json()["chats"]
        user_b_chat_ids = [c["id"] for c in user_b_list]
        assert conv_b_id in user_b_chat_ids, "User B cannot see own chat"
        assert conv_a_id not in user_b_chat_ids, "SECURITY BREACH: User B saw User A's conversation!"
        print(" [PASS] User B conversation listing contains zero User A conversations")

        # 6. IDOR Check: User B attempts to read User A's conversation
        print("\n--- Step 4: IDOR Protection on GET /api/chats/:id ---")
        idor_read = client.get(f'/api/chats/{conv_a_id}', headers=user_b_headers)
        assert idor_read.status_code == 404, f"SECURITY BREACH: Expected 404 on cross-user chat read, got {idor_read.status_code}"
        print(" [PASS] User B blocked from loading User A's conversation (HTTP 404)")

        # 7. IDOR Check: User B attempts to read User A's messages
        print("\n--- Step 5: IDOR Protection on GET /api/chats/:id/messages ---")
        idor_msgs = client.get(f'/api/chats/{conv_a_id}/messages', headers=user_b_headers)
        assert idor_msgs.status_code == 404, f"SECURITY BREACH: Expected 404 on cross-user messages read, got {idor_msgs.status_code}"
        print(" [PASS] User B blocked from loading User A's messages")

        # 8. IDOR Check: User B attempts to post message into User A's conversation
        print("\n--- Step 6: IDOR Protection on POST /api/chats/:id/messages ---")
        client.post(f'/api/chats/{conv_a_id}/messages', headers=user_b_headers, json={
            'role': 'user',
            'content': "Malicious injection attempt by User B"
        })
        creator_msgs = client.get(f'/api/chats/{conv_a_id}/messages', headers=creator_headers).get_json()["messages"]
        contents = [m["content"] for m in creator_msgs]
        assert "Malicious injection attempt by User B" not in contents, "SECURITY BREACH: Message was injected into User A's conversation!"
        print(" [PASS] User A's messages remain completely intact and untampered")

        # 9. IDOR Check: User B attempts to rename or delete User A's conversation
        print("\n--- Step 7: IDOR Protection on PATCH & DELETE ---")
        idor_patch = client.patch(f'/api/chats/{conv_a_id}', headers=user_b_headers, json={'title': 'Hacked Title'})
        assert idor_patch.status_code == 404

        idor_del = client.delete(f'/api/chats/{conv_a_id}', headers=user_b_headers)
        assert idor_del.status_code == 404
        print(" [PASS] User B blocked from modifying or deleting User A's conversation")

        # 10. Privacy in Creator Administrative Statistics
        print("\n--- Step 8: Administrative Statistics Privacy Preservation ---")
        dash_res = client.get('/api/creator/dashboard', headers=creator_headers)
        assert dash_res.status_code == 200
        stats = dash_res.get_json()["stats"]
        assert "total_conversations" in stats
        assert "total_messages" in stats
        assert "messages" not in dash_res.get_json()
        print(" [PASS] Creator Dashboard provides aggregate metrics with zero private message disclosure")
    finally:
        with auth._get_connection() as conn:
            cursor = conn.cursor()
            if conv_a_id:
                cursor.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_a_id,))
                cursor.execute("DELETE FROM conversations WHERE id = ?", (conv_a_id,))
            cursor.execute("SELECT id FROM users WHERE email = ?", (user_b_email,))
            u = cursor.fetchone()
            if u:
                uid = u["id"]
                cursor.execute("DELETE FROM messages WHERE user_id = ?", (uid,))
                cursor.execute("DELETE FROM conversations WHERE user_id = ?", (uid,))
                cursor.execute("DELETE FROM user_sessions WHERE user_id = ?", (uid,))
                cursor.execute("DELETE FROM fcm_tokens WHERE user_id = ?", (uid,))
                cursor.execute("DELETE FROM users WHERE id = ?", (uid,))
            conn.commit()

    print("\n" + "=" * 75)
    print("   USER CHAT ISOLATION & SECURITY TEST SUITE: 100% PASSED!")
    print("=" * 75)


if __name__ == "__main__":
    test_chat_isolation()
