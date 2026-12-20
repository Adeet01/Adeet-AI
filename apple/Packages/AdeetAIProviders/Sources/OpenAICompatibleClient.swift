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
        let urlRequest = try buildRequest(request: request, apiKey: apiKey, model: model, streaming: false)
        let (data, http) = try await execute(urlRequest, transport: transport)
        return try parseNonStreamingResponse(data: data, statusCode: http.statusCode)
    }

    public func streamGenerate(
        request: AICompletionRequest,
        apiKey: String,
        model: String,
        transport: HTTPTransport
    ) async throws -> [String] {
        let urlRequest = try buildRequest(request: request, apiKey: apiKey, model: model, streaming: true)
        let (data, http) = try await execute(urlRequest, transport: transport)

        let raw = String(data: data, encoding: .utf8) ?? ""
        var chunks: [String] = []
        for line in raw.components(separatedBy: .newlines) {
            let trimmed = line.trimmingCharacters(in: .whitespacesAndNewlines)
            guard trimmed.hasPrefix("data:") else { continue }
            let jsonText = String(trimmed.dropFirst(5)).trimmingCharacters(in: .whitespacesAndNewlines)
            guard !jsonText.isEmpty, jsonText != "[DONE]",
                  let jsonData = jsonText.data(using: .utf8),
                  let obj = try? JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
                  let choices = obj["choices"] as? [[String: Any]],
                  let delta = choices.first?["delta"] as? [String: Any],
                  let piece = delta["content"] as? String,
                  !piece.isEmpty else {
                continue
            }
            chunks.append(piece)
        }
        if !chunks.isEmpty {
            return chunks
        }
        let fallback = try parseNonStreamingResponse(data: data, statusCode: http.statusCode)
        return [fallback]
    }

    private func buildRequest(request: AICompletionRequest, apiKey: String, model: String, streaming: Bool) throws -> URLRequest {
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
            "stream": streaming
        ]

        var urlRequest = URLRequest(url: endpointURL, timeoutInterval: request.config.requestTimeoutSeconds)
        urlRequest.httpMethod = "POST"
        urlRequest.setValue("application/json", forHTTPHeaderField: "Content-Type")
        urlRequest.setValue("Bearer \(apiKey)", forHTTPHeaderField: "Authorization")
        urlRequest.httpBody = try JSONSerialization.data(withJSONObject: payload)
        return urlRequest
    }

    private func execute(_ urlRequest: URLRequest, transport: HTTPTransport) async throws -> (Data, HTTPURLResponse) {
        let (data, http): (Data, HTTPURLResponse)
        do {
            (data, http) = try await transport.send(urlRequest)
        } catch let urlErr as URLError where urlErr.code == .timedOut {
            throw AdeetProviderError.timeout(provider: kind)
        } catch let urlErr as URLError where urlErr.isOfflineOrUnreachable {
            throw AdeetProviderError.offline(provider: kind)
        }

        if http.statusCode == 429 {
            throw AdeetProviderError.rateLimited(provider: kind, retryAfterSeconds: nil)
        }
        guard (200..<300).contains(http.statusCode) else {
            let msg = parseErrorMessage(from: data) ?? "HTTP \(http.statusCode)"
            throw AdeetProviderError.upstreamFailure(provider: kind, statusCode: http.statusCode, message: msg)
        }
        return (data, http)
    }

    private func parseNonStreamingResponse(data: Data, statusCode: Int) throws -> String {
        guard let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let choices = obj["choices"] as? [[String: Any]],
              let message = choices.first?["message"] as? [String: Any],
              let text = (message["content"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !text.isEmpty else {
            throw AdeetProviderError.upstreamFailure(provider: kind, statusCode: statusCode, message: "\(kind.displayName) returned an empty completion.")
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
