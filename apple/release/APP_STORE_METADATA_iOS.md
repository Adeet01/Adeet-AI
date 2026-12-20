# App Store Draft Metadata — Adeet AI for iPhone (`com.adeet.ai.ios`)

> **Status**: Draft only. Not submitted or published.

- **App Name**: Adeet AI
- **Subtitle (29 chars)**: Standalone Keychain Assistant
- **Bundle Identifier**: `com.adeet.ai.ios`
- **Primary Category**: Productivity
- **Secondary Category**: Utilities
- **Minimum OS**: iOS 17.0 (`TARGETED_DEVICE_FAMILY=1`, iPhone)
- **Keywords (94 chars)**: `ai assistant,iphone ai,keychain,gemini,groq,openai,voice chat,offline clock,study,dots`
- **Support URL**: `https://adeet-ai-official.netlify.app/contact`
- **Privacy Policy URL**: `https://adeet-ai-official.netlify.app/privacy`
- **Marketing URL**: `https://adeet-ai-official.netlify.app/`

## Promotional Text
A standalone SwiftUI AI assistant for iPhone. Store your own Gemini, Groq, and OpenAI keys in iOS Keychain, switch 7 personality modes and Adeet Dots, and keep your chat memory private on your device.

## Description
Adeet AI for iPhone brings standalone, user-controlled AI directly to iOS 17+—requiring no desktop PC, Mac host, or central Adeet server.

**Key Capabilities:**
- **Truly Standalone Mobile App:** Runs directly from your iPhone using your own API keys stored inside the iOS Keychain (`com.adeet.ai.ios.apikeys`).
- **Automatic Sequential Provider Fallback:** Supports Google Gemini (Primary), Groq (Fallback 1), and OpenAI (Fallback 2) with streaming responses and continuous conversation context.
- **Per-Account Local Storage:** Switch local accounts cleanly in Settings; chats, preferences, and API keys remain strictly isolated per user on-device.
- **Modes, Dots & Voice Playback:** Switch across 7 personality modes and specialized Adeet Dots (`Study Assistant`, `Coding Assistant`, `Research Assistant`), check microphone/speech permissions cleanly, and use `AVSpeechSynthesizer` voice output or offline local device clock answers.

## App Privacy Nutrition Label Checklist
- **Data Linked to User**: None collected by Adeet developer servers.
- **Data Used to Track You**: None.
- **On-Device & Third-Party Processing Disclosure**: Conversations, preferences, and semantic memory notes stay locally inside the iOS app sandbox (`AdeetAI-iOS`), while API keys are stored inside the iOS Keychain. Prompts are sent directly from the iPhone to the user's configured AI provider endpoint (Google Gemini, Groq, or OpenAI).

## Screenshot Requirements & Capture Plan
- **iPhone App Store Connect Required Sizes**: `6.9"` Display (`1320×2868` or `1290×2796`) and `6.5"` Display (`1284×2778` or `1242×2688`).
- **Capture Plan (Simulator + Real iPhone TestFlight Verification)**:
  1. Chat tab showing clean conversation + streaming reply attribution (`Served by Google Gemini`).
  2. Dots & Modes tab showing all 7 Personality Modes and Adeet Dots.
  3. Settings tab showing Provider Priority (`Auto: Gemini → Groq → OpenAI`) and masked Keychain key status.
  4. Offline local clock & explicit setup error card (no fabricated responses).
