import SwiftUI
import AdeetFoundation
import AdeetAIProviders
import AdeetAgents

@main
struct AdeetMacApp: App {
    @StateObject private var session = AdeetAssistantSession()

    var body: some Scene {
        WindowGroup("Adeet AI") {
            MacContentView(session: session)
                .frame(minWidth: 820, minHeight: 560)
                .task {
                    await session.refreshKeySummary()
                    await session.loadPersistedSession()
                }
        }

        Settings {
            MacSettingsView(session: session)
                .frame(width: 560, height: 500)
        }

        MenuBarExtra("Adeet AI", systemImage: "sparkles") {
            MacFloatingBarView(session: session)
                .frame(width: 360)
                .padding()
        }
        .menuBarExtraStyle(.window)
    }
}

struct MacContentView: View {
    @ObservedObject var session: AdeetAssistantSession
    @State private var draft = ""

    var body: some View {
        NavigationSplitView {
            List {
                Section("Personality Modes") {
                    ForEach(PersonalityMode.allCases) { mode in
                        Button {
                            session.selectedDot = nil
                            session.selectedMode = mode
                            Task { await session.savePreferences() }
                        } label: {
                            HStack {
                                Text(mode.rawValue)
                                Spacer()
                                if session.selectedMode == mode && session.selectedDot == nil {
                                    Image(systemName: "checkmark")
                                }
                            }
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("mac-mode-\(mode.rawValue)")
                    }
                }
                Section("Adeet Dots") {
                    ForEach(AdeetDot.defaultDots) { dot in
                        Button {
                            session.selectedDot = dot
                        } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(dot.name).fontWeight(.medium)
                                Text(dot.role).font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("mac-dot-\(dot.name)")
                    }
                }
            }
            .navigationTitle("Adeet AI")
        } detail: {
            VStack(spacing: 0) {
                HStack {
                    Text(session.selectedDot?.name ?? session.selectedMode.rawValue)
                        .font(.headline)
                        .accessibilityIdentifier("mac-active-mode-title")
                    Spacer()
                    Text(session.lastProviderStatus)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("mac-provider-status")
                    if session.isSpeaking {
                        Button("Stop Voice") {
                            session.stopSpeaking()
                        }
                        .buttonStyle(.bordered)
                        .accessibilityLabel("Stop speaking")
                        .accessibilityIdentifier("mac-stop-voice-btn")
                    }
                    Toggle("Desktop Control", isOn: $session.desktopControlEnabled)
                        .toggleStyle(.switch)
                        .accessibilityLabel("Desktop Control opt-in")
                        .accessibilityIdentifier("mac-desktop-control-toggle")
                        .disabled(!session.desktopCapabilities.supportsExternalAppLaunch)
                        .onChange(of: session.desktopControlEnabled) { _, _ in
                            Task { await session.savePreferences() }
                        }
                }
                .padding(.horizontal)
                .padding(.vertical, 10)

                if !session.desktopCapabilities.supportsExternalAppLaunch {
                    Text(session.desktopCapabilities.distributionSummary)
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .padding(.horizontal)
                        .padding(.bottom, 6)
                        .accessibilityIdentifier("mac-sandbox-notice")
                }

                Divider()

                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        if session.messages.isEmpty {
                            ContentUnavailableView(
                                "Adeet AI",
                                systemImage: "sparkles",
                                description: Text("Standalone macOS assistant using your Keychain keys (Gemini → Groq → OpenAI).")
                            )
                            .padding(.top, 48)
                        }
                        ForEach(session.messages) { msg in
                            HStack {
                                if msg.role == .user { Spacer() }
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(msg.content)
                                        .textSelection(.enabled)
                                    if let p = msg.providerUsed {
                                        Text("\(p.displayName) · \(msg.modelUsed ?? "")")
                                            .font(.caption2)
                                            .foregroundStyle(.secondary)
                                    }
                                }
                                .padding(12)
                                .background(msg.role == .user ? Color.accentColor.opacity(0.16) : Color.secondary.opacity(0.12))
                                .clipShape(RoundedRectangle(cornerRadius: 12))
                                if msg.role != .user { Spacer() }
                            }
                        }
                        if let err = session.lastError {
                            HStack(alignment: .top, spacing: 8) {
                                Image(systemName: "exclamationmark.triangle.fill")
                                    .foregroundStyle(.red)
                                    .accessibilityHidden(true)
                                Text(err)
                                    .font(.callout)
                                    .foregroundStyle(.red)
                                    .accessibilityIdentifier("mac-error-banner")
                                Spacer()
                                Button("Dismiss") {
                                    session.clearError()
                                }
                                .buttonStyle(.borderless)
                                .accessibilityLabel("Dismiss error")
                            }
                            .padding(10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Color.red.opacity(0.08))
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        }
                    }
                    .padding()
                }

                Divider()

                if session.isListening {
                    HStack(spacing: 8) {
                        Image(systemName: "waveform")
                            .foregroundStyle(.red)
                        Text(session.liveTranscript.isEmpty ? "Listening via microphone…" : session.liveTranscript)
                            .font(.caption)
                            .lineLimit(2)
                        Spacer()
                        Button("Stop") {
                            session.stopVoiceListening()
                        }
                        .font(.caption)
                    }
                    .padding(.horizontal)
                    .padding(.top, 8)
                }

                HStack(spacing: 10) {
                    TextField("Ask Adeet anything…", text: $draft, axis: .vertical)
                        .lineLimit(1...4)
                        .textFieldStyle(.roundedBorder)
                        .accessibilityLabel("Message input")
                        .accessibilityIdentifier("mac-chat-input")
                        .onSubmit {
                            let text = draft
                            draft = ""
                            Task { await session.sendMessage(text) }
                        }

                    Button {
                        Task { await session.toggleVoiceListening() }
                    } label: {
                        Image(systemName: session.isListening ? "mic.fill" : "mic")
                            .foregroundStyle(session.isListening ? .red : .primary)
                    }
                    .buttonStyle(.bordered)
                    .accessibilityLabel(session.isListening ? "Stop voice input" : "Start voice input")
                    .accessibilityIdentifier("mac-mic-btn")

                    Button("Send") {
                        let text = draft
                        draft = ""
                        Task { await session.sendMessage(text) }
                    }
                    .buttonStyle(.borderedProminent)
                    .accessibilityLabel("Send message")
                    .accessibilityIdentifier("mac-send-btn")
                    .disabled(session.isGenerating || draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
                .padding()
            }
        }
    }
}

