import Foundation
import Combine
#if canImport(AVFoundation)
@preconcurrency import AVFoundation
#endif
#if canImport(Speech)
import Speech
#endif
#if os(macOS) && canImport(AppKit)
import AppKit
#endif

public enum VoicePlaybackState: String, Sendable, Equatable {
    case idle
    case speaking
    case paused
}

public enum PermissionAuthorizationState: String, Sendable, Equatable {
    case undetermined
    case granted
    case denied
    case restricted

    public var displayLabel: String {
        switch self {
        case .undetermined: return "Not Requested"
        case .granted: return "Granted"
        case .denied: return "Denied"
        case .restricted: return "Restricted"
        }
    }
}

public struct VoicePermissionsSnapshot: Sendable, Equatable {
    public let microphone: PermissionAuthorizationState
    public let speechRecognition: PermissionAuthorizationState

    public init(
        microphone: PermissionAuthorizationState,
        speechRecognition: PermissionAuthorizationState
    ) {
        self.microphone = microphone
        self.speechRecognition = speechRecognition
    }

    public var isReadyForVoiceInput: Bool {
        microphone == .granted && speechRecognition == .granted
    }
}

public protocol VoicePermissionChecking: Sendable {
    func currentSnapshot() -> VoicePermissionsSnapshot
    func requestVoiceAccess() async -> VoicePermissionsSnapshot
}

public struct SystemVoicePermissionChecker: VoicePermissionChecking {
    public init() {}

    public func currentSnapshot() -> VoicePermissionsSnapshot {
        VoicePermissionsSnapshot(
            microphone: currentMicStatus(),
            speechRecognition: currentSpeechStatus()
        )
    }

    public func requestVoiceAccess() async -> VoicePermissionsSnapshot {
        #if canImport(AVFoundation)
        let micGranted = await withCheckedContinuation { continuation in
            AVCaptureDevice.requestAccess(for: .audio) { granted in
                continuation.resume(returning: granted)
            }
        }
        #else
        let micGranted = false
        #endif

        #if canImport(Speech)
        let speechStatus = await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { status in
                continuation.resume(returning: status)
            }
        }
        let mappedSpeech = mapSpeechStatus(speechStatus)
        #else
        let mappedSpeech: PermissionAuthorizationState = .restricted
        #endif

        return VoicePermissionsSnapshot(
            microphone: micGranted ? .granted : currentMicStatus(),
            speechRecognition: mappedSpeech
        )
    }

    private func currentMicStatus() -> PermissionAuthorizationState {
        #if canImport(AVFoundation)
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return .granted
        case .denied: return .denied
        case .restricted: return .restricted
        case .notDetermined: return .undetermined
        @unknown default: return .undetermined
        }
        #else
        return .restricted
        #endif
    }

    private func currentSpeechStatus() -> PermissionAuthorizationState {
        #if canImport(Speech)
        return mapSpeechStatus(SFSpeechRecognizer.authorizationStatus())
        #else
        return .restricted
        #endif
    }

    #if canImport(Speech)
    private func mapSpeechStatus(_ status: SFSpeechRecognizerAuthorizationStatus) -> PermissionAuthorizationState {
        switch status {
        case .authorized: return .granted
        case .denied: return .denied
        case .restricted: return .restricted
        case .notDetermined: return .undetermined
        @unknown default: return .undetermined
        }
    }
    #endif
}

@MainActor
public final class VoiceController: NSObject, ObservableObject {
    @Published public private(set) var isSpeaking: Bool = false
    @Published public private(set) var isListening: Bool = false
    @Published public private(set) var playbackState: VoicePlaybackState = .idle
    @Published public private(set) var permissions: VoicePermissionsSnapshot
    @Published public private(set) var lastVoiceError: String?

    private let permissionChecker: VoicePermissionChecking
    #if canImport(AVFoundation)
    private let synthesizer = AVSpeechSynthesizer()
    #endif

    public init(permissionChecker: VoicePermissionChecking = SystemVoicePermissionChecker()) {
        self.permissionChecker = permissionChecker
        self.permissions = permissionChecker.currentSnapshot()
        super.init()
        #if canImport(AVFoundation)
        self.synthesizer.delegate = self
        #endif
    }

    public func refreshPermissions() {
        permissions = permissionChecker.currentSnapshot()
    }

    public func requestMicrophoneAndSpeechAccess() async -> Bool {
        let updated = await permissionChecker.requestVoiceAccess()
        permissions = updated
        if updated.isReadyForVoiceInput {
            lastVoiceError = nil
            return true
        }
        if updated.microphone == .denied || updated.speechRecognition == .denied {
            lastVoiceError = "Microphone or Speech Recognition permission is denied. Enable access in System Settings."
        } else if updated.microphone == .restricted || updated.speechRecognition == .restricted {
            lastVoiceError = "Voice input is restricted on this device."
        }
        return false
    }

    public func startListening() async -> Bool {
        refreshPermissions()
        if !permissions.isReadyForVoiceInput {
            let granted = await requestMicrophoneAndSpeechAccess()
            guard granted else {
                isListening = false
                return false
            }
        }
        lastVoiceError = nil
        isListening = true
        return true
    }

    public func stopListening() {
        isListening = false
    }

    public func speak(_ text: String) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        lastVoiceError = nil
        #if os(iOS) && canImport(AVFoundation)
        let audioSession = AVAudioSession.sharedInstance()
        try? audioSession.setCategory(.playback, mode: .spokenAudio, options: [.duckOthers])
        try? audioSession.setActive(true, options: [])
        #endif
        #if canImport(AVFoundation)
        if synthesizer.isSpeaking {
            synthesizer.stopSpeaking(at: .immediate)
        }
        let utterance = AVSpeechUtterance(string: trimmed)
        utterance.rate = AVSpeechUtteranceDefaultSpeechRate
        synthesizer.speak(utterance)
        playbackState = .speaking
        isSpeaking = true
        #endif
    }

    public func pauseSpeaking() {
        #if canImport(AVFoundation)
        if synthesizer.isSpeaking && !synthesizer.isPaused {
            _ = synthesizer.pauseSpeaking(at: .word)
            playbackState = .paused
            isSpeaking = false
        }
        #endif
    }

    public func resumeSpeaking() {
        #if canImport(AVFoundation)
        if synthesizer.isPaused {
            _ = synthesizer.continueSpeaking()
            playbackState = .speaking
            isSpeaking = true
        }
        #endif
    }

    public func stopSpeaking() {
        #if canImport(AVFoundation)
        synthesizer.stopSpeaking(at: .immediate)
        #endif
        playbackState = .idle
        isSpeaking = false
    }
}

#if canImport(AVFoundation)
extension VoiceController: AVSpeechSynthesizerDelegate {
    public nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor [weak self] in
            self?.playbackState = .idle
            self?.isSpeaking = false
        }
    }

    public nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        Task { @MainActor [weak self] in
            self?.playbackState = .idle
            self?.isSpeaking = false
        }
    }
}
#endif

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
