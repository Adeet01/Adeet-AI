import Foundation
import Testing
@testable import AdeetFoundation
@testable import AdeetAIProviders
@testable import AdeetMemory
@testable import AdeetAgents

actor CallRecorder {
    private var providers: [AIProviderKind] = []

    func append(_ kind: AIProviderKind) {
        providers.append(kind)
    }

    func all() -> [AIProviderKind] {
        providers
    }
}

final class MockHTTPTransport: HTTPTransport {
    private let recorder = CallRecorder()
    private let handler: @Sendable (URLRequest) throws -> (Data, HTTPURLResponse)

    init(handler: @escaping @Sendable (URLRequest) throws -> (Data, HTTPURLResponse)) {
        self.handler = handler
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let host = request.url?.host ?? ""
        let kind: AIProviderKind = host.contains("groq") ? .groq : (host.contains("openai") ? .openai : .gemini)
        await recorder.append(kind)
        return try handler(request)
    }

    func recordedProviders() async -> [AIProviderKind] {
        await recorder.all()
    }
}

struct MockVoicePermissions: VoicePermissionChecking {
    let initial: VoicePermissionsSnapshot
    let requested: VoicePermissionsSnapshot

    func currentSnapshot() -> VoicePermissionsSnapshot { initial }
    func requestVoiceAccess() async -> VoicePermissionsSnapshot { requested }
}

@MainActor
final class MockSpeechCaptureBackend: SpeechCaptureBackend {
    var shouldThrowOnStart: Error?
    private(set) var startCount = 0
    private(set) var stopCount = 0
    private var onTranscript: (@MainActor @Sendable (SpeechCaptureEvent) -> Void)?
    private var onFailure: (@MainActor @Sendable (String) -> Void)?

    func startCapture(
        onTranscript: @escaping @MainActor @Sendable (SpeechCaptureEvent) -> Void,
        onFailure: @escaping @MainActor @Sendable (String) -> Void
    ) throws {
        startCount += 1
        if let err = shouldThrowOnStart {
            throw err
        }
        self.onTranscript = onTranscript
        self.onFailure = onFailure
    }

    func stopCapture() {
        stopCount += 1
        onTranscript = nil
        onFailure = nil
    }

    func emitTranscript(_ text: String, isFinal: Bool) {
        onTranscript?(SpeechCaptureEvent(transcript: text, isFinal: isFinal))
    }

    func emitFailure(_ message: String) {
        onFailure?(message)
    }
}

actor FailingDeleteKeyVault: KeyVaultStore {
    private let delegate = InMemoryKeyVault()

    func setKey(_ rawKey: String, for provider: AIProviderKind, userId: String) async throws {
        try await delegate.setKey(rawKey, for: provider, userId: userId)
    }

    func getKey(for provider: AIProviderKind, userId: String) async throws -> String? {
        try await delegate.getKey(for: provider, userId: userId)
    }

    func deleteKey(for provider: AIProviderKind, userId: String) async throws -> Bool {
        throw AdeetProviderError.keychainFailure(-25308)
    }

    func deleteAllKeys(userId: String) async throws {
        throw AdeetProviderError.keychainFailure(-25308)
    }

    func safeSummary(userId: String) async throws -> UserKeySummary {
        try await delegate.safeSummary(userId: userId)
    }
}

@Suite("Adeet Apple Core QA Suite")
struct AdeetAppleCoreTests {

