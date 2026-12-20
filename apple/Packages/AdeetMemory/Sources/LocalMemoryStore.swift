import Foundation
import AdeetFoundation

public struct LocalDataDeletionReport: Sendable, Equatable {
    public let userId: String
    public let deletedMemoriesFile: Bool
    public let deletedConversationsFile: Bool
    public let deletedPreferencesFile: Bool
    public let deletedUserDirectory: Bool
    public let errors: [String]

    public var succeeded: Bool {
        errors.isEmpty
    }

    public init(
        userId: String,
        deletedMemoriesFile: Bool,
        deletedConversationsFile: Bool,
        deletedPreferencesFile: Bool,
        deletedUserDirectory: Bool,
        errors: [String]
    ) {
        self.userId = userId
        self.deletedMemoriesFile = deletedMemoriesFile
        self.deletedConversationsFile = deletedConversationsFile
        self.deletedPreferencesFile = deletedPreferencesFile
        self.deletedUserDirectory = deletedUserDirectory
        self.errors = errors
    }
}

public actor LocalMemoryStore {
    private let baseDirectory: URL
    private let encoder: JSONEncoder
    private let decoder: JSONDecoder

    public init(baseDirectory: URL? = nil, storageFolder: String = AdeetPlatformIdentity.defaultStorageFolder) {
        if let baseDirectory {
            self.baseDirectory = baseDirectory
        } else {
            let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
                ?? URL(fileURLWithPath: NSTemporaryDirectory())
            self.baseDirectory = appSupport.appendingPathComponent(storageFolder, isDirectory: true)
        }
        let enc = JSONEncoder()
        enc.dateEncodingStrategy = .iso8601
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        self.encoder = enc

        let dec = JSONDecoder()
        dec.dateDecodingStrategy = .iso8601
        self.decoder = dec
    }

    private func sanitizeUserId(_ userId: String) throws -> String {
        let trimmed = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            throw AdeetProviderError.unauthorizedUserScope
        }
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_"))
        return String(trimmed.unicodeScalars.map { allowed.contains($0) ? Character($0) : "_" })
    }

    private func userDir(for userId: String) throws -> URL {
        let safe = try sanitizeUserId(userId)
        let dir = baseDirectory.appendingPathComponent("users", isDirectory: true).appendingPathComponent(safe, isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    public func saveMemory(_ item: MemoryItem) async throws {
        var existing = try await loadMemories(userId: item.userId)
        if !existing.contains(where: { $0.content.caseInsensitiveCompare(item.content) == .orderedSame }) {
            existing.insert(item, at: 0)
        }
        let url = try userDir(for: item.userId).appendingPathComponent("memories.json")
        let data = try encoder.encode(existing)
        try data.write(to: url, options: .atomic)
    }

    public func loadMemories(userId: String) async throws -> [MemoryItem] {
        let url = try userDir(for: userId).appendingPathComponent("memories.json")
        guard FileManager.default.fileExists(atPath: url.path) else { return [] }
        let data = try Data(contentsOf: url)
        return try decoder.decode([MemoryItem].self, from: data)
    }

    public func relevantContext(for query: String, userId: String, limit: Int = 6) async throws -> [MemoryItem] {
        let all = try await loadMemories(userId: userId)
        let tokens = query.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber }).map(String.init)
        guard !tokens.isEmpty else {
            return Array(all.prefix(limit))
        }
        let scored = all.map { item -> (MemoryItem, Int) in
            let lower = item.content.lowercased()
            let hits = tokens.reduce(0) { $0 + (lower.contains($1) ? 1 : 0) }
            return (item, hits)
        }.sorted { lhs, rhs in
            if lhs.1 != rhs.1 { return lhs.1 > rhs.1 }
            return lhs.0.createdAt > rhs.0.createdAt
        }
        return Array(scored.prefix(limit).map(\.0))
    }

    public func saveConversation(_ conv: StoredConversation) async throws {
        var all = try await loadConversations(userId: conv.userId)
        all.removeAll { $0.id == conv.id }
        all.insert(conv, at: 0)
        let url = try userDir(for: conv.userId).appendingPathComponent("conversations.json")
        let data = try encoder.encode(all)
        try data.write(to: url, options: .atomic)
    }

    public func loadConversations(userId: String) async throws -> [StoredConversation] {
        let url = try userDir(for: userId).appendingPathComponent("conversations.json")
        guard FileManager.default.fileExists(atPath: url.path) else { return [] }
        let data = try Data(contentsOf: url)
        return try decoder.decode([StoredConversation].self, from: data)
    }

    public func savePreferences(_ prefs: UserRuntimePreferences, userId: String) async throws {
        let url = try userDir(for: userId).appendingPathComponent("preferences.json")
        let data = try encoder.encode(prefs)
        try data.write(to: url, options: .atomic)
    }

    public func loadPreferences(userId: String) async throws -> UserRuntimePreferences {
        let url = try userDir(for: userId).appendingPathComponent("preferences.json")
        guard FileManager.default.fileExists(atPath: url.path) else {
            return UserRuntimePreferences()
        }
        let data = try Data(contentsOf: url)
        return try decoder.decode(UserRuntimePreferences.self, from: data)
    }

    /// Permanently deletes all local memories, conversations, and preferences for `userId` only.
    public func deleteAllUserData(userId: String) async throws -> LocalDataDeletionReport {
        let safe = try sanitizeUserId(userId)
        let dir = baseDirectory
            .appendingPathComponent("users", isDirectory: true)
            .appendingPathComponent(safe, isDirectory: true)

        guard FileManager.default.fileExists(atPath: dir.path) else {
            return LocalDataDeletionReport(
                userId: userId,
                deletedMemoriesFile: false,
                deletedConversationsFile: false,
                deletedPreferencesFile: false,
                deletedUserDirectory: false,
                errors: []
            )
        }

        var errors: [String] = []
        func removeFile(_ name: String) -> Bool {
            let fileURL = dir.appendingPathComponent(name)
            guard FileManager.default.fileExists(atPath: fileURL.path) else { return false }
            do {
                try FileManager.default.removeItem(at: fileURL)
                return true
            } catch {
                errors.append("Failed to remove \(name): \(error.localizedDescription)")
                return false
            }
        }

        let delMem = removeFile("memories.json")
        let delConv = removeFile("conversations.json")
        let delPref = removeFile("preferences.json")

        var delDir = false
        if errors.isEmpty {
            do {
                try FileManager.default.removeItem(at: dir)
                delDir = true
            } catch {
                errors.append("Failed to remove user directory: \(error.localizedDescription)")
            }
        }

        return LocalDataDeletionReport(
            userId: userId,
            deletedMemoriesFile: delMem,
            deletedConversationsFile: delConv,
            deletedPreferencesFile: delPref,
            deletedUserDirectory: delDir,
            errors: errors
        )
    }
}
