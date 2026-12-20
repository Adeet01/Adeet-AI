import Foundation
import AdeetFoundation

public struct OpenAICompatibleClient: AIProviderClient {
    public let kind: AIProviderKind
    private let endpointURL: URL

    public init(kind: AIProviderKind, endpointURL: URL) {
        self.kind = kind
        self.endpointURL = endpointURL
    }

    public static func groq() -> OpenAICompatibleClient {
        OpenAICompatibleClient(
            kind: .groq,
            endpointURL: URL(string: "https://api.groq.com/openai/v1/chat/completions")!
        )
    }

    public static func openai() -> OpenAICompatibleClient {
        OpenAICompatibleClient(
            kind: .openai,
            endpointURL: URL(string: "https://api.openai.com/v1/chat/completions")!
        )
    }

    public func generate(
        request: AICompletionRequest,
        apiKey: String,
        model: String,
        transport: HTTPTransport
    ) async throws -> String {
        var messages: [[String: String]] = []
        let sys = request.systemInstruction.trimmingCharacters(in: .whitespacesAndNewlines)
        if !sys.isEmpty {
            messages.append(["role": "system", "content": sys])
        }
        for item in request.history.suffix(12) {
            messages.append(["role": item.role.rawValue, "content": item.content])
        }
        messages.append(["role": "user", "content": request.prompt])

        let payload: [String: Any] = [
            "model": model,
            "messages": messages,
            "stream": false
        ]

        var urlRequest = URLRequest(url: endpointURL, timeoutInterval: request.config.requestTimeoutSeconds)
        urlRequest.httpMethod = "POST"
        urlRequest.setValue("application/json", forHTTPHeaderField: "Content-Type")
        urlRequest.setValue("Bearer \(apiKey)", forHTTPHeaderField: "Authorization")
        urlRequest.httpBody = try JSONSerialization.data(withJSONObject: payload)

        let (data, http): (Data, HTTPURLResponse)
        do {
            (data, http) = try await transport.send(urlRequest)
        } catch let urlErr as URLError where urlErr.code == .timedOut {
            throw AdeetProviderError.timeout(provider: kind)
        }

        if http.statusCode == 429 {
            throw AdeetProviderError.rateLimited(provider: kind, retryAfterSeconds: nil)
        }
        guard (200..<300).contains(http.statusCode) else {
            let msg = parseErrorMessage(from: data) ?? "HTTP \(http.statusCode)"
            throw AdeetProviderError.upstreamFailure(provider: kind, statusCode: http.statusCode, message: msg)
        }

        guard let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let choices = obj["choices"] as? [[String: Any]],
              let message = choices.first?["message"] as? [String: Any],
              let text = (message["content"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !text.isEmpty else {
            throw AdeetProviderError.upstreamFailure(provider: kind, statusCode: http.statusCode, message: "\(kind.displayName) returned an empty completion.")
        }
        return text
    }

    private func parseErrorMessage(from data: Data) -> String? {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let err = obj["error"] as? [String: Any],
              let msg = err["message"] as? String else { return nil }
        return msg
    }
}