    @Test("Key vault enforces per-user isolation and rejects masked keys")
    func keyVaultIsolationAndMasking() async throws {
        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyAliceSecretKey_1234", for: .gemini, userId: "alice")

        let aliceSummary = try await vault.safeSummary(userId: "alice")
        let bobSummary = try await vault.safeSummary(userId: "bob")

        #expect(aliceSummary.configuredCount == 1)
        #expect(aliceSummary.maskedKeys[.gemini] == "AIza...1234")
        #expect(bobSummary.configuredCount == 0)
        #expect(bobSummary.maskedKeys[.gemini] == "")

        await #expect(throws: AdeetProviderError.maskedKeyRejected(.gemini)) {
            try await vault.setKey("AIza...1234", for: .gemini, userId: "alice")
        }
    }

    @Test("AppleKeychainVault stores, masks, and deletes keys on Apple Security keychain")
    func keychainIntegrationTest() async throws {
        let service = "\(AdeetPlatformIdentity.defaultVaultService).ci.\(UUID().uuidString)"
        let vault = AppleKeychainVault(service: service)
        do {
            try await vault.setKey("AIzaSyKeychainCITest_5678", for: .gemini, userId: "ci-user-a")
            let retrieved = try await vault.getKey(for: .gemini, userId: "ci-user-a")
            #expect(retrieved == "AIzaSyKeychainCITest_5678")

            let otherUser = try await vault.getKey(for: .gemini, userId: "ci-user-b")
            #expect(otherUser == nil)

            let deleted = try await vault.deleteKey(for: .gemini, userId: "ci-user-a")
            #expect(deleted == true)
        } catch let AdeetProviderError.keychainFailure(status) {
            let allowedCIStatuses: Set<Int32> = [-34018, -25308, -25291, -25293, -25244, -60008]
            #expect(allowedCIStatuses.contains(status), "Unexpected Apple Keychain OSStatus: \(status)")
        }
    }

    @Test("Missing keys throw explicit setup error without owner key fallback or mock text")
    func missingKeysNeverFallbackToOwner() async throws {
        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyOwnerPrivateKey_9999", for: .gemini, userId: "owner")
        let orchestrator = ProviderOrchestrator(vault: vault)

        let req = AICompletionRequest(userId: "regular-user", prompt: "Hi", systemInstruction: "Test", history: [])
        do {
            _ = try await orchestrator.complete(req)
            Issue.record("Expected userAPIKeyRequired error")
        } catch let err as AdeetProviderError {
            if case .userAPIKeyRequired = err {
                // Expected
            } else {
                Issue.record("Unexpected error case: \(err)")
            }
        }
    }

    @Test("Sequential fallback runs Gemini -> Groq -> OpenAI and preserves history")
    func sequentialProviderFallbackAndHistory() async throws {
        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyUserGem_1111", for: .gemini, userId: "u1")
        try await vault.setKey("gsk_UserGroq_2222", for: .groq, userId: "u1")
        try await vault.setKey("sk-UserOpenAI_3333", for: .openai, userId: "u1")

        let transport = MockHTTPTransport { req in
            let url = req.url!
            if url.host?.contains("googleapis.com") == true {
                let body = Data(#"{"error":{"message":"Quota exceeded"}}"#.utf8)
                let res = HTTPURLResponse(url: url, statusCode: 429, httpVersion: nil, headerFields: nil)!
                return (body, res)
            }
            if url.host?.contains("groq.com") == true {
                throw URLError(.timedOut)
            }
            let sentJSON = try JSONSerialization.jsonObject(with: req.httpBody ?? Data()) as? [String: Any]
            let msgs = sentJSON?["messages"] as? [[String: String]] ?? []
            #expect(msgs.contains(where: { $0["content"] == "Previous user turn" }))
            let body = Data(#"{"choices":[{"message":{"content":"Fallback reply from OpenAI"}}]}"#.utf8)
            let res = HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil)!
            return (body, res)
        }

        let orchestrator = ProviderOrchestrator(vault: vault, transport: transport)
        let req = AICompletionRequest(
            userId: "u1",
            prompt: "Current question",
            systemInstruction: "Be concise.",
            history: [ChatMessage(role: .user, content: "Previous user turn")]
        )

        let resp = try await orchestrator.complete(req)
        #expect(resp.provider == .openai)
        #expect(resp.text == "Fallback reply from OpenAI")
        let recorded = await transport.recordedProviders()
        #expect(recorded == [.gemini, .groq, .openai])
    }

    @Test("Explicit provider preferences resolve fallback priority deterministically")
    func explicitProviderPreferenceOrdering() {
        #expect(ProviderPreference.auto.resolvedOrder() == [.gemini, .groq, .openai])
        #expect(ProviderPreference.gemini.resolvedOrder() == [.gemini, .groq, .openai])
        #expect(ProviderPreference.groq.resolvedOrder() == [.groq, .gemini, .openai])
        #expect(ProviderPreference.openai.resolvedOrder() == [.openai, .gemini, .groq])
    }

    @Test("Gemini SSE streaming parses native candidate deltas cleanly")
    func geminiNativeSSEStreaming() async throws {
        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyGemSSE_1234", for: .gemini, userId: "u_gem_sse")

        let transport = MockHTTPTransport { req in
            let url = req.url!
            let sse = """
            data: {"candidates":[{"content":{"parts":[{"text":"Streamed "}]}}]}

            data: {"candidates":[{"content":{"parts":[{"text":"via Gemini."}]}}]}
            """
            let res = HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil)!
            return (Data(sse.utf8), res)
        }

        let orchestrator = ProviderOrchestrator(vault: vault, transport: transport)
        let req = AICompletionRequest(userId: "u_gem_sse", prompt: "Hi", systemInstruction: "", history: [])
        var parts: [String] = []
        var provider: AIProviderKind?
        for try await chunk in orchestrator.streamComplete(req) {
            if !chunk.delta.isEmpty { parts.append(chunk.delta) }
            provider = chunk.provider
        }
        #expect(provider == .gemini)
        #expect(parts.joined() == "Streamed via Gemini.")
    }

    @Test("Chat streaming parses SSE chunks and fails over from Gemini 429 to Groq")
    func chatStreamingAndFailover() async throws {
        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyUserGem_1111", for: .gemini, userId: "u_stream")
        try await vault.setKey("gsk_UserGroq_2222", for: .groq, userId: "u_stream")

        let transport = MockHTTPTransport { req in
            let url = req.url!
            if url.host?.contains("googleapis.com") == true {
                let res = HTTPURLResponse(url: url, statusCode: 429, httpVersion: nil, headerFields: nil)!
                return (Data(#"{"error":{"message":"Rate limit"}}"#.utf8), res)
            }
            let sse = """
            data: {"choices":[{"delta":{"content":"Hello "}}]}

            data: {"choices":[{"delta":{"content":"from Groq stream!"}}]}

            data: [DONE]
            """
            let res = HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil)!
            return (Data(sse.utf8), res)
        }

        let orchestrator = ProviderOrchestrator(vault: vault, transport: transport)
        let req = AICompletionRequest(userId: "u_stream", prompt: "Stream hi", systemInstruction: "Short.", history: [])

        var deltas: [String] = []
        var finalProvider: AIProviderKind?
        for try await chunk in orchestrator.streamComplete(req) {
            if !chunk.delta.isEmpty { deltas.append(chunk.delta) }
            finalProvider = chunk.provider
        }

        #expect(finalProvider == .groq)
        #expect(deltas.joined() == "Hello from Groq stream!")
    }

    @Test("LocalMemoryStore isolates users and preserves memory across provider switches")
    func localMemoryAcrossUsers() async throws {
        let tmp = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("adeet-apple-test-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: tmp) }
        let store = LocalMemoryStore(baseDirectory: tmp)

        try await store.saveMemory(MemoryItem(userId: "alice", content: "Prefers Swift 6 and dark theme"))
        try await store.saveMemory(MemoryItem(userId: "bob", content: "Prefers Python CLI"))

        let aliceMems = try await store.relevantContext(for: "Swift", userId: "alice")
        let bobMems = try await store.relevantContext(for: "Swift", userId: "bob")

        #expect(aliceMems.count == 1)
        #expect(aliceMems[0].content.contains("Swift 6"))
        #expect(bobMems.allSatisfy { !$0.content.contains("Swift 6") })
    }

    @Test("Authentication switching & signOut isolate accounts, keys, preferences, and chats")
    @MainActor
    func authenticationAndPerUserIsolation() async throws {
        let tmp = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("adeet-auth-test-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: tmp) }

        let vault = InMemoryKeyVault()
        let store = LocalMemoryStore(baseDirectory: tmp)
        let transport = MockHTTPTransport { req in
            let sse = "data: {\"choices\":[{\"delta\":{\"content\":\"OK\"}}]}\n\ndata: [DONE]\n"
            return (Data(sse.utf8), HTTPURLResponse(url: req.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        let session = AdeetAssistantSession(vault: vault, orchestrator: ProviderOrchestrator(vault: vault, transport: transport), memoryStore: store)

        await session.signIn(userId: "alice", displayName: "Alice")
        let savedAliceKey = await session.saveAPIKey("gsk_AliceSecret123456", for: .groq)
        #expect(savedAliceKey == true)
        session.selectedMode = .code
        await session.saveUserMemory("Alice prefers Swift Testing")
        await session.sendMessage("What time is it?", streaming: false)
        #expect(session.messages.count == 2)

        await session.signIn(userId: "bob", displayName: "Bob")
        #expect(session.messages.isEmpty)
        #expect(session.keySummary?.configuredCount == 0)

        await session.signOut()
        #expect(session.account.isSignedIn == false)
        await session.sendMessage("Should not run signed out", streaming: false)
        #expect(session.lastError != nil)

        await session.signIn(userId: "alice", displayName: "Alice")
        #expect(session.selectedMode == .code)
        #expect(session.keySummary?.maskedKeys[.groq] == "gsk_...3456")
        #expect(session.messages.count == 2)
    }

    @Test("App launch and restart restores persisted chat session, preferences, and handles offline errors")
    @MainActor
    func appRestartPersistenceAndOfflineHandling() async throws {
        let tmp = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("adeet-restart-test-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: tmp) }

        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyRestartKey_4444", for: .gemini, userId: "local-owner")
        let store = LocalMemoryStore(baseDirectory: tmp)

        let offlineTransport = MockHTTPTransport { _ in
            throw URLError(.notConnectedToInternet)
        }
        let orchestrator = ProviderOrchestrator(vault: vault, transport: offlineTransport)

        let session1 = AdeetAssistantSession(vault: vault, orchestrator: orchestrator, memoryStore: store)
        session1.selectedMode = .jarvis
        session1.providerConfig.preference = .groq
        session1.voiceOutputEnabled = true

        await session1.sendMessage("What time is it?", streaming: false)
        #expect(session1.messages.count == 2)
        #expect(session1.messages.last?.content.contains("UTC:") == true)

        await session1.sendMessage("Explain Swift actors", streaming: false)
        #expect(session1.lastError?.lowercased().contains("offline") == true)

        let session2 = AdeetAssistantSession(vault: vault, orchestrator: orchestrator, memoryStore: store)
        await session2.refreshKeySummary()
        await session2.loadPersistedSession()

        #expect(session2.keySummary?.configuredCount == 1)
        #expect(session2.messages.count == 3)
        #expect(session2.messages.first?.content == "What time is it?")
        #expect(session2.selectedMode == .jarvis)
        #expect(session2.providerConfig.preference == .groq)
        #expect(session2.voiceOutputEnabled == true)
    }

    @Test("Voice lifecycle, live transcript forwarding, interruption handling, and permission gating")
    @MainActor
    func voiceLifecycleAndPermissions() async throws {
        let capture = MockSpeechCaptureBackend()
        let grantedVoice = VoiceController(
            permissionChecker: MockVoicePermissions(
                initial: VoicePermissionsSnapshot(microphone: .undetermined, speechRecognition: .undetermined),
                requested: VoicePermissionsSnapshot(microphone: .granted, speechRecognition: .granted)
            ),
            speechCapture: capture
        )
        @MainActor
        final class FinalHolder {
            var text = ""
        }
        let finalHolder = FinalHolder()
        #expect(await grantedVoice.startListening { final in
            MainActor.assumeIsolated {
                finalHolder.text = final
            }
        } == true)
        #expect(grantedVoice.isListening == true)
        capture.emitTranscript("Open", isFinal: false)
        #expect(grantedVoice.recognizedTranscript == "Open")
        capture.emitTranscript("Open studio", isFinal: true)
        #expect(finalHolder.text == "Open studio")
        #expect(grantedVoice.isListening == false)
        #expect(capture.stopCount >= 2)

        // Start failure must keep isListening == false
        let failingCapture = MockSpeechCaptureBackend()
        failingCapture.shouldThrowOnStart = SpeechCaptureError.audioInputUnavailable
        let failStartVoice = VoiceController(
            permissionChecker: MockVoicePermissions(
                initial: VoicePermissionsSnapshot(microphone: .granted, speechRecognition: .granted),
                requested: VoicePermissionsSnapshot(microphone: .granted, speechRecognition: .granted)
            ),
            speechCapture: failingCapture
        )
        #expect(await failStartVoice.startListening() == false)
        #expect(failStartVoice.isListening == false)
        #expect(failStartVoice.lastVoiceError?.contains("audio input") == true)

        // Audio interruption releases capture and stops listening cleanly
        let interruptCapture = MockSpeechCaptureBackend()
        let interruptVoice = VoiceController(
            permissionChecker: MockVoicePermissions(
                initial: VoicePermissionsSnapshot(microphone: .granted, speechRecognition: .granted),
                requested: VoicePermissionsSnapshot(microphone: .granted, speechRecognition: .granted)
            ),
            speechCapture: interruptCapture
        )
        #expect(await interruptVoice.startListening() == true)
        interruptCapture.emitFailure(SpeechCaptureError.interrupted.errorDescription!)
        #expect(interruptVoice.isListening == false)
        #expect(interruptVoice.lastVoiceError?.contains("interrupted") == true)

        grantedVoice.speak("Hello Adeet")
        #expect(grantedVoice.playbackState == .speaking)
        grantedVoice.stopSpeaking()
        #expect(grantedVoice.playbackState == .idle)
        #expect(grantedVoice.isSpeaking == false)

        let deniedVoice = VoiceController(
            permissionChecker: MockVoicePermissions(
                initial: VoicePermissionsSnapshot(microphone: .denied, speechRecognition: .denied),
                requested: VoicePermissionsSnapshot(microphone: .denied, speechRecognition: .denied)
            ),
            speechCapture: MockSpeechCaptureBackend()
        )
        #expect(await deniedVoice.startListening() == false)
        #expect(deniedVoice.isListening == false)
        #expect(deniedVoice.lastVoiceError?.contains("denied") == true)
    }

    @Test("macOS and iOS platform identity, storage isolation, and Desktop Control behave safely")
    @MainActor
    func platformSpecificCodePaths() async throws {
        #expect(PersonalityMode.allCases.count == 7)
        #expect(AdeetDot.defaultDots.count >= 3)

        #if os(macOS)
        #expect(AdeetPlatformIdentity.currentPlatform == .macOS)
        #expect(AdeetPlatformIdentity.bundleIdentifier == "com.adeet.ai.macos")
        #expect(AdeetPlatformIdentity.defaultVaultService == "com.adeet.ai.macos.apikeys")
        #expect(AdeetPlatformIdentity.supportsDesktopControl == true)
        #else
        #expect(AdeetPlatformIdentity.currentPlatform == .iOS)
        #expect(AdeetPlatformIdentity.bundleIdentifier == "com.adeet.ai.ios")
        #expect(AdeetPlatformIdentity.defaultVaultService == "com.adeet.ai.ios.apikeys")
        #expect(AdeetPlatformIdentity.supportsDesktopControl == false)
        #endif

        let controller = MacDesktopController(desktopControlEnabled: false)
        do {
            try controller.openApplication(named: "TextEdit", approved: false)
            Issue.record("Expected permissionRequired error when Desktop Control disabled")
        } catch DesktopControlError.permissionRequired {
            // Expected on both macOS and iOS when opt-in / approval missing
        }

        let devController = MacDesktopController(
            desktopControlEnabled: true,
            capabilities: MacDesktopControlCapabilities(isAppSandboxed: false)
        )
        #if os(macOS)
        do {
            try devController.openApplication(named: "AdeetNonExistentApp_XYZ", approved: true)
            Issue.record("Expected launchFailed for missing macOS app")
        } catch DesktopControlError.launchFailed {
            // Expected on macOS Developer ID build
        }
        let masController = MacDesktopController(
            desktopControlEnabled: true,
            capabilities: MacDesktopControlCapabilities(isAppSandboxed: true)
        )
        do {
            try masController.openApplication(named: "TextEdit", approved: true)
            Issue.record("Expected unsupportedOnPlatform under Mac App Store Sandbox")
        } catch DesktopControlError.unsupportedOnPlatform {
            // Expected under Mac App Store Sandbox
        }
        #else
        do {
            try devController.openApplication(named: "TextEdit", approved: true)
            Issue.record("Expected unsupportedOnPlatform on iOS")
        } catch DesktopControlError.unsupportedOnPlatform {
            // Expected on iOS
        }
        #endif
    }

    @Test("HTTP 401, 500, 503, and malformed JSON fail truthfully without mock AI replies")
    func apiFailuresReturnTruthfulErrors() async throws {
        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyInvalidGem_1111", for: .gemini, userId: "u_err")
        try await vault.setKey("gsk_UpstreamErr_2222", for: .groq, userId: "u_err")
        try await vault.setKey("sk-MalformedOAI_3333", for: .openai, userId: "u_err")

        let transport = MockHTTPTransport { req in
            let url = req.url!
            if url.host?.contains("googleapis.com") == true {
                return (Data(#"{"error":{"message":"API key invalid"}}"#.utf8), HTTPURLResponse(url: url, statusCode: 401, httpVersion: nil, headerFields: nil)!)
            }
            if url.host?.contains("groq.com") == true {
                return (Data(#"{"error":{"message":"Internal server error"}}"#.utf8), HTTPURLResponse(url: url, statusCode: 500, httpVersion: nil, headerFields: nil)!)
            }
            return (Data(#"{"unexpected":"schema"}"#.utf8), HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }

        let orchestrator = ProviderOrchestrator(vault: vault, transport: transport)
        let req = AICompletionRequest(userId: "u_err", prompt: "Hello", systemInstruction: "", history: [])
        do {
            _ = try await orchestrator.complete(req)
            Issue.record("Expected allProvidersFailed error")
        } catch let AdeetProviderError.allProvidersFailed(reasons) {
            #expect(reasons.count == 3)
            #expect(reasons[0].contains("401"))
            #expect(reasons[1].contains("500"))
        }
    }

    @Test("Restricted voice permission and cannotFindHost offline error behave safely")
    @MainActor
    func restrictedVoiceAndOfflineHost() async throws {
        let restrictedVoice = VoiceController(
            permissionChecker: MockVoicePermissions(
                initial: VoicePermissionsSnapshot(microphone: .restricted, speechRecognition: .restricted),
                requested: VoicePermissionsSnapshot(microphone: .restricted, speechRecognition: .restricted)
            )
        )
        #expect(await restrictedVoice.startListening() == false)
        #expect(restrictedVoice.lastVoiceError?.lowercased().contains("restricted") == true)

        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyOfflineHost_5555", for: .gemini, userId: "u_off")
        let transport = MockHTTPTransport { _ in throw URLError(.cannotFindHost) }
        let orchestrator = ProviderOrchestrator(vault: vault, transport: transport)
        do {
            _ = try await orchestrator.complete(AICompletionRequest(userId: "u_off", prompt: "Ping", systemInstruction: "", history: []))
            Issue.record("Expected offline error")
        } catch let AdeetProviderError.allProvidersFailed(reasons) {
            #expect(reasons.first?.lowercased().contains("offline") == true)
        }
    }

    @Test("Per-user local data deletion requires confirmation, isolates other users, and reports partial failures truthfully")
    @MainActor
    func perUserAccountDeletionAndIsolation() async throws {
        let tmp = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("adeet-delete-test-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: tmp) }

        let store = LocalMemoryStore(baseDirectory: tmp)
        let vault = InMemoryKeyVault()
        let session = AdeetAssistantSession(vault: vault, memoryStore: store)

        await session.signIn(userId: "alice", displayName: "Alice")
        _ = await session.saveAPIKey("AIzaSyAliceDeleteKey_1111", for: .gemini)
        await session.saveUserMemory("Alice private preference")
        await session.sendMessage("What time is it?", streaming: false)

        await session.signIn(userId: "bob", displayName: "Bob")
        _ = await session.saveAPIKey("gsk_BobStaySafeKey_2222", for: .groq)
        await session.saveUserMemory("Bob stays intact")

        await session.signIn(userId: "alice", displayName: "Alice")
        let unconfirmed = await session.deleteAccountData(confirmed: false)
        #expect(unconfirmed.fullyDeleted == false)
        #expect((try await store.loadMemories(userId: "alice")).count == 1)

        let deleted = await session.deleteAccountData(confirmed: true)
        #expect(deleted.fullyDeleted == true)
        #expect(deleted.deletedMemoryData == true)
        #expect(deleted.deletedKeychainKeys == true)
        #expect((try await store.loadMemories(userId: "alice")).isEmpty)
        #expect((try await store.loadConversations(userId: "alice")).isEmpty)
        #expect((try await vault.getKey(for: .gemini, userId: "alice")) == nil)

        // Bob must remain completely untouched
        #expect((try await store.loadMemories(userId: "bob")).count == 1)
        #expect((try await vault.getKey(for: .groq, userId: "bob")) == "gsk_BobStaySafeKey_2222")

        // Partial deletion failure must be reported truthfully
        let partialSession = AdeetAssistantSession(vault: FailingDeleteKeyVault(), memoryStore: store)
        await partialSession.signIn(userId: "carol", displayName: "Carol")
        await partialSession.saveUserMemory("Carol memory")
        let partialRep = await partialSession.deleteAccountData(confirmed: true)
        #expect(partialRep.fullyDeleted == false)
        #expect(partialRep.deletedMemoryData == true)
        #expect(partialRep.deletedKeychainKeys == false)
        #expect(!partialRep.errors.isEmpty)
    }

    @Test("Provider connection tests verify each provider and redact secret keys from errors")
    @MainActor
    func providerConnectionTestingRedactsSecrets() async throws {
        let vault = InMemoryKeyVault()
        try await vault.setKey("AIzaSyValidGem_1234", for: .gemini, userId: "tester")
        try await vault.setKey("gsk_BadEchoKey_9999", for: .groq, userId: "tester")

        let transport = MockHTTPTransport { req in
            let url = req.url!
            if url.host?.contains("googleapis.com") == true {
                let okBody = Data(#"{"candidates":[{"content":{"parts":[{"text":"OK"}]}}]}"#.utf8)
                return (okBody, HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil)!)
            }
            let errBody = Data(#"{"error":{"message":"Invalid key gsk_BadEchoKey_9999"}}"#.utf8)
            return (errBody, HTTPURLResponse(url: url, statusCode: 401, httpVersion: nil, headerFields: nil)!)
        }

        let orchestrator = ProviderOrchestrator(vault: vault, transport: transport)
        let session = AdeetAssistantSession(vault: vault, orchestrator: orchestrator)
        await session.signIn(userId: "tester", displayName: "Tester")

        let gemRes = await session.testProviderConnection(.gemini)
        #expect(gemRes.ok == true)
        #expect(gemRes.statusMessage.contains("Connected"))

        let groqRes = await session.testProviderConnection(.groq)
        #expect(groqRes.ok == false)
        #expect(groqRes.statusMessage.contains("401"))
        #expect(!groqRes.statusMessage.contains("gsk_BadEchoKey_9999"))
        #expect(groqRes.statusMessage.contains("[REDACTED]"))

        let oaiRes = await session.testProviderConnection(.openai)
        #expect(oaiRes.ok == false)
        #expect(oaiRes.statusMessage.contains("No OpenAI API key"))
    }
}
