# App Store Draft Metadata — Adeet AI for macOS (`com.adeet.ai.macos`)

> **Status**: Draft only. Not submitted or published.

- **App Name**: Adeet AI
- **Subtitle (28 chars)**: Private Local-First AI Copilot
- **Bundle Identifier**: `com.adeet.ai.macos`
- **Primary Category**: Productivity
- **Secondary Category**: Utilities
- **Minimum OS**: macOS 15.0 (Sequoia)
- **Keywords (93 chars)**: `ai assistant,local memory,keychain,gemini,groq,openai,voice,menubar,productivity,swiftui`
- **Support URL**: `https://adeet-ai-official.netlify.app/contact`
- **Privacy Policy URL**: `https://adeet-ai-official.netlify.app/privacy`
- **Marketing URL**: `https://adeet-ai-official.netlify.app/`

## Promotional Text
Run your own AI providers natively on macOS with Keychain key isolation, menu-bar Quick Bar access, 7 personality modes, Adeet Dots, and on-device memory—without relying on a central Adeet server.

## Description
Adeet AI for macOS is a standalone native SwiftUI desktop assistant built directly for macOS 15+.

**Key Capabilities:**
- **Independent On-Device Runtime:** Operates directly on your Mac with zero dependency on any external Adeet cloud server or another computer.
- **Sequential Multi-Provider Failover:** Configure your own Google Gemini, Groq, and OpenAI API keys with automatic sequential fallback (`Gemini → Groq → OpenAI`) and full conversation history continuity.
- **Apple Keychain Key Isolation:** API keys are stored strictly per local account in your macOS Keychain (`com.adeet.ai.macos.apikeys`) and masked in the interface.
- **Menu Bar Quick Bar & Multi-Mode Workspace:** Open Adeet Quick Bar directly from the menu bar, switch across 7 personality modes or built-in Adeet Dots (`Study Assistant`, `Coding Assistant`, `Research Assistant`), and persist per-user local memory on disk.
- **Voice Output & Opt-In Desktop Control:** Supports macOS `AVSpeechSynthesizer` speech output, system microphone/speech permission gating, and explicit user opt-in before Desktop Control actions.

## App Privacy Nutrition Label Checklist
- **Data Linked to User**: None collected by Adeet developer servers (no Adeet central telemetry server).
- **Data Used to Track You**: None.
- **On-Device & Third-Party Processing Disclosure**: User prompts and conversation turns are stored locally under Application Support (`AdeetAI-macOS`) and transmitted directly from the user's Mac to the AI provider(s) configured by the user (Google Gemini, Groq, or OpenAI) using the user's own Keychain API key.

## Screenshot Requirements & Capture Plan
- **Mac App Store Required Sizes**: `1280×800`, `1440×900`, `2560×1600`, or `2880×1800` (16:10 Retina, PNG/JPEG, RGB, up to 10 screenshots).
- **Capture Plan (Real Mac Required)**:
  1. Main `NavigationSplitView` chat workspace (`2880×1800`) showing Personality Modes, Adeet Dots, and streaming response.
  2. `MenuBarExtra` Quick Bar floating over macOS desktop.
  3. Settings window (`Cmd+,`) displaying standalone `Gemini → Groq → OpenAI` order and masked Keychain API key status.
  4. Account switching & local memory isolation showcase.
