"""
Nova AI / Adeet AI — Persistent True Self-Learning Memory Engine
Continuously learns from every message, speech nuance, slang, conquered bug,
architectural decision, and Adeet's unique development and conversational style.
Evolves core understanding and behavior over time without model retraining.
"""

import os
import re
import json
import datetime
import threading
import requests

try:
    from core.paths import get_memory_path
    MEMORY_FILE = get_memory_path()
except Exception:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    MEMORY_FILE = os.path.join(BASE_DIR, "persistent_memory.json")

DEFAULT_MEMORY = {
    "profile": {
        "name": "Adeet",
        "role": "Creator & Lead Software Engineer",
        "description": "Creator and lead software engineer of Adeet AI. Builds Roblox games, Python systems, and full-stack software."
    },
    "rules_and_corrections": [
        "Only apply the aggressive Grok Abuse personality to Grok Abuse mode — never leak profanity or aggressive tone into normal, code, or study modes.",
        "Never hallucinate dates or times — always consult the live hardware timestamp provided."
    ],
    "speech_patterns": [
        "Frequently uses natural Hinglish and Hindi colloquial terms: 'bhai', 'kaisa', 'scene', 'yaar'.",
        "Expects direct, punchy, unfiltered banter with zero corporate fluff or repetitive apologies.",
        "Switches between English and Hinglish smoothly depending on context — mirror his language switch immediately."
    ],
    "user_preferences": [
        "Prefers Datastore2 for Roblox persistent save systems.",
        "Loves developing Tycoon games and Obbies on Roblox Studio."
    ],
    "coding_style": [
        "Prefers 100% complete, runnable, production-ready code with zero placeholders or truncation.",
        "Roblox Luau: Prefers clean service references, robust leaderstats, debounce patterns, and explicit placement comments.",
        "Favors modular architecture with clean separation of client vs server logic.",
        "Values clear markdown code blocks with dedicated Copy and Save-to-Desktop buttons."
    ],
    "conquered_bugs": [
        "Fixed Roblox string routing bug where 'x' matched 'roblox' by establishing strict word boundaries and intent detection.",
        "Solved Chrome --app mode subprocess delegation where process returned exit 0 immediately by maintaining a persistent server thread.",
        "Eliminated multi-turn context loss by transitioning to native structured alternating Gemini message turns with 30-message retention."
    ],
    "project_knowledge": [
        "Building an advanced AI desktop operating assistant (Adeet AI / JARVIS) with voice, vision, PC control, and memory.",
        "Developing Roblox games including Obbies, Tycoons with Datastore2, and interactive game mechanics in Luau."
    ],
    "architectural_principles": [
        "Security-First: Always validate client inputs on Roblox RemoteEvents to prevent exploiters.",
        "Performance: Never run heavy O(N^2) loops inside RunService.Heartbeat or RenderStepped without throttling.",
        "Reliability: Multi-tier fallback chain (Flash-Lite -> Flash -> Offline Core) for zero API downtime."
    ],
    "learned_facts": []
}

