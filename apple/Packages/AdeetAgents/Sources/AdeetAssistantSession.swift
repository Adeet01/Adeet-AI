import Foundation
import Combine
import AdeetFoundation
import AdeetAIProviders
import AdeetMemory

public struct UserDataDeletionReport: Sendable, Equatable {
    public let userId: String
    public let deletedMemoryData: Bool
    public let deletedKeychainKeys: Bool
    public let errors: [String]

    public var fullyDeleted: Bool {
        errors.isEmpty
    }

    public init(userId: String, deletedMemoryData: Bool, deletedKeychainKeys: Bool, errors: [String]) {
        self.userId = userId
        self.deletedMemoryData = deletedMemoryData
        self.deletedKeychainKeys = deletedKeychainKeys
        self.errors = errors
    }
}

@MainActor
public final class AdeetAssistantSession: ObservableObject {
    @Published public private(set) var account: AuthenticatedAccount = .defaultLocal
    @Published public var userId: String = AuthenticatedAccount.defaultLocal.userId
    @Published public var messages: [ChatMessage] = []
    @Published public var selectedMode: PersonalityMode = .adeet
    @Published public var selectedDot: AdeetDot?
    @Published public var providerConfig: ProviderRuntimeConfig = ProviderRuntimeConfig()
    @Published public var keySummary: UserKeySummary?
    @Published public var isGenerating: Bool = false
    @Published public var lastError: String?
    @Published public var lastProviderStatus: String = "Ready (Gemini → Groq → OpenAI)"
    @Published public var voiceOutputEnabled: Bool = false
    @Published public var desktopControlEnabled: Bool = false
    @Published public private(set) var isSpeaking: Bool = false
    @Published public private(set) var isListening: Bool = false
    @Published public private(set) var liveTranscript: String = ""
    @Published public private(set) var voicePermissions: VoicePermissionsSnapshot
    @Published public private(set) var providerTestResults: [AIProviderKind: ProviderConnectionTestResult] = [:]
    @Published public private(set) var testingProviders: Set<AIProviderKind> = []
    @Published public private(set) var desktopCapabilities: MacDesktopControlCapabilities = MacDesktopControlCapabilities.current()

    private let vault: KeyVaultStore
    private let orchestrator: ProviderOrchestrator
    private let memoryStore: LocalMemoryStore
    private let voice: VoiceController
    private var cancellables: Set<AnyCancellable> = []

    public init(
        vault: KeyVaultStore = AppleKeychainVault(),
        orchestrator: ProviderOrchestrator? = nil,
        memoryStore: LocalMemoryStore = LocalMemoryStore(),
        voice: VoiceController? = nil
    ) {
        let resolvedVoice = voice ?? VoiceController()
        self.vault = vault
        self.orchestrator = orchestrator ?? ProviderOrchestrator(vault: vault)
        self.memoryStore = memoryStore
        self.voice = resolvedVoice
        self.voicePermissions = resolvedVoice.permissions

        resolvedVoice.$isSpeaking
            .receive(on: RunLoop.main)
            .sink { [weak self] val in self?.isSpeaking = val }
            .store(in: &cancellables)

        resolvedVoice.$isListening
            .receive(on: RunLoop.main)
            .sink { [weak self] val in self?.isListening = val }
            .store(in: &cancellables)

        resolvedVoice.$recognizedTranscript
            .receive(on: RunLoop.main)
            .sink { [weak self] txt in self?.liveTranscript = txt }
            .store(in: &cancellables)

        resolvedVoice.$lastVoiceError
            .receive(on: RunLoop.main)
            .sink { [weak self] err in
                if let err, !err.isEmpty {
                    self?.lastError = err
                }
            }
            .store(in: &cancellables)

        resolvedVoice.$permissions
            .receive(on: RunLoop.main)
            .sink { [weak self] snap in self?.voicePermissions = snap }
            .store(in: &cancellables)
    }

    public func signIn(userId newUserId: String, displayName: String) async {
        let cleanUid = newUserId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanUid.isEmpty else {
            lastError = AdeetProviderError.unauthorizedUserScope.localizedDescription
            return
        }
        let cleanName = displayName.trimmingCharacters(in: .whitespacesAndNewlines)
        account = AuthenticatedAccount(userId: cleanUid, displayName: cleanName.isEmpty ? cleanUid : cleanName, isSignedIn: true)
        userId = cleanUid
        messages = []
        lastError = nil
        await refreshKeySummary()
        await loadPersistedSession()
    }

    public func signOut() {
        stopSpeaking()
        voice.stopListening()
        messages = []
        keySummary = nil
        lastError = nil
        account = AuthenticatedAccount(userId: "", displayName: "Signed Out", isSignedIn: false)
        userId = ""
        lastProviderStatus = "Signed out — select or sign in to an account"
    }

    public func clearError() {
        lastError = nil
    }

