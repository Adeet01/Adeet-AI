import Foundation

public enum AdeetPlatformKind: String, Codable, Sendable {
    case macOS
    case iOS
}

public enum AdeetPlatformIdentity {
    #if os(macOS)
    public static let currentPlatform: AdeetPlatformKind = .macOS
    public static let bundleIdentifier: String = "com.adeet.ai.macos"
    public static let defaultVaultService: String = "com.adeet.ai.macos.apikeys"
    public static let defaultStorageFolder: String = "AdeetAI-macOS"
    public static let supportsDesktopControl: Bool = true
    #else
    public static let currentPlatform: AdeetPlatformKind = .iOS
    public static let bundleIdentifier: String = "com.adeet.ai.ios"
    public static let defaultVaultService: String = "com.adeet.ai.ios.apikeys"
    public static let defaultStorageFolder: String = "AdeetAI-iOS"
    public static let supportsDesktopControl: Bool = false
    #endif
}

public struct AuthenticatedAccount: Codable, Sendable, Equatable {
    public let userId: String
    public let displayName: String
    public let isSignedIn: Bool

    public init(userId: String, displayName: String, isSignedIn: Bool = true) {
        self.userId = userId
        self.displayName = displayName
        self.isSignedIn = isSignedIn
    }

    public static let defaultLocal = AuthenticatedAccount(
        userId: "local-owner",
        displayName: "Local Account",
        isSignedIn: true
    )
}

public enum AIProviderKind: String, CaseIterable, Codable, Sendable {
    case gemini
    case groq
    case openai

    public var displayName: String {
        switch self {
        case .gemini: return "Google Gemini"
        case .groq: return "Groq"
        case .openai: return "OpenAI"
        }
    }

    public var defaultModel: String {
        switch self {
        case .gemini: return "gemini-2.5-flash"
        case .groq: return "llama-3.3-70b-versatile"
        case .openai: return "gpt-4o-mini"
        }
    }

    public static let canonicalFallbackOrder: [AIProviderKind] = [.gemini, .groq, .openai]
}

public enum ProviderPreference: String, Codable, Sendable {
    case auto
    case gemini
    case groq
    case openai

    public func resolvedOrder() -> [AIProviderKind] {
        switch self {
        case .auto, .gemini:
            return [.gemini, .groq, .openai]
        case .groq:
            return [.groq, .gemini, .openai]
        case .openai:
            return [.openai, .gemini, .groq]
        }
    }
}

public struct ProviderRuntimeConfig: Sendable, Codable, Equatable {
    public var preference: ProviderPreference
    public var enabledProviders: Set<AIProviderKind>
    public var models: [AIProviderKind: String]
    public var requestTimeoutSeconds: TimeInterval

    public init(
        preference: ProviderPreference = .auto,
        enabledProviders: Set<AIProviderKind> = Set(AIProviderKind.allCases),
        models: [AIProviderKind: String] = [
            .gemini: AIProviderKind.gemini.defaultModel,
            .groq: AIProviderKind.groq.defaultModel,
            .openai: AIProviderKind.openai.defaultModel
        ],
        requestTimeoutSeconds: TimeInterval = 45
    ) {
        self.preference = preference
        self.enabledProviders = enabledProviders
        self.models = models
        self.requestTimeoutSeconds = max(5, requestTimeoutSeconds)
    }

    public func model(for provider: AIProviderKind) -> String {
        let configured = models[provider]?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return configured.isEmpty ? provider.defaultModel : configured
    }
}
