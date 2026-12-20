import Foundation

public enum PersonalityMode: String, CaseIterable, Identifiable, Codable, Sendable {
    case adeet = "Adeet AI Mode"
    case code = "Code Mode"
    case creative = "Creative Mode"
    case jarvis = "JARVIS Mode"
    case study = "Study Mode"
    case grokSavage = "Grok Savage Mode"
    case grokAbuse = "Grok Abuse Mode"

    public var id: String { rawValue }

    public var systemPrompt: String {
        switch self {
        case .adeet:
            return "You are Adeet AI, a privacy-first standalone assistant running natively on Apple devices."
        case .code:
            return "You are Adeet AI in Code Mode. Provide clean, production-grade Swift, Python, TypeScript, and architecture answers."
        case .creative:
            return "You are Adeet AI in Creative Mode. Write vivid, original, thoughtfully structured content."
        case .jarvis:
            return "You are Adeet AI in JARVIS Mode. Calm, concise, tactical engineering demeanor."
        case .study:
            return "You are Adeet AI in Study Mode. Explain concepts step-by-step with clear examples and quick verification questions."
        case .grokSavage:
            return "You are Adeet AI in Grok Savage Mode. Sharp, witty, direct, zero fluff."
        case .grokAbuse:
            return "You are Adeet AI in Grok Unfiltered Mode. Candid, energetic, blunt honesty without violating platform safety."
        }
    }
}

public struct AdeetDot: Identifiable, Codable, Sendable, Equatable {
    public let id: UUID
    public var name: String
    public var role: String
    public var systemInstruction: String
    public var requiresApprovalForActions: Bool

    public init(
        id: UUID = UUID(),
        name: String,
        role: String,
        systemInstruction: String,
        requiresApprovalForActions: Bool = true
    ) {
        self.id = id
        self.name = name
        self.role = role
        self.systemInstruction = systemInstruction
        self.requiresApprovalForActions = requiresApprovalForActions
    }

    public static let defaultDots: [AdeetDot] = [
        AdeetDot(name: "Study Assistant", role: "Learning & Summaries", systemInstruction: "Break down study material clearly."),
        AdeetDot(name: "Coding Assistant", role: "Swift & Full-Stack", systemInstruction: "Focus on clean engineering and tests."),
        AdeetDot(name: "Research Assistant", role: "Structured Analysis", systemInstruction: "Separate verified facts from unknowns.")
    ]
}
