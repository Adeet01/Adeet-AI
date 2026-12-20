import Foundation
import AdeetFoundation

public struct MemoryItem: Identifiable, Codable, Sendable, Equatable {
    public let id: UUID
    public let userId: String
    public let category: String
    public let content: String
    public let sourceMode: String
    public let createdAt: Date

    public init(
        id: UUID = UUID(),
        userId: String,
        category: String = "fact",
        content: String,
        sourceMode: String = "Adeet AI",
        createdAt: Date = Date()
    ) {
        self.id = id
        self.userId = userId
        self.category = category
        self.content = content
        self.sourceMode = sourceMode
        self.createdAt = createdAt
    }
}

public struct StoredConversation: Identifiable, Codable, Sendable, Equatable {
    public let id: String
    public let userId: String
    public var title: String
    public var messages: [StoredMessage]
    public var updatedAt: Date

    public init(
        id: String = UUID().uuidString,
        userId: String,
        title: String,
        messages: [StoredMessage] = [],
        updatedAt: Date = Date()
    ) {
        self.id = id
        self.userId = userId
        self.title = title
        self.messages = messages
        self.updatedAt = updatedAt
    }
}

public struct StoredMessage: Identifiable, Codable, Sendable, Equatable {
    public let id: UUID
    public let role: String
    public let content: String
    public let provider: String?
    public let timestamp: Date

    public init(
        id: UUID = UUID(),
        role: String,
        content: String,
        provider: String? = nil,
        timestamp: Date = Date()
    ) {
        self.id = id
        self.role = role
        self.content = content
        self.provider = provider
        self.timestamp = timestamp
    }
}

public struct UserRuntimePreferences: Codable, Sendable, Equatable {
    public var selectedModeRaw: String
    public var providerPreference: ProviderPreference
    public var voiceOutputEnabled: Bool
    public var desktopControlEnabled: Bool

    public init(
        selectedModeRaw: String = "Adeet AI Mode",
        providerPreference: ProviderPreference = .auto,
        voiceOutputEnabled: Bool = false,
        desktopControlEnabled: Bool = false
    ) {
        self.selectedModeRaw = selectedModeRaw
        self.providerPreference = providerPreference
        self.voiceOutputEnabled = voiceOutputEnabled
        self.desktopControlEnabled = desktopControlEnabled
    }
}