    public func refreshKeySummary() async {
        guard !userId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            keySummary = nil
            return
        }
        do {
            keySummary = try await vault.safeSummary(userId: userId)
        } catch {
            lastError = error.localizedDescription
        }
    }

    public func saveUserMemory(_ content: String, category: String = "fact") async {
        guard account.isSignedIn, !userId.isEmpty else {
            lastError = AdeetProviderError.unauthorizedUserScope.localizedDescription
            return
        }
        let clean = content.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty else { return }
        do {
            try await memoryStore.saveMemory(
                MemoryItem(
                    userId: userId,
                    category: category,
                    content: clean,
                    sourceMode: selectedDot?.name ?? selectedMode.rawValue
                )
            )
        } catch {
            lastError = error.localizedDescription
        }
    }

    public func savePreferences() async {
        guard account.isSignedIn, !userId.isEmpty else { return }
        let prefs = UserRuntimePreferences(
            selectedModeRaw: selectedMode.rawValue,
            providerPreference: providerConfig.preference,
            voiceOutputEnabled: voiceOutputEnabled,
            desktopControlEnabled: AdeetPlatformIdentity.supportsDesktopControl ? desktopControlEnabled : false
        )
        try? await memoryStore.savePreferences(prefs, userId: userId)
    }

    public func loadPersistedSession() async {
        guard account.isSignedIn, !userId.isEmpty else { return }
        do {
            let prefs = try await memoryStore.loadPreferences(userId: userId)
            if let restoredMode = PersonalityMode(rawValue: prefs.selectedModeRaw) {
                selectedMode = restoredMode
            }
            providerConfig.preference = prefs.providerPreference
            voiceOutputEnabled = prefs.voiceOutputEnabled
            desktopControlEnabled = AdeetPlatformIdentity.supportsDesktopControl ? prefs.desktopControlEnabled : false

            let saved = try await memoryStore.loadConversations(userId: userId)
            guard let active = saved.first(where: { $0.id == "active-\(userId)" }) ?? saved.first else {
                messages = []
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

    public func requestVoiceAccess() async -> Bool {
        let granted = await voice.requestMicrophoneAndSpeechAccess()
        voicePermissions = voice.permissions
        if !granted, let vErr = voice.lastVoiceError {
            lastError = vErr
        }
        return granted
    }

    public func sendMessage(_ text: String, streaming: Bool = true) async {
        let prompt = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty, !isGenerating else { return }
        guard account.isSignedIn, !userId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            lastError = AdeetProviderError.unauthorizedUserScope.localizedDescription
            return
        }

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
        guard account.isSignedIn, !userId.isEmpty else { return }
        let conv = StoredConversation(
            id: "active-\(userId)",
            userId: userId,
            title: messages.first(where: { $0.role == .user })?.content ?? "Conversation",
            messages: messages.map {
                StoredMessage(id: $0.id, role: $0.role.rawValue, content: $0.content, provider: $0.providerUsed?.rawValue, timestamp: $0.timestamp)
            }
        )
        try? await memoryStore.saveConversation(conv)
        await savePreferences()
    }

    public func pauseSpeaking() {
        voice.pauseSpeaking()
    }

    public func resumeSpeaking() {
        voice.resumeSpeaking()
    }

    public func stopSpeaking() {
        voice.stopSpeaking()
    }

    public func toggleVoiceListening() async {
        if voice.isListening {
            let captured = voice.recognizedTranscript.trimmingCharacters(in: .whitespacesAndNewlines)
            voice.stopListening()
            if !captured.isEmpty {
                await sendMessage(captured)
            }
            return
        }
        _ = await voice.startListening { [weak self] transcript in
            guard let self else { return }
            Task { @MainActor in
                await self.sendMessage(transcript)
            }
        }
    }

    public func stopVoiceListening() {
        voice.stopListening()
    }

    public func testProviderConnection(_ provider: AIProviderKind) async -> ProviderConnectionTestResult {
        guard account.isSignedIn, !userId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            let errRes = ProviderConnectionTestResult(
                provider: provider,
                ok: false,
                model: providerConfig.model(for: provider),
                statusMessage: AdeetProviderError.unauthorizedUserScope.localizedDescription
            )
            providerTestResults[provider] = errRes
            return errRes
        }
        testingProviders.insert(provider)
        defer { testingProviders.remove(provider) }

        let result = await orchestrator.testConnection(for: provider, userId: userId, config: providerConfig)
        providerTestResults[provider] = result
        return result
    }

    public func deleteAccountData(confirmed: Bool) async -> UserDataDeletionReport {
        guard confirmed else {
            return UserDataDeletionReport(
                userId: userId,
                deletedMemoryData: false,
                deletedKeychainKeys: false,
                errors: ["Explicit confirmation is required before permanent local data deletion."]
            )
        }
        let targetUserId = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard account.isSignedIn, !targetUserId.isEmpty else {
            return UserDataDeletionReport(
                userId: targetUserId,
                deletedMemoryData: false,
                deletedKeychainKeys: false,
                errors: [AdeetProviderError.unauthorizedUserScope.localizedDescription]
            )
        }

        stopSpeaking()
        voice.stopListening()

        var errors: [String] = []
        var memoryDeleted = false
        var keysDeleted = false

        do {
            let memReport = try await memoryStore.deleteAllUserData(userId: targetUserId)
            memoryDeleted = memReport.succeeded
            errors.append(contentsOf: memReport.errors)
        } catch {
            errors.append("Local storage cleanup failed: \(error.localizedDescription)")
        }

        do {
            try await vault.deleteAllKeys(userId: targetUserId)
            keysDeleted = true
        } catch {
            errors.append("Keychain cleanup failed: \(error.localizedDescription)")
        }

        if memoryDeleted {
            messages = []
        }
        if keysDeleted {
            providerTestResults = [:]
            await refreshKeySummary()
        }

        if !errors.isEmpty {
            lastError = errors.joined(separator: " ")
        } else {
            lastError = nil
            lastProviderStatus = "All local data & Keychain keys deleted for \(account.displayName)"
        }

        return UserDataDeletionReport(
            userId: targetUserId,
            deletedMemoryData: memoryDeleted,
            deletedKeychainKeys: keysDeleted,
            errors: errors
        )
    }
}
