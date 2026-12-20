import Foundation
#if canImport(Security)
import Security
#endif

public enum AdeetProviderError: Error, LocalizedError, Sendable, Equatable {
    case userAPIKeyRequired(String)
    case maskedKeyRejected(AIProviderKind)
    case emptyAPIKey(AIProviderKind)
    case keychainFailure(Int32)
    case offline(provider: AIProviderKind)
    case rateLimited(provider: AIProviderKind, retryAfterSeconds: Int?)
    case timeout(provider: AIProviderKind)
    case upstreamFailure(provider: AIProviderKind, statusCode: Int, message: String)
    case allProvidersFailed([String])
    case unauthorizedUserScope

    public var errorDescription: String? {
        switch self {
        case .userAPIKeyRequired(let msg):
            return msg
        case .maskedKeyRejected(let provider):
            return "Refusing masked API key for \(provider.displayName). Enter the full key."
        case .emptyAPIKey(let provider):
            return "\(provider.displayName) API key cannot be empty."
        case .keychainFailure(let status):
            return "Apple Keychain error (OSStatus \(status))."
        case .offline(let provider):
            return "\(provider.displayName) unreachable: device appears to be offline."
        case .rateLimited(let provider, _):
            return "\(provider.displayName) returned HTTP 429 (rate limited)."
        case .timeout(let provider):
            return "\(provider.displayName) request timed out."
        case .upstreamFailure(let provider, let status, let message):
            return "\(provider.displayName) error (\(status)): \(message)"
        case .allProvidersFailed(let reasons):
            return "All configured providers failed: \(reasons.joined(separator: " | "))"
        case .unauthorizedUserScope:
            return "Missing authenticated user scope for API key vault access."
        }
    }
}

public protocol KeyVaultStore: Sendable {
    func setKey(_ rawKey: String, for provider: AIProviderKind, userId: String) async throws
    func getKey(for provider: AIProviderKind, userId: String) async throws -> String?
    func deleteKey(for provider: AIProviderKind, userId: String) async throws -> Bool
    func deleteAllKeys(userId: String) async throws
    func safeSummary(userId: String) async throws -> UserKeySummary
}

public struct UserKeySummary: Sendable, Codable, Equatable {
    public let userId: String
    public let configuredProviders: [AIProviderKind: Bool]
    public let maskedKeys: [AIProviderKind: String]
    public let configuredCount: Int

    public init(
        userId: String,
        configuredProviders: [AIProviderKind: Bool],
        maskedKeys: [AIProviderKind: String]
    ) {
        self.userId = userId
        self.configuredProviders = configuredProviders
        self.maskedKeys = maskedKeys
        self.configuredCount = configuredProviders.values.filter { $0 }.count
    }
}

public enum APIKeyMasker {
    public static func mask(_ rawKey: String) -> String {
        let trimmed = rawKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.count > 8 else {
            return trimmed.isEmpty ? "" : "••••"
        }
        let prefix = trimmed.prefix(4)
        let suffix = trimmed.suffix(4)
        return "\(prefix)...\(suffix)"
    }

    public static func validateInput(_ rawKey: String, for provider: AIProviderKind) throws -> String {
        let trimmed = rawKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            throw AdeetProviderError.emptyAPIKey(provider)
        }
        if trimmed.contains("...") || trimmed.contains("••••") {
            throw AdeetProviderError.maskedKeyRejected(provider)
        }
        return trimmed
    }
}

