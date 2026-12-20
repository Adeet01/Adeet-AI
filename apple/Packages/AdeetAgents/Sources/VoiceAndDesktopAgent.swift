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

public struct SpeechCaptureEvent: Sendable, Equatable {
    public let transcript: String
    public let isFinal: Bool

    public init(transcript: String, isFinal: Bool) {
        self.transcript = transcript
        self.isFinal = isFinal
    }
}

public enum SpeechCaptureError: Error, LocalizedError, Sendable, Equatable {
    case recognizerUnavailable
    case audioInputUnavailable
    case audioSessionFailed(String)
    case captureStartFailed(String)
    case interrupted

    public var errorDescription: String? {
        switch self {
        case .recognizerUnavailable:
            return "Speech recognition service is currently unavailable on this device."
        case .audioInputUnavailable:
            return "No active microphone audio input hardware is available."
        case .audioSessionFailed(let detail):
            return "Audio session setup failed: \(detail)"
        case .captureStartFailed(let detail):
            return "Unable to start microphone capture: \(detail)"
        case .interrupted:
            return "Voice capture was interrupted by the system audio session."
        }
    }
}

@MainActor
public protocol SpeechCaptureBackend: AnyObject {
    func startCapture(
        onTranscript: @escaping @MainActor @Sendable (SpeechCaptureEvent) -> Void,
        onFailure: @escaping @MainActor @Sendable (String) -> Void
    ) throws
    func stopCapture()
}

#if canImport(Speech) && canImport(AVFoundation)
private final class AudioBufferRequestBox: @unchecked Sendable {
    let request: SFSpeechAudioBufferRecognitionRequest
    init(_ request: SFSpeechAudioBufferRecognitionRequest) {
        self.request = request
    }
}
#endif

@MainActor
public final class AppleLiveSpeechCaptureBackend: SpeechCaptureBackend {
    #if canImport(AVFoundation) && canImport(Speech)
    private var audioEngine: AVAudioEngine?
    private var recognitionRequest: SFSpeechAudioBufferRecognitionRequest?
    private var recognitionTask: SFSpeechRecognitionTask?
    private var tapInstalled = false
    private var interruptionObserver: NSObjectProtocol?
    #endif

    public init() {}

    public func startCapture(
        onTranscript: @escaping @MainActor @Sendable (SpeechCaptureEvent) -> Void,
        onFailure: @escaping @MainActor @Sendable (String) -> Void
    ) throws {
        stopCapture()

        #if canImport(AVFoundation) && canImport(Speech)
        guard let recognizer = SFSpeechRecognizer(locale: Locale.current) ?? SFSpeechRecognizer(locale: Locale(identifier: "en-US")),
              recognizer.isAvailable else {
            throw SpeechCaptureError.recognizerUnavailable
        }

        #if os(iOS)
        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.playAndRecord, mode: .measurement, options: [.duckOthers, .allowBluetooth])
            try session.setActive(true, options: .notifyOthersOnDeactivation)
        } catch {
            throw SpeechCaptureError.audioSessionFailed(error.localizedDescription)
        }

        interruptionObserver = NotificationCenter.default.addObserver(
            forName: AVAudioSession.interruptionNotification,
            object: AVAudioSession.sharedInstance(),
            queue: .main
        ) { [weak self] note in
            let rawType = (note.userInfo?[AVAudioSessionInterruptionTypeKey] as? NSNumber)?.uintValue
            guard rawType == AVAudioSession.InterruptionType.began.rawValue else { return }
            Task { @MainActor [weak self] in
                self?.stopCapture()
                onFailure(SpeechCaptureError.interrupted.localizedDescription)
            }
        }
        #endif

        let engine = AVAudioEngine()
        let inputNode = engine.inputNode
        let format = inputNode.outputFormat(forBus: 0)
        guard format.channelCount > 0, format.sampleRate > 0 else {
            stopCapture()
            throw SpeechCaptureError.audioInputUnavailable
        }

        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        let requestBox = AudioBufferRequestBox(request)

        inputNode.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
            requestBox.request.append(buffer)
        }
        self.tapInstalled = true
        self.audioEngine = engine
        self.recognitionRequest = request

        self.recognitionTask = recognizer.recognitionTask(with: request) { [weak self] result, error in
            let text = result?.bestTranscription.formattedString ?? ""
            let isFinal = result?.isFinal ?? false
            let errMessage = error?.localizedDescription
            Task { @MainActor [weak self] in
                guard let self else { return }
                if !text.isEmpty {
                    onTranscript(SpeechCaptureEvent(transcript: text, isFinal: isFinal))
                }
                if let errMessage, self.audioEngine != nil {
                    self.stopCapture()
                    onFailure(errMessage)
                }
            }
        }

        engine.prepare()
        do {
            try engine.start()
        } catch {
            stopCapture()
            throw SpeechCaptureError.captureStartFailed(error.localizedDescription)
        }
        #else
        throw SpeechCaptureError.recognizerUnavailable
        #endif
    }

    public func stopCapture() {
        #if canImport(AVFoundation) && canImport(Speech)
        if let observer = interruptionObserver {
            NotificationCenter.default.removeObserver(observer)
            interruptionObserver = nil
        }
        if let engine = audioEngine {
            if tapInstalled {
                engine.inputNode.removeTap(onBus: 0)
                tapInstalled = false
            }
            if engine.isRunning {
                engine.stop()
            }
        }
        recognitionRequest?.endAudio()
        recognitionTask?.cancel()
        recognitionTask = nil
        recognitionRequest = nil
        audioEngine = nil
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        #endif
        #endif
    }
}