class MemoryEngine:
    def __init__(self, memory_file=None):
        self.memory_file = memory_file or MEMORY_FILE
        self.lock = threading.RLock()
        self.memory = self._load()

    def _load(self):
        with self.lock:
            if os.path.exists(self.memory_file):
                try:
                    with open(self.memory_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        # Merge defaults if missing keys and sanitize unverified age/birthday profile fields
                        for k, v in DEFAULT_MEMORY.items():
                            if k not in data:
                                data[k] = v
                        prof = data.get("profile")
                        if isinstance(prof, dict):
                            changed = False
                            for stale_k in ("age", "birthday"):
                                if stale_k in prof:
                                    prof.pop(stale_k, None)
                                    changed = True
                            desc = str(prof.get("description") or "")
                            if any(tok in desc.lower() for tok in ("14-year-old", "turning 15", "nov 28", "november 28")):
                                prof["description"] = DEFAULT_MEMORY["profile"]["description"]
                                changed = True
                            if changed:
                                self._save(data)
                        return data
                except Exception as e:
                    print(f"[MemoryEngine Load Error]: {e}")
            # Initialize default
            self._save(DEFAULT_MEMORY)
            return dict(DEFAULT_MEMORY)

    def _save(self, data=None):
        import time as _t
        with self.lock:
            save_data = data if data is not None else self.memory
            tmp_file = f"{self.memory_file}.tmp"
            try:
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(save_data, f, indent=2, ensure_ascii=False)
                for _i in range(3):
                    try:
                        os.replace(tmp_file, self.memory_file)
                        break
                    except PermissionError:
                        _t.sleep(0.05)
                else:
                    with open(self.memory_file, "w", encoding="utf-8") as f:
                        json.dump(save_data, f, indent=2, ensure_ascii=False)
                    if os.path.exists(tmp_file):
                        os.remove(tmp_file)
            except Exception as e:
                print(f"[MemoryEngine Save Error]: {e}")
                try:
                    if os.path.exists(tmp_file):
                        os.remove(tmp_file)
                except Exception:
                    pass

    @staticmethod
    def _score_relevance(text: str, query_tokens: set) -> int:
        if not query_tokens or not text:
            return 0
        t_low = text.lower()
        return sum(1 for tok in query_tokens if tok in t_low)

    def _select_relevant(self, items, query: str = "", limit: int = 3, is_fact_dict: bool = False):
        if not items:
            return []
        tokens = {t for t in re.findall(r'[a-zA-Z0-9\u0900-\u097F]{3,}', (query or '').lower())
                  if t not in {"what", "when", "where", "which", "that", "this", "with", "from", "have", "about", "please", "adeet", "kaise", "kya"}}
        if not tokens:
            return items[-limit:]
        scored = []
        for idx, it in enumerate(items):
            txt = (it.get("content", "") if (is_fact_dict and isinstance(it, dict)) else str(it))
            sc = self._score_relevance(txt, tokens)
            if sc > 0:
                scored.append((sc, idx, it))
        if not scored:
            # No strong keyword match — avoid dumping unrelated noise, keep at most 1 latest anchor item
            return items[-1:] if len(items) > 0 else []
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [x[2] for x in scored[:limit]]

    def get_memory_summary(self, mode="normal", query=None, cross_chat_snippets=None):
        """Generates a focused, relevance-scored persistent memory block for the system prompt."""
        m = self.memory
        lines = [
            "🧠 [PERSISTENT CONTINUOUS LEARNING MEMORY - EVOLVED UNDERSTANDING]:",
            f"• Creator: {m['profile'].get('name', 'Adeet')} ({m['profile'].get('role', 'Creator & Lead Software Engineer')}). {m['profile'].get('description', '')}",
            ""
        ]

        # 1. Rules & Corrections from Adeet (Filter profanity-forcing rules outside grok_abuse mode)
        rules = m.get("rules_and_corrections", [])
        if rules:
            if mode not in ["grok_abuse", "abuse"]:
                rules = [
                    r for r in rules
                    if not any(bad in r.lower() for bad in [
                        "bhenchod", "madarchod", "chutiya", "bsdk", "gaandu",
                        "heavy indian profanity", "profanity", "abuse", "abusive",
                        "swear", "curse", "vulgar"
                    ])
                ]
            if rules:
                lines.append("• BINDING RULES & DIRECTIVES FROM ADEET:")
                for r in rules[-4:]:
                    lines.append(f"  - {r}")
                lines.append("")

        # 2. Speech Patterns & Slang to Mirror (Strictly isolated by mode)
        speech = m.get("speech_patterns", [])
        if speech:
            if mode in ["grok_abuse", "abuse"]:
                lines.append("• ADEET'S SPEAKING STYLE & SLANG:")
                for s in speech[-4:]:
                    lines.append(f"  - {s}")
                lines.append("")
            else:
                # In clean modes, filter out any vulgarity/profanity entries completely
                clean_speech = [
                    s for s in speech
                    if not any(bad in s.lower() for bad in ["bhenchod", "madarchod", "chutiya", "bsdk", "gaandu", "profan", "abuse", "vulgar", "randi", "chod", "choot", "kutti", "bkl", "gand"])
                ]
                if clean_speech:
                    lines.append("• ADEET'S CASUAL CONVERSATIONAL STYLE:")
                    for s in clean_speech[-3:]:
                        lines.append(f"  - {s}")
                    lines.append("")
                lines.append("• STRICT DIRECTIVE: Under NO circumstances use profanity, curses, or abusive language in this mode.")
                lines.append("")

        # 3. User Preferences (relevance-filtered when query provided)
        prefs = self._select_relevant(m.get("user_preferences", []), query=query or "", limit=3)
        if prefs:
            lines.append("• Adeet's Relevant Preferences:")
            for p in prefs:
                lines.append(f"  - {p}")
            lines.append("")

        # 4. Coding Style
        lines.append("• Coding Standards:")
        for item in self._select_relevant(m.get("coding_style", []), query=query or "", limit=3):
            lines.append(f"  - {item}")

        # 5. Conquered Bugs (only inject if relevant to query)
        rel_bugs = self._select_relevant(m.get("conquered_bugs", []), query=query or "", limit=2)
        if rel_bugs:
            lines.append("\n• Relevant Past Fixes:")
            for bug in rel_bugs:
                lines.append(f"  - {bug}")

        # 6. Projects & Principles
        rel_proj = self._select_relevant(m.get("project_knowledge", []), query=query or "", limit=2)
        if rel_proj:
            lines.append("\n• Relevant Known Projects:")
            for proj in rel_proj:
                lines.append(f"  - {proj}")

        # 7. Dynamic Learned Facts (strictly relevance-filtered to current prompt)
        learned = self._select_relevant(m.get("learned_facts", []), query=query or "", limit=4, is_fact_dict=True)
        if learned:
            lines.append("\n• Relevant Learned Facts:")
            for fact in learned:
                content = fact.get("content", fact) if isinstance(fact, dict) else str(fact)
                lines.append(f"  - {content}")

        # 8. Relevant Cross-Chat Memory Snippets (Windows adeet_memory.db scoped to active user only)
        if cross_chat_snippets:
            lines.append("\n• Relevant Past Windows Conversations (Use only if directly helpful):")
            for sn in cross_chat_snippets[:3]:
                title = sn.get("title") or "Past Chat"
                excerpt = sn.get("excerpt") or ""
                if excerpt:
                    lines.append(f"  - [{title}]: {excerpt}")

        lines.append("[END OF PERSISTENT MEMORY]\n")
        return "\n".join(lines)

    def learn(self, category, content):
        """Stores a new learned insight, bug fix, rule, or style preference with deduplication."""
        if not content or not isinstance(content, str):
            return
        content = content.strip()
        if not content:
            return

        with self.lock:
            # Ensure category exists
            if category not in self.memory:
                self.memory[category] = []

            target_list = self.memory[category]

            if category in ["rules_and_corrections", "speech_patterns", "user_preferences", "coding_style", "conquered_bugs", "project_knowledge", "architectural_principles"]:
                # Check for near-duplicates
                norm_new = re.sub(r'[^a-zA-Z0-9]', '', content.lower())
                exists = any(norm_new == re.sub(r'[^a-zA-Z0-9]', '', str(existing).lower()) for existing in target_list)
                if not exists:
                    target_list.append(content)
                    # Keep lists bounded to prevent token blowup
                    if len(target_list) > 25:
                        target_list.pop(0)
            else:
                entry = {
                    "id": f"mem_{int(datetime.datetime.now().timestamp() * 1000)}",
                    "content": content,
                    "category": category,
                    "learned_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                }
                # Deduplicate learned_facts
                norm_new = re.sub(r'[^a-zA-Z0-9]', '', content.lower())
                exists = False
                for item in self.memory.get("learned_facts", []):
                    c = item.get("content", "") if isinstance(item, dict) else str(item)
                    if norm_new == re.sub(r'[^a-zA-Z0-9]', '', c.lower()):
                        exists = True
                        break
                if not exists:
                    if "learned_facts" not in self.memory:
                        self.memory["learned_facts"] = []
                    self.memory["learned_facts"].append(entry)
                    if len(self.memory["learned_facts"]) > 40:
                        self.memory["learned_facts"].pop(0)

            self._save()
        print(f"[MemoryEngine]: Evolved memory ({category}): {content[:70]}...")

    def auto_extract_and_learn(self, user_msg, ai_reply, api_key=None):
        """
        Asynchronously inspects conversation turns to extract and memorize key learnings.
        Stage 1: High-precision deterministic heuristic patterns (instant).
        Stage 2: Asynchronous LLM cognitive extraction (deep semantic understanding).
        """
        threading.Thread(
            target=self._extract_worker,
            args=(user_msg, ai_reply, api_key),
            daemon=True
        ).start()

    def _extract_worker(self, user_msg, ai_reply, api_key=None):
        if not user_msg:
            return
        u = user_msg.lower().strip()

        # ─── 1. DETERMINISTIC HEURISTIC EXTRACTION ───

        # Pattern: Directives / Rules / Corrections ("only do X in Y", "don't do X", "stop doing X", "never X")
        rule_triggers = [
            "only add that", "don't add that", "dont add that", "remove it if", "only in",
            "never do", "don't ever", "dont ever", "stop doing", "do not do", "instead of",
            "hata de", "mat kar", "ye mat kar", "sirf isme kar", "sirf iss mode", "always do",
            "rules should be", "make sure you"
        ]
        if any(trig in u for trig in rule_triggers):
            # Clean up the directive
            rule_text = user_msg.strip(" ,.-")
            if len(rule_text) > 10:
                self.learn("rules_and_corrections", f"Adeet directive: {rule_text}")

        # Pattern: Speech Pattern & Hinglish Slang Detection
        hinglish_words = ["bhai", "kaisa", "saale", "bhenchod", "chutiya", "madarchod", "gaandu", "scene", "yaar", "arrey", "kya kar raha", "dekh", "sunn"]
        gamer_slang = ["no cap", "fr fr", "cooked", "deadass", "ratio", "skill issue", "sigma", "rizz", "mid", "tweaking", "dog water", "yap"]
        
        found_hinglish = [w for w in hinglish_words if re.search(r'\b' + re.escape(w) + r'\b', u)]
        found_gamer = [w for w in gamer_slang if re.search(r'\b' + re.escape(w) + r'\b', u)]

        if len(found_hinglish) >= 2:
            self.learn("speech_patterns", f"Uses authentic Hinglish terms like {', '.join(repr(w) for w in found_hinglish[:3])}. Mirror his casual Indian-gamer rhythm.")
        elif found_gamer:
            self.learn("speech_patterns", f"Uses Gen-Z gamer slang like {', '.join(repr(w) for w in found_gamer[:2])}. Match this high-energy gaming dialect.")

        # Pattern: Explicit User Memorization Command
        mem_phrases = ["remember that", "remember this", "keep in mind", "always remember", "don't forget that", "learn this", "yaad rakhna", "hamesha yaad rakh"]
        if any(w in u for w in mem_phrases):
            cleaned = user_msg
            for phrase in mem_phrases:
                cleaned = re.sub(re.escape(phrase), "", cleaned, flags=re.IGNORECASE)
            cleaned = cleaned.strip(" :,-.")
            if cleaned:
                self.learn("user_preferences", f"Adeet specified: {cleaned}")

        # Pattern: Bug Conquered
        bug_phrases = ["it worked", "that fixed it", "bug is fixed", "error is gone", "now it works", "perfect it works", "chal gaya"]
        if any(w in u for w in bug_phrases):
            self.learn("conquered_bugs", f"Validated solution for recent query: '{user_msg[:120]}'")

        # Pattern: Personal Tool / Framework Preference
        pref_phrases = ["i prefer", "i always use", "i like using", "my favorite", "i code in", "i love developing"]
        if any(w in u for w in pref_phrases):
            self.learn("user_preferences", f"Adeet preference: {user_msg[:140]}")

        # ─── 2. ASYNCHRONOUS COGNITIVE LLM EXTRACTION ───
        if api_key and len(user_msg.split()) >= 3:
            self._cognitive_llm_extract(user_msg, ai_reply, api_key)

    def _cognitive_llm_extract(self, user_msg, ai_reply, api_key):
        """Asynchronously calls Gemini to perform deep semantic extraction of nuances and preferences."""
        import time
        time.sleep(2.5)  # Stagger background call to avoid concurrent RPM rate limit collisions with user chat
        prompt = f"""You are the cognitive self-learning extraction engine of Adeet AI.
Adeet (creator of Adeet AI) just had this conversation turn:
User (Adeet): "{user_msg}"
AI: "{ai_reply[:300]}"

Extract any of the following NEW insights from what Adeet said (leave empty array if not present):
1. speech_patterns: Notable slang, Hinglish/English dialect markers, catchphrases, or speaking habits Adeet used.
2. rules_and_corrections: Any instruction, directive, constraint, or correction on how Adeet wants the AI to behave, what to do, or what NOT to do.
3. preferences: Tools, programming libraries, game genres, or workflows Adeet likes or dislikes.
4. facts: Concrete facts about Adeet's projects, setup, or activities.

Output STRICT JSON ONLY without markdown fences:
{{
  "speech_patterns": [],
  "rules_and_corrections": [],
  "preferences": [],
  "facts": []
}}"""
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 500}
            }
            resp = requests.post(url, json=payload, timeout=6)
            if resp.status_code == 200:
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                # Clean any markdown fences
                text = re.sub(r'^```json\s*', '', text)
                text = re.sub(r'^```\s*', '', text)
                text = re.sub(r'\s*```$', '', text)
                parsed = json.loads(text)

                for sp in parsed.get("speech_patterns", []):
                    if sp and isinstance(sp, str):
                        self.learn("speech_patterns", sp)

                for rc in parsed.get("rules_and_corrections", []):
                    if rc and isinstance(rc, str):
                        self.learn("rules_and_corrections", rc)

                for pr in parsed.get("preferences", []):
                    if pr and isinstance(pr, str):
                        self.learn("user_preferences", pr)

                for f in parsed.get("facts", []):
                    if f and isinstance(f, str):
                        self.learn("learned_facts", f)

        except Exception as e:
            # Non-blocking background worker error — silent failover
            pass

    def get_all(self):
        with self.lock:
            return self.memory

    def edit_item(self, category, index, new_content):
        clean = (new_content or "").strip()
        if not clean:
            return False
        with self.lock:
            if category in self.memory and isinstance(self.memory[category], list):
                if 0 <= index < len(self.memory[category]):
                    existing = self.memory[category][index]
                    if isinstance(existing, dict):
                        updated = dict(existing)
                        updated["content"] = clean
                        updated["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                        self.memory[category][index] = updated
                    else:
                        self.memory[category][index] = clean
                    self._save()
                    return True
        return False

    def remove_item(self, category, index):
        with self.lock:
            if category in self.memory and isinstance(self.memory[category], list):
                if 0 <= index < len(self.memory[category]):
                    self.memory[category].pop(index)
                    self._save()
                    return True
        return False

    def search_memory(self, query: str) -> list:
        q = (query or "").strip().lower()
        results = []
        with self.lock:
            for cat, val in self.memory.items():
                if not isinstance(val, list):
                    continue
                for idx, item in enumerate(val):
                    txt = item.get("content", "") if isinstance(item, dict) else str(item)
                    if not q or q in txt.lower() or q in cat.lower():
                        results.append({
                            "category": cat,
                            "index": idx,
                            "content": txt,
                            "learned_at": item.get("learned_at", "") if isinstance(item, dict) else "",
                        })
        return results

    def export_memory(self) -> dict:
        with self.lock:
            return {
                "exported_at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                "memory": json.loads(json.dumps(self.memory)),
            }
