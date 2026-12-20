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
        let cleanModel = model.replacingOccurrences(of: "models/", with: "")
        var components = URLComponents(string: "https://generativelanguage.googleapis.com/v1beta/models/\(cleanModel):generateContent")!
        components.queryItems = [URLQueryItem(name: "key", value: apiKey)]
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

        let (data, http): (Data, HTTPURLResponse)
        do {
            (data, http) = try await transport.send(urlRequest)
        } catch let urlErr as URLError where urlErr.code == .timedOut {
            throw AdeetProviderError.timeout(provider: .gemini)
        }

        if http.statusCode == 429 {
            throw AdeetProviderError.rateLimited(provider: .gemini, retryAfterSeconds: nil)
        }
        guard (200..<300).contains(http.statusCode) else {
            let msg = parseErrorMessage(from: data) ?? "HTTP \(http.statusCode)"
            throw AdeetProviderError.upstreamFailure(provider: .gemini, statusCode: http.statusCode, message: msg)
        }

        guard let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let candidates = obj["candidates"] as? [[String: Any]],
              let content = candidates.first?["content"] as? [String: Any],
              let parts = content["parts"] as? [[String: Any]] else {
            throw AdeetProviderError.upstreamFailure(provider: .gemini, statusCode: http.statusCode, message: "Malformed Gemini response payload.")
        }

        let text = parts.compactMap { $0["text"] as? String }.joined().trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else {
            throw AdeetProviderError.upstreamFailure(provider: .gemini, statusCode: http.statusCode, message: "Gemini returned an empty response.")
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
