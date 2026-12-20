import Foundation

public struct LocalClockHelper: Sendable {
    public static func currentClockAnswer(for prompt: String, now: Date = Date(), timeZone: TimeZone = .current) -> String? {
        let lower = prompt.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
        let clockTriggers = ["what time", "current time", "what is the time", "what date", "today's date", "day is it"]
        guard clockTriggers.contains(where: { lower.contains($0) }) else {
            return nil
        }
        let localFormatter = DateFormatter()
        localFormatter.dateStyle = .full
        localFormatter.timeStyle = .medium
        localFormatter.timeZone = timeZone

        let utcFormatter = ISO8601DateFormatter()
        utcFormatter.timeZone = TimeZone(secondsFromGMT: 0)
        return "Local time (\(timeZone.identifier)): \(localFormatter.string(from: now)) | UTC: \(utcFormatter.string(from: now))"
    }
}