struct MacFloatingBarView: View {
    @ObservedObject var session: AdeetAssistantSession
    @State private var quickPrompt = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Adeet Quick Bar").font(.headline)
                Spacer()
                Text(session.lastProviderStatus).font(.caption2).foregroundStyle(.secondary)
            }
            TextField("Ask Adeet…", text: $quickPrompt)
                .textFieldStyle(.roundedBorder)
                .accessibilityLabel("Quick bar prompt")
                .accessibilityIdentifier("mac-quickbar-input")
                .onSubmit {
                    let q = quickPrompt
                    quickPrompt = ""
                    Task { await session.sendMessage(q) }
                }
            if let last = session.messages.last(where: { $0.role == .assistant }) {
                Text(last.content)
                    .font(.caption)
                    .lineLimit(5)
            }
            if let err = session.lastError {
                Text(err).font(.caption).foregroundStyle(.red)
            }
        }
    }
}

struct MacSettingsView: View {
    @ObservedObject var session: AdeetAssistantSession
    @State private var geminiInput = ""
    @State private var groqInput = ""
    @State private var openaiInput = ""
    @State private var accountInput = ""
    @State private var statusMessage = ""
    @State private var confirmDeleteLocalData = false

    var body: some View {
        Form {
            Section("Local Account Isolation") {
                HStack {
                    Text("Active User: \(session.account.displayName) (\(session.account.userId.nonEmpty ?? "signed out"))")
                        .font(.caption)
                    Spacer()
                    if session.account.isSignedIn {
                        Button("Sign Out") {
                            session.signOut()
                            statusMessage = "Signed out of local session."
                        }
                        .accessibilityIdentifier("mac-signout-btn")
                    }
                }
                HStack {
                    TextField("Switch User ID", text: $accountInput)
                        .accessibilityIdentifier("mac-switch-user-input")
                    Button("Switch") {
                        let uid = accountInput.trimmingCharacters(in: .whitespacesAndNewlines)
                        guard !uid.isEmpty else { return }
                        accountInput = ""
                        Task {
                            await session.signIn(userId: uid, displayName: uid)
                            statusMessage = "Switched isolated account to \(uid)."
                        }
                    }
                    .accessibilityIdentifier("mac-switch-user-btn")
                }
                if session.account.isSignedIn {
                    Button("Delete All Local Account Data…", role: .destructive) {
                        confirmDeleteLocalData = true
                    }
                    .accessibilityIdentifier("mac-delete-account-btn")
                    .confirmationDialog(
                        "Permanently delete local data for \(session.account.displayName)?",
                        isPresented: $confirmDeleteLocalData,
                        titleVisibility: .visible
                    ) {
                        Button("Delete Permanently", role: .destructive) {
                            Task {
                                statusMessage = ""
                                let rep = await session.deleteAccountData(confirmed: true)
                                if rep.fullyDeleted {
                                    statusMessage = "Deleted local memory, conversations, preferences, and Keychain keys for \(rep.userId)."
                                } else {
                                    statusMessage = ""
                                }
                            }
                        }
                        .accessibilityIdentifier("mac-confirm-delete-account-btn")
                        Button("Cancel", role: .cancel) {}
                    } message: {
                        Text("This permanently deletes this account's local memories, conversations, preferences, and Apple Keychain API keys on this Mac. Other local accounts are untouched.")
                    }
                }
            }

            Section("Standalone Provider Order & Voice") {
                Picker("Primary Order", selection: $session.providerConfig.preference) {
                    Text("Auto (Gemini → Groq → OpenAI)").tag(ProviderPreference.auto)
                    Text("Google Gemini").tag(ProviderPreference.gemini)
                    Text("Groq").tag(ProviderPreference.groq)
                    Text("OpenAI").tag(ProviderPreference.openai)
                }
                .onChange(of: session.providerConfig.preference) { _, _ in
                    Task { await session.savePreferences() }
                }

                Toggle("Voice Responses (AVSpeechSynthesizer)", isOn: $session.voiceOutputEnabled)
                    .onChange(of: session.voiceOutputEnabled) { _, _ in
                        Task { await session.savePreferences() }
                    }

                HStack {
                    Text("Mic: \(session.voicePermissions.microphone.displayLabel) · Speech: \(session.voicePermissions.speechRecognition.displayLabel)")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Check Permissions") {
                        Task { _ = await session.requestVoiceAccess() }
                    }
                    .accessibilityIdentifier("mac-voice-perm-btn")
                }
            }

            Section("Keychain API Keys (\(AdeetPlatformIdentity.defaultVaultService))") {
                SecureField("Google Gemini Key (AIza...)", text: $geminiInput)
                    .accessibilityIdentifier("mac-gemini-key-field")
                HStack {
                    Button("Save Gemini") {
                        Task {
                            statusMessage = ""
                            let ok = await session.saveAPIKey(geminiInput, for: .gemini)
                            if ok { geminiInput = ""; statusMessage = "Gemini key stored in Keychain." }
                        }
                    }
                    .accessibilityIdentifier("mac-save-gemini-btn")
                    Button(session.testingProviders.contains(.gemini) ? "Testing…" : "Test") {
                        Task { _ = await session.testProviderConnection(.gemini) }
                    }
                    .disabled(session.testingProviders.contains(.gemini))
                    .accessibilityIdentifier("mac-test-gemini-btn")
                    Button("Remove") {
                        Task {
                            await session.removeAPIKey(for: .gemini)
                            statusMessage = "Gemini key removed."
                        }
                    }
                    .accessibilityIdentifier("mac-remove-gemini-btn")
                    Spacer()
                    Text(session.keySummary?.maskedKeys[.gemini]?.nonEmpty ?? "Not set")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if let res = session.providerTestResults[.gemini] {
                    Text(res.statusMessage)
                        .font(.caption2)
                        .foregroundStyle(res.ok ? .green : .red)
                        .accessibilityIdentifier("mac-test-gemini-status")
                }

                SecureField("Groq Key (gsk_...)", text: $groqInput)
                    .accessibilityIdentifier("mac-groq-key-field")
                HStack {
                    Button("Save Groq") {
                        Task {
                            statusMessage = ""
                            let ok = await session.saveAPIKey(groqInput, for: .groq)
                            if ok { groqInput = ""; statusMessage = "Groq key stored in Keychain." }
                        }
                    }
                    Button(session.testingProviders.contains(.groq) ? "Testing…" : "Test") {
                        Task { _ = await session.testProviderConnection(.groq) }
                    }
                    .disabled(session.testingProviders.contains(.groq))
                    .accessibilityIdentifier("mac-test-groq-btn")
                    Button("Remove") {
                        Task {
                            await session.removeAPIKey(for: .groq)
                            statusMessage = "Groq key removed."
                        }
                    }
                    Spacer()
                    Text(session.keySummary?.maskedKeys[.groq]?.nonEmpty ?? "Not set")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if let res = session.providerTestResults[.groq] {
                    Text(res.statusMessage)
                        .font(.caption2)
                        .foregroundStyle(res.ok ? .green : .red)
                        .accessibilityIdentifier("mac-test-groq-status")
                }

                SecureField("OpenAI Key (sk-...)", text: $openaiInput)
                    .accessibilityIdentifier("mac-openai-key-field")
                HStack {
                    Button("Save OpenAI") {
                        Task {
                            statusMessage = ""
                            let ok = await session.saveAPIKey(openaiInput, for: .openai)
                            if ok { openaiInput = ""; statusMessage = "OpenAI key stored in Keychain." }
                        }
                    }
                    Button(session.testingProviders.contains(.openai) ? "Testing…" : "Test") {
                        Task { _ = await session.testProviderConnection(.openai) }
                    }
                    .disabled(session.testingProviders.contains(.openai))
                    .accessibilityIdentifier("mac-test-openai-btn")
                    Button("Remove") {
                        Task {
                            await session.removeAPIKey(for: .openai)
                            statusMessage = "OpenAI key removed."
                        }
                    }
                    Spacer()
                    Text(session.keySummary?.maskedKeys[.openai]?.nonEmpty ?? "Not set")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if let res = session.providerTestResults[.openai] {
                    Text(res.statusMessage)
                        .font(.caption2)
                        .foregroundStyle(res.ok ? .green : .red)
                        .accessibilityIdentifier("mac-test-openai-status")
                }
            }

            if !statusMessage.isEmpty {
                Text(statusMessage).font(.caption).foregroundStyle(.green)
            }
            if let err = session.lastError {
                Text(err).font(.caption).foregroundStyle(.red)
            }
        }
        .padding()
    }
}

private extension String {
    var nonEmpty: String? { isEmpty ? nil : self }
}
