# Adeet AI — Native Apple Ecosystem Architecture Specification

## Non-Negotiable Platform Independence
1. **Standalone Runtimes**: macOS (`com.adeet.ai.macos`) and iPhone/iOS (`com.adeet.ai.ios`) run natively via Swift 6 + SwiftUI with zero dependency on a Windows PC, Mac host, or mandatory shared Adeet cloud server.
2. **AI Provider Priority**: Every platform executes sequential provider fallback in strict order:
   `Google Gemini (Primary) -> Groq (Fallback 1) -> OpenAI (Fallback 2)`.
   User-selected explicit provider overrides (`gemini`, `groq`, `openai`) try that provider first while retaining deterministic fallback across the remaining configured user keys.
3. **Strict Per-User Key Isolation**:
   - Credentials are stored in Apple Keychain Services (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`) scoped by authenticated `userId` and `AIProviderKind`.
   - Owner/developer keys are never bundled or used as silent fallbacks.
   - Missing keys yield explicit `AdeetProviderError.userAPIKeyRequired` setup guidance—never mock or fabricated AI output.
4. **Universal Local Memory**:
   - `LocalMemoryStore` persists conversations and semantic notes on-device under each user's isolated Application Support directory.
   - Switching between Gemini, Groq, and OpenAI preserves full message history and memory context.
5. **Platform-Boundary Capabilities**:
   - **macOS**: Supports menu-bar + Floating Command Bar (`AdeetMacBar`), `AVSpeechSynthesizer` + Apple Speech recognition, and approval-gated `AXUIElement` / `NSWorkspace` desktop control.
   - **iPhone (iOS)**: Supports mobile SwiftUI workspace, Siri/App Intents shortcuts, push-to-talk / hands-free `AVAudioSession` voice flow, camera/photo picker, and local offline storage within iOS sandbox rules.