public actor AppleKeychainVault: KeyVaultStore {
    private let service: String

    public init(service: String = AdeetPlatformIdentity.defaultVaultService) {
        self.service = service
    }

    private func accountKey(userId: String, provider: AIProviderKind) throws -> String {
        let cleanUid = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanUid.isEmpty else {
            throw AdeetProviderError.unauthorizedUserScope
        }
        return "\(cleanUid)::\(provider.rawValue)"
    }

    public func setKey(_ rawKey: String, for provider: AIProviderKind, userId: String) async throws {
        let cleanKey = try APIKeyMasker.validateInput(rawKey, for: provider)
        let account = try accountKey(userId: userId, provider: provider)
        guard let data = cleanKey.data(using: .utf8) else {
            throw AdeetProviderError.emptyAPIKey(provider)
        }
        #if canImport(Security)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
        let attributes: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        ]
        let updateStatus = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
        if updateStatus == errSecItemNotFound {
            var createQuery = query
            createQuery[kSecValueData as String] = data
            createQuery[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            let addStatus = SecItemAdd(createQuery as CFDictionary, nil)
            guard addStatus == errSecSuccess else {
                throw AdeetProviderError.keychainFailure(addStatus)
            }
        } else if updateStatus != errSecSuccess {
            throw AdeetProviderError.keychainFailure(updateStatus)
        }
        #endif
    }

    public func getKey(for provider: AIProviderKind, userId: String) async throws -> String? {
        let account = try accountKey(userId: userId, provider: provider)
        #if canImport(Security)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        if status == errSecItemNotFound {
            return nil
        }
        guard status == errSecSuccess, let data = item as? Data, let decoded = String(data: data, encoding: .utf8) else {
            throw AdeetProviderError.keychainFailure(status)
        }
        return decoded
        #else
        _ = account
        return nil
        #endif
    }

    public func deleteKey(for provider: AIProviderKind, userId: String) async throws -> Bool {
        let account = try accountKey(userId: userId, provider: provider)
        #if canImport(Security)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
        let status = SecItemDelete(query as CFDictionary)
        if status == errSecItemNotFound { return false }
        guard status == errSecSuccess else {
            throw AdeetProviderError.keychainFailure(status)
        }
        return true
        #else
        _ = account
        return false
        #endif
    }

    public func deleteAllKeys(userId: String) async throws {
        for provider in AIProviderKind.allCases {
            _ = try await deleteKey(for: provider, userId: userId)
        }
    }

    public func safeSummary(userId: String) async throws -> UserKeySummary {
        var configured: [AIProviderKind: Bool] = [:]
        var masked: [AIProviderKind: String] = [:]
        for provider in AIProviderKind.allCases {
            if let key = try await getKey(for: provider, userId: userId), !key.isEmpty {
                configured[provider] = true
                masked[provider] = APIKeyMasker.mask(key)
            } else {
                configured[provider] = false
                masked[provider] = ""
            }
        }
        return UserKeySummary(userId: userId, configuredProviders: configured, maskedKeys: masked)
    }
}

public actor InMemoryKeyVault: KeyVaultStore {
    private var storage: [String: [AIProviderKind: String]] = [:]

    public init() {}

    public func setKey(_ rawKey: String, for provider: AIProviderKind, userId: String) async throws {
        let cleanUid = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanUid.isEmpty else { throw AdeetProviderError.unauthorizedUserScope }
        let cleanKey = try APIKeyMasker.validateInput(rawKey, for: provider)
        var userBucket = storage[cleanUid] ?? [:]
        userBucket[provider] = cleanKey
        storage[cleanUid] = userBucket
    }

    public func getKey(for provider: AIProviderKind, userId: String) async throws -> String? {
        let cleanUid = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanUid.isEmpty else { throw AdeetProviderError.unauthorizedUserScope }
        return storage[cleanUid]?[provider]
    }

    public func deleteKey(for provider: AIProviderKind, userId: String) async throws -> Bool {
        let cleanUid = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanUid.isEmpty else { throw AdeetProviderError.unauthorizedUserScope }
        return storage[cleanUid]?.removeValue(forKey: provider) != nil
    }

    public func deleteAllKeys(userId: String) async throws {
        let cleanUid = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanUid.isEmpty else { throw AdeetProviderError.unauthorizedUserScope }
        storage.removeValue(forKey: cleanUid)
    }

    public func safeSummary(userId: String) async throws -> UserKeySummary {
        let cleanUid = userId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanUid.isEmpty else { throw AdeetProviderError.unauthorizedUserScope }
        var configured: [AIProviderKind: Bool] = [:]
        var masked: [AIProviderKind: String] = [:]
        let bucket = storage[cleanUid] ?? [:]
        for provider in AIProviderKind.allCases {
            if let val = bucket[provider], !val.isEmpty {
                configured[provider] = true
                masked[provider] = APIKeyMasker.mask(val)
            } else {
                configured[provider] = false
                masked[provider] = ""
            }
        }
        return UserKeySummary(userId: cleanUid, configuredProviders: configured, maskedKeys: masked)
    }
}
