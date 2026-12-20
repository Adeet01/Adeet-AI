import Foundation
import AdeetFoundation
import AdeetAIProviders
import AdeetMemory

@MainActor
public final class AdeetAssistantSession: ObservableObject {
    @Published public var userId: String = "local-owner"
    @Published public var messages: [ChatMessage] = []
    @Published public var selectedMode: PersonalityMode = .adeet
    @Published public var selectedDot: AdeetDot?
    @Published public var providerConfig: ProviderRuntimeConfig = ProviderRuntimeConfig()
    @Published public var keySummary: UserKeySummary?
    @Published public var isGenerating: Bool = false
    @Published public var lastError: String?
    @Published public var lastProviderStatus: String = "Ready (Gemini → Groq → OpenAI)"
    @Published public var voiceOutputEnabled: Bool = false

    private let vault: KeyVaultStore
    private let orchestrator: ProviderOrchestrator
    private let memoryStore: LocalMemoryStore
    private let voice: VoiceController

    public init(
        vault: KeyVaultStore = AppleKeychainVault(),
        orchestrator: ProviderOrchestrator? = nil,
        memoryStore: LocalMemoryStore = LocalMemoryStore(),
        voice: VoiceController = VoiceController()
    ) {
        self.vault = vault
        self.orchestrator = orchestrator ?? ProviderOrchestrator(vault: vault)
        self.memoryStore = memoryStore
        self.voice = voice
    }

    public func refreshKeySummary() async {
        do {
            keySummary = try await vault.safeSummary(userId: userId)
        } catch {
            lastError = error.localizedDescription
        }
    }

    public func saveAPIKey(_ rawKey: String, for provider: AIProviderKind) async -> Bool {
        lastError = nil
        do {
            try await vault.setKey(rawKey, for: provider, userId: userId)
            keySummary = try await vault.safeSummary(userId: userId)
            return true
        } catch {
            lastError = error.localizedDescription
            return false
        }
    }

    public func removeAPIKey(for provider: AIProviderKind) async {
        lastError = nil
        do {
            _ = try await vault.deleteKey(for: provider, userId: userId)
            keySummary = try await vault.safeSummary(userId: userId)
        } catch {
            lastError = error.localizedDescription
        }
    }

    public func sendMessage(_ text: String) async {
        let prompt = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty, !isGenerating else { return }

        lastError = nil
        messages.append(ChatMessage(role: .user, content: prompt))
        isGenerating = true
        defer { isGenerating = false }

        if let localTime = LocalClockHelper.currentClockAnswer(for: prompt) {
            let reply = ChatMessage(role: .assistant, content: localTime)
            messages.append(reply)
            lastProviderStatus = "Answered locally (device clock)"
            return
        }

        do {
            let relevantMemories = try await memoryStore.relevantContext(for: prompt, userId: userId, limit: 5)
            let memoryBlock = relevantMemories.isEmpty
                ? ""
                : "\n\n[Local Device Memory]:\n" + relevantMemories.map { "- \($0.content)" }.joined(separator: "\n")

            let sys = (selectedDot?.systemInstruction ?? selectedMode.systemPrompt) + memoryBlock
            let request = AICompletionRequest(
                userId: userId,
                prompt: prompt,
                systemInstruction: sys,
                history: Array(messages.dropLast()),
                config: providerConfig
            )
            let response = try await orchestrator.complete(request)
            let assistantMsg = ChatMessage(
                role: .assistant,
                content: response.text,
                providerUsed: response.provider,
                modelUsed: response.model
            )
            messages.append(assistantMsg)
            lastProviderStatus = "Served by \(response.provider.displayName) (\(response.model))"

            let conv = StoredConversation(
                id: "active-\(userId)",
                userId: userId,
                title: messages.first(where: { $0.role == .user })?.content ?? "Conversation",
                messages: messages.map {
                    StoredMessage(role: $0.role.rawValue, content: $0.content, provider: $0.providerUsed?.rawValue)
                }
            )
            try await memoryStore.saveConversation(conv)

            if voiceOutputEnabled {
                voice.speak(response.text)
            }
        } catch {
            lastError = error.localizedDescription
            lastProviderStatus = "Provider setup or request issue"
        }
    }

    public func stopSpeaking() {
        voice.stopSpeaking()
    }
}
