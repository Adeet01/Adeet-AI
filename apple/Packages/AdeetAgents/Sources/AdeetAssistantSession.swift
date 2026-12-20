import Foundation
import Combine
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
        voice: VoiceController? = nil
    ) {
        self.vault = vault
        self.orchestrator = orchestrator ?? ProviderOrchestrator(vault: vault)
        self.memoryStore = memoryStore
        self.voice = voice ?? VoiceController()
    }

    public func refreshKeySummary() async {
        do {
            keySummary = try await vault.safeSummary(userId: userId)
        } catch {
            lastError = error.localizedDescription
        }
    }

    public func loadPersistedSession() async {
        do {
            let saved = try await memoryStore.loadConversations(userId: userId)
            guard let active = saved.first(where: { $0.id == "active-\(userId)" }) ?? saved.first else {
                return
            }
            messages = active.messages.map { item in
                ChatMessage(
                    id: item.id,
                    role: ChatRole(rawValue: item.role) ?? .assistant,
                    content: item.content,
                    timestamp: item.timestamp,
                    providerUsed: item.provider.flatMap(AIProviderKind.init(rawValue:))
                )
            }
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

    public func sendMessage(_ text: String, streaming: Bool = true) async {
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
            await persistConversation()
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

            let finalText: String
            if streaming {
                var assembled = ""
                var usedProvider: AIProviderKind?
                var usedModel: String?
                let placeholderId = UUID()
                var placeholderAdded = false

                for try await chunk in orchestrator.streamComplete(request) {
                    usedProvider = chunk.provider
                    usedModel = chunk.model
                    if !chunk.delta.isEmpty {
                        assembled += chunk.delta
                        let liveMsg = ChatMessage(
                            id: placeholderId,
                            role: .assistant,
                            content: assembled,
                            providerUsed: usedProvider,
                            modelUsed: usedModel
                        )
                        if placeholderAdded, let idx = messages.firstIndex(where: { $0.id == placeholderId }) {
                            messages[idx] = liveMsg
                        } else {
                            messages.append(liveMsg)
                            placeholderAdded = true
                        }
                    }
                }
                finalText = assembled
                if let p = usedProvider {
                    lastProviderStatus = "Served by \(p.displayName) (\(usedModel ?? ""))"
                }
            } else {
                let response = try await orchestrator.complete(request)
                finalText = response.text
                let assistantMsg = ChatMessage(
                    role: .assistant,
                    content: response.text,
                    providerUsed: response.provider,
                    modelUsed: response.model
                )
                messages.append(assistantMsg)
                lastProviderStatus = "Served by \(response.provider.displayName) (\(response.model))"
            }

            await persistConversation()

            if voiceOutputEnabled, !finalText.isEmpty {
                voice.speak(finalText)
            }
        } catch {
            lastError = error.localizedDescription
            lastProviderStatus = "Provider setup or request issue"
            await persistConversation()
        }
    }

    private func persistConversation() async {
        let conv = StoredConversation(
            id: "active-\(userId)",
            userId: userId,
            title: messages.first(where: { $0.role == .user })?.content ?? "Conversation",
            messages: messages.map {
                StoredMessage(id: $0.id, role: $0.role.rawValue, content: $0.content, provider: $0.providerUsed?.rawValue, timestamp: $0.timestamp)
            }
        )
        try? await memoryStore.saveConversation(conv)
    }

    public func stopSpeaking() {
        voice.stopSpeaking()
    }
}
