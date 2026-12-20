import Foundation
import Combine
#if canImport(AVFoundation)
import AVFoundation
#endif
#if os(macOS) && canImport(AppKit)
import AppKit
#endif

@MainActor
public final class VoiceController: ObservableObject {
    @Published public private(set) var isSpeaking: Bool = false
    @Published public private(set) var isListening: Bool = false

    #if canImport(AVFoundation)
    private let synthesizer = AVSpeechSynthesizer()
    #endif

    public init() {}

    public func speak(_ text: String) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        #if canImport(AVFoundation)
        if synthesizer.isSpeaking {
            synthesizer.stopSpeaking(at: .immediate)
        }
        let utterance = AVSpeechUtterance(string: trimmed)
        utterance.rate = AVSpeechUtteranceDefaultSpeechRate
        synthesizer.speak(utterance)
        isSpeaking = true
        #endif
    }

    public func stopSpeaking() {
        #if canImport(AVFoundation)
        synthesizer.stopSpeaking(at: .immediate)
        #endif
        isSpeaking = false
    }
}

public struct DesktopActionApproval: Identifiable, Sendable {
    public let id: UUID
    public let description: String
    public let bundleIdentifier: String?
    public let createdAt: Date

    public init(id: UUID = UUID(), description: String, bundleIdentifier: String? = nil, createdAt: Date = Date()) {
        self.id = id
        self.description = description
        self.bundleIdentifier = bundleIdentifier
        self.createdAt = createdAt
    }
}

public enum DesktopControlError: Error, LocalizedError, Sendable {
    case permissionRequired
    case unsupportedOnPlatform
    case launchFailed(String)

    public var errorDescription: String? {
        switch self {
        case .permissionRequired:
            return "Explicit user approval and Desktop Control opt-in are required before launching applications."
        case .unsupportedOnPlatform:
            return "Desktop window/process automation is macOS-only and disabled inside the iOS sandbox."
        case .launchFailed(let target):
            return "Unable to open application: \(target)."
        }
    }
}

@MainActor
public final class MacDesktopController {
    public var desktopControlEnabled: Bool

    public init(desktopControlEnabled: Bool = false) {
        self.desktopControlEnabled = desktopControlEnabled
    }

    public func openApplication(named appName: String, approved: Bool) throws {
        guard desktopControlEnabled && approved else {
            throw DesktopControlError.permissionRequired
        }
        #if os(macOS) && canImport(AppKit)
        let workspace = NSWorkspace.shared
        let safeName = appName.trimmingCharacters(in: .whitespacesAndNewlines)
        let candidateURL = URL(fileURLWithPath: "/Applications/\(safeName).app")
        let systemURL = URL(fileURLWithPath: "/System/Applications/\(safeName).app")
        let targetURL = FileManager.default.fileExists(atPath: candidateURL.path) ? candidateURL : systemURL
        guard FileManager.default.fileExists(atPath: targetURL.path) else {
            throw DesktopControlError.launchFailed(safeName)
        }
        workspace.openApplication(at: targetURL, configuration: NSWorkspace.OpenConfiguration()) { _, _ in }
        #else
        throw DesktopControlError.unsupportedOnPlatform
        #endif
    }
}
