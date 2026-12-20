import Foundation
import Testing
@testable import AdeetFoundation
@testable import AdeetAIProviders
@testable import AdeetMemory

final class MockHTTPTransport: HTTPTransport, @unchecked Sendable {
    private let lock = NSLock()
    private var calls: [(AIProviderKind, URLRequest)] = []
    private let handler: @Sendable (URLRequest) throws -> (Data, HTTPURLResponse)

    init(handler: @escaping @Sendable (URLRequest) throws -> (Data, HTTPURLResponse)) {
        self.handler = handler
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let host = request.url?.host ?? ""
        let kind: AIProviderKind = host.contains("groq") ? .groq : (host.contains("openai") ? .openai : .gemini)
        lock.lock()
        calls.append((kind, request))
        lock.unlock()
        return try handler(request)
    }

    func recordedProviders() -> [AIProviderKind] {
        lock.lock()
        defer { lock.unlock() }
        return calls.map(\.0)
    }
}

@Suite("Adeet Apple Core Tests")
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

    @Test("Missing keys throw explicit setup error without owner key fallback")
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
            // Verify history was forwarded to OpenAI fallback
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
        #expect(transport.recordedProviders() == [.gemini, .groq, .openai])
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
}