@MainActor
public final class VoiceController: NSObject, ObservableObject {
    @Published public private(set) var isSpeaking: Bool = false
    @Published public private(set) var isListening: Bool = false
    @Published public private(set) var playbackState: VoicePlaybackState = .idle
    @Published public private(set) var permissions: VoicePermissionsSnapshot
    @Published public private(set) var lastVoiceError: String?
    @Published public private(set) var recognizedTranscript: String = ""
    @Published public private(set) var isSpeechInputFinal: Bool = false

    private let permissionChecker: VoicePermissionChecking
    private let speechCapture: SpeechCaptureBackend
    #if canImport(AVFoundation)
    private let synthesizer = AVSpeechSynthesizer()
    #endif

    public init(
        permissionChecker: VoicePermissionChecking = SystemVoicePermissionChecker(),
        speechCapture: SpeechCaptureBackend? = nil
    ) {
        self.permissionChecker = permissionChecker
        self.speechCapture = speechCapture ?? AppleLiveSpeechCaptureBackend()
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
        } else {
            lastVoiceError = "Voice permissions were not granted."
        }
        return false
    }

    public func startListening(onFinalTranscript: (@MainActor @Sendable (String) -> Void)? = nil) async -> Bool {
        stopSpeaking()
        speechCapture.stopCapture()
        isListening = false
        recognizedTranscript = ""
        isSpeechInputFinal = false

        refreshPermissions()
        if !permissions.isReadyForVoiceInput {
            let granted = await requestMicrophoneAndSpeechAccess()
            guard granted else {
                isListening = false
                return false
            }
        }

        lastVoiceError = nil
        do {
            try speechCapture.startCapture(
                onTranscript: { [weak self] event in
                    guard let self else { return }
                    self.recognizedTranscript = event.transcript
                    self.isSpeechInputFinal = event.isFinal
                    if event.isFinal {
                        let clean = event.transcript.trimmingCharacters(in: .whitespacesAndNewlines)
                        self.stopListening()
                        if !clean.isEmpty {
                            onFinalTranscript?(clean)
                        }
                    }
                },
                onFailure: { [weak self] errMsg in
                    guard let self else { return }
                    self.stopListening()
                    self.lastVoiceError = errMsg
                }
            )
            isListening = true
            return true
        } catch {
            speechCapture.stopCapture()
            isListening = false
            lastVoiceError = error.localizedDescription
            return false
        }
    }

    public func stopListening() {
        speechCapture.stopCapture()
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

public struct MacDesktopControlCapabilities: Sendable, Equatable {
    public let isAppSandboxed: Bool
    public let supportsExternalAppLaunch: Bool
    public let supportsAppleEventsAutomation: Bool
    public let distributionSummary: String

    public init(isAppSandboxed: Bool) {
        self.isAppSandboxed = isAppSandboxed
        #if os(macOS)
        self.supportsExternalAppLaunch = !isAppSandboxed
        self.supportsAppleEventsAutomation = !isAppSandboxed
        if isAppSandboxed {
            self.distributionSummary = "Mac App Store Sandbox active: launching arbitrary third-party /Applications/*.app bundles and cross-app Apple Events are blocked by Apple Sandbox. Full Desktop Control requires the Developer ID build (AdeetMacDeveloperID.entitlements)."
        } else {
            self.distributionSummary = "Developer ID / Unsandboxed build: user-approved app launches and Apple Events are supported once Automation permissions are granted."
        }
        #else
        self.supportsExternalAppLaunch = false
        self.supportsAppleEventsAutomation = false
        self.distributionSummary = "iOS / iPadOS sandbox does not permit arbitrary desktop application control."
        #endif
    }

    public static func current() -> MacDesktopControlCapabilities {
        let sandboxed = ProcessInfo.processInfo.environment["APP_SANDBOX_CONTAINER_ID"] != nil
        return MacDesktopControlCapabilities(isAppSandboxed: sandboxed)
    }
}

@MainActor
public final class MacDesktopController {
    public var desktopControlEnabled: Bool
    public let capabilities: MacDesktopControlCapabilities

    public init(
        desktopControlEnabled: Bool = false,
        capabilities: MacDesktopControlCapabilities = MacDesktopControlCapabilities.current()
    ) {
        self.desktopControlEnabled = desktopControlEnabled
        self.capabilities = capabilities
    }

    public func openApplication(named appName: String, approved: Bool) throws {
        guard desktopControlEnabled && approved else {
            throw DesktopControlError.permissionRequired
        }
        guard capabilities.supportsExternalAppLaunch else {
            throw DesktopControlError.unsupportedOnPlatform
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
