import Foundation
import AdeetFoundation

public actor ProviderOrchestrator {
    private let vault: KeyVaultStore
    private let transport: HTTPTransport
    private let clients: [AIProviderKind: AIProviderClient]

    public init(
        vault: KeyVaultStore,
        transport: HTTPTransport = URLSessionHTTPTransport(),
        clients: [AIProviderKind: AIProviderClient] = [
            .gemini: GeminiClient(),
            .groq: OpenAICompatibleClient.groq(),
            .openai: OpenAICompatibleClient.openai()
        ]
    ) {
        self.vault = vault
        self.transport = transport
        self.clients = clients
    }

    public func complete(_ request: AICompletionRequest) async throws -> AICompletionResponse {
        let ordered = request.config.preference.resolvedOrder().filter {
            request.config.enabledProviders.contains($0)
        }

        var available: [(AIProviderKind, String)] = []
        for kind in ordered {
            if let key = try await vault.getKey(for: kind, userId: request.userId),
               !key.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                available.append((kind, key))
            }
        }

        guard !available.isEmpty else {
            throw AdeetProviderError.userAPIKeyRequired(
                "No AI provider API key is configured for your Apple account. Add your Google Gemini, Groq, or OpenAI key in Settings."
            )
        }

        var attempted: [AIProviderKind] = []
        var failureReasons: [String] = []

        for (kind, key) in available {
            guard let client = clients[kind] else { continue }
            attempted.append(kind)
            let model = request.config.model(for: kind)
            do {
                let text = try await client.generate(
                    request: request,
                    apiKey: key,
                    model: model,
                    transport: transport
                )
                return AICompletionResponse(
                    text: text,
                    provider: kind,
                    model: model,
                    attemptedProviders: attempted
                )
            } catch {
                failureReasons.append(error.localizedDescription)
            }
        }

        throw AdeetProviderError.allProvidersFailed(failureReasons)
    }
}
