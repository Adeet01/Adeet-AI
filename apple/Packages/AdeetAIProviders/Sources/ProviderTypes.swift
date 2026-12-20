import Foundation
import AdeetFoundation

public enum ChatRole: String, Codable, Sendable {
    case system
    case user
    case assistant
}

public struct ChatMessage: Identifiable, Codable, Sendable, Equatable {
    public let id: UUID
    public let role: ChatRole
    public let content: String
    public let timestamp: Date
    public let providerUsed: AIProviderKind?
    public let modelUsed: String?

    public init(
        id: UUID = UUID(),
        role: ChatRole,
        content: String,
        timestamp: Date = Date(),
        providerUsed: AIProviderKind? = nil,
        modelUsed: String? = nil
    ) {
        self.id = id
        self.role = role
        self.content = content
        self.timestamp = timestamp
        self.providerUsed = providerUsed
        self.modelUsed = modelUsed
    }
}

public struct AICompletionRequest: Sendable {
    public let userId: String
    public let prompt: String
    public let systemInstruction: String
    public let history: [ChatMessage]
    public let config: ProviderRuntimeConfig

    public init(
        userId: String,
        prompt: String,
        systemInstruction: String,
        history: [ChatMessage],
        config: ProviderRuntimeConfig = ProviderRuntimeConfig()
    ) {
        self.userId = userId
        self.prompt = prompt
        self.systemInstruction = systemInstruction
        self.history = history
        self.config = config
    }
}

public struct AICompletionResponse: Sendable, Equatable {
    public let text: String
    public let provider: AIProviderKind
    public let model: String
    public let attemptedProviders: [AIProviderKind]

    public init(
        text: String,
        provider: AIProviderKind,
        model: String,
        attemptedProviders: [AIProviderKind]
    ) {
        self.text = text
        self.provider = provider
        self.model = model
        self.attemptedProviders = attemptedProviders
    }
}

public protocol HTTPTransport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

public final class URLSessionHTTPTransport: HTTPTransport, @unchecked Sendable {
    private let session: URLSession

    public init(session: URLSession = .shared) {
        self.session = session
    }

    public func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw URLError(.badServerResponse)
        }
        return (data, http)
    }
}

public protocol AIProviderClient: Sendable {
    var kind: AIProviderKind { get }
    func generate(
        request: AICompletionRequest,
        apiKey: String,
        model: String,
        transport: HTTPTransport
    ) async throws -> String
}
