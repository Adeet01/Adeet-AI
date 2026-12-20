import Foundation
import AdeetFoundation

public struct ProviderConnectionTestResult: Sendable, Equatable {
    public let provider: AIProviderKind
    public let ok: Bool
    public let model: String
    public let statusMessage: String

    public init(provider: AIProviderKind, ok: Bool, model: String, statusMessage: String) {
        self.provider = provider
        self.ok = ok
        self.model = model
        self.statusMessage = statusMessage
    }
}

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

    private func resolvedCredentials(for request: AICompletionRequest) async throws -> [(AIProviderKind, String)] {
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
        return available
    }

    public func complete(_ request: AICompletionRequest) async throws -> AICompletionResponse {
        let available = try await resolvedCredentials(for: request)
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

    public nonisolated func streamComplete(_ request: AICompletionRequest) -> AsyncThrowingStream<AIStreamChunk, Error> {
        AsyncThrowingStream { continuation in
            Task {
                do {
                    let available = try await self.resolvedCredentials(for: request)
                    var failureReasons: [String] = []

                    for (kind, key) in available {
                        guard let client = self.clients[kind] else { continue }
                        let model = request.config.model(for: kind)
                        do {
                            let chunks = try await client.streamGenerate(
                                request: request,
                                apiKey: key,
                                model: model,
                                transport: self.transport
                            )
                            for piece in chunks {
                                continuation.yield(AIStreamChunk(delta: piece, provider: kind, model: model, isDone: false))
                            }
                            continuation.yield(AIStreamChunk(delta: "", provider: kind, model: model, isDone: true))
                            continuation.finish()
                            return
                        } catch {
                            failureReasons.append(error.localizedDescription)
                        }
                    }

                    continuation.finish(throwing: AdeetProviderError.allProvidersFailed(failureReasons))
                } catch {
                    continuation.finish(throwing: error)
                }
            }
        }
    }

    public func testConnection(
        for kind: AIProviderKind,
        userId: String,
        config: ProviderRuntimeConfig = ProviderRuntimeConfig()
    ) async -> ProviderConnectionTestResult {
        let model = config.model(for: kind)
        let key: String?
        do {
            key = try await vault.getKey(for: kind, userId: userId)
        } catch {
            return ProviderConnectionTestResult(
                provider: kind,
                ok: false,
                model: model,
                statusMessage: error.localizedDescription
            )
        }

        guard let rawKey = key?.trimmingCharacters(in: .whitespacesAndNewlines), !rawKey.isEmpty else {
            return ProviderConnectionTestResult(
                provider: kind,
                ok: false,
                model: model,
                statusMessage: "No \(kind.displayName) API key saved for this account."
            )
        }

        guard let client = clients[kind] else {
            return ProviderConnectionTestResult(
                provider: kind,
                ok: false,
                model: model,
                statusMessage: "\(kind.displayName) client is unavailable."
            )
        }

        let probe = AICompletionRequest(
            userId: userId,
            prompt: "Reply with OK.",
            systemInstruction: "Respond concisely with OK.",
            history: [],
            config: config
        )

        do {
            let reply = try await client.generate(
                request: probe,
                apiKey: rawKey,
                model: model,
                transport: transport
            )
            let trimmed = reply.trimmingCharacters(in: .whitespacesAndNewlines)
            if trimmed.isEmpty {
                return ProviderConnectionTestResult(
                    provider: kind,
                    ok: false,
                    model: model,
                    statusMessage: "\(kind.displayName) returned an empty response."
                )
            }
            return ProviderConnectionTestResult(
                provider: kind,
                ok: true,
                model: model,
                statusMessage: "Connected (\(model))"
            )
        } catch {
            let safeMsg = error.localizedDescription.replacingOccurrences(of: rawKey, with: "[REDACTED]")
            return ProviderConnectionTestResult(
                provider: kind,
                ok: false,
                model: model,
                statusMessage: safeMsg
            )
        }
    }
}
