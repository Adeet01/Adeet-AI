import Foundation
import AdeetFoundation

public struct GeminiClient: AIProviderClient {
    public let kind: AIProviderKind = .gemini

    public init() {}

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
                  let candidates = obj["candidates"] as? [[String: Any]],
                  let content = candidates.first?["content"] as? [String: Any],
                  let parts = content["parts"] as? [[String: Any]] else {
                continue
            }
            let piece = parts.compactMap { $0["text"] as? String }.joined()
            if !piece.isEmpty {
                chunks.append(piece)
            }
        }
        if !chunks.isEmpty {
            return chunks
        }
        let fallback = try parseNonStreamingResponse(data: data, statusCode: http.statusCode)
        return [fallback]
    }

    private func buildRequest(request: AICompletionRequest, apiKey: String, model: String, streaming: Bool) throws -> URLRequest {
        let cleanModel = model.replacingOccurrences(of: "models/", with: "")
        let action = streaming ? "streamGenerateContent" : "generateContent"
        var components = URLComponents(string: "https://generativelanguage.googleapis.com/v1beta/models/\(cleanModel):\(action)")!
        var items = [URLQueryItem(name: "key", value: apiKey)]
        if streaming {
            items.append(URLQueryItem(name: "alt", value: "sse"))
        }
        components.queryItems = items
        guard let url = components.url else {
            throw AdeetProviderError.upstreamFailure(provider: .gemini, statusCode: 400, message: "Invalid Gemini endpoint URL.")
        }

        var contents: [[String: Any]] = request.history.suffix(12).map { msg in
            [
                "role": msg.role == .user ? "user" : "model",
                "parts": [["text": msg.content]]
            ]
        }
        contents.append([
            "role": "user",
            "parts": [["text": request.prompt]]
        ])

        var payload: [String: Any] = ["contents": contents]
        if !request.systemInstruction.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            payload["system_instruction"] = ["parts": [["text": request.systemInstruction]]]
        }

        var urlRequest = URLRequest(url: url, timeoutInterval: request.config.requestTimeoutSeconds)
        urlRequest.httpMethod = "POST"
        urlRequest.setValue("application/json", forHTTPHeaderField: "Content-Type")
        urlRequest.httpBody = try JSONSerialization.data(withJSONObject: payload)
        return urlRequest
    }

    private func execute(_ urlRequest: URLRequest, transport: HTTPTransport) async throws -> (Data, HTTPURLResponse) {
        let (data, http): (Data, HTTPURLResponse)
        do {
            (data, http) = try await transport.send(urlRequest)
        } catch let urlErr as URLError where urlErr.code == .timedOut {
            throw AdeetProviderError.timeout(provider: .gemini)
        } catch let urlErr as URLError where urlErr.isOfflineOrUnreachable {
            throw AdeetProviderError.offline(provider: .gemini)
        }

        if http.statusCode == 429 {
            throw AdeetProviderError.rateLimited(provider: .gemini, retryAfterSeconds: nil)
        }
        guard (200..<300).contains(http.statusCode) else {
            let msg = parseErrorMessage(from: data) ?? "HTTP \(http.statusCode)"
            throw AdeetProviderError.upstreamFailure(provider: .gemini, statusCode: http.statusCode, message: msg)
        }
        return (data, http)
    }

    private func parseNonStreamingResponse(data: Data, statusCode: Int) throws -> String {
        guard let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let candidates = obj["candidates"] as? [[String: Any]],
              let content = candidates.first?["content"] as? [String: Any],
              let parts = content["parts"] as? [[String: Any]] else {
            throw AdeetProviderError.upstreamFailure(provider: .gemini, statusCode: statusCode, message: "Malformed Gemini response payload.")
        }

        let text = parts.compactMap { $0["text"] as? String }.joined().trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else {
            throw AdeetProviderError.upstreamFailure(provider: .gemini, statusCode: statusCode, message: "Gemini returned an empty response.")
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
