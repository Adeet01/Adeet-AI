import SwiftUI
import AdeetFoundation
import AdeetAIProviders
import AdeetAgents

@main
struct AdeetiOSApp: App {
    @StateObject private var session = AdeetAssistantSession()

    var body: some Scene {
        WindowGroup {
            iOSContentView(session: session)
                .task {
                    await session.refreshKeySummary()
                    await session.loadPersistedSession()
                }
        }
    }
}

struct iOSContentView: View {
    @ObservedObject var session: AdeetAssistantSession

    var body: some View {
        TabView {
            iOSChatView(session: session)
                .tabItem {
                    Label("Chat", systemImage: "bubble.left.and.bubble.right")
                }

            NavigationStack {
                List {
                    Section("Modes") {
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
                                        Image(systemName: "checkmark").foregroundStyle(.tint)
                                    }
                                }
                            }
                            .accessibilityIdentifier("ios-mode-\(mode.rawValue)")
                        }
                    }
                    Section("Personal Agents (Dots)") {
                        ForEach(AdeetDot.defaultDots) { dot in
                            Button {
                                session.selectedDot = dot
                            } label: {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(dot.name).font(.headline)
                                    Text(dot.role).font(.subheadline).foregroundStyle(.secondary)
                                }
                            }
                            .accessibilityIdentifier("ios-dot-\(dot.name)")
                        }
                    }
                }
                .navigationTitle("Modes & Dots")
            }
            .tabItem {
                Label("Dots", systemImage: "sparkles")
            }

            iOSSettingsView(session: session)
                .tabItem {
                    Label("Settings", systemImage: "gearshape")
                }
        }
    }
}

struct iOSChatView: View {
    @ObservedObject var session: AdeetAssistantSession
    @State private var prompt = ""
    @FocusState private var inputFocused: Bool

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                HStack {
                    Text(session.lastProviderStatus)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("ios-provider-status")
                    Spacer()
                    if session.isSpeaking {
                        Button("Stop Voice") {
                            session.stopSpeaking()
                        }
                        .font(.caption)
                        .buttonStyle(.bordered)
                        .accessibilityLabel("Stop voice playback")
                        .accessibilityIdentifier("ios-stop-voice-btn")
                    }
                }
                .padding(.horizontal)
                .padding(.vertical, 6)

                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        if session.messages.isEmpty {
                            ContentUnavailableView(
                                "Adeet AI",
                                systemImage: "sparkles",
                                description: Text("Standalone iPhone assistant using your own Keychain keys (Gemini → Groq → OpenAI).")
                            )
                            .padding(.top, 40)
                            .accessibilityIdentifier("ios-empty-state")
                        }
                        ForEach(session.messages) { msg in
                            HStack {
                                if msg.role == .user { Spacer(minLength: 36) }
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(msg.content)
                                    if let provider = msg.providerUsed {
                                        Text(provider.displayName)
                                            .font(.caption2)
                                            .foregroundStyle(.secondary)
                                    }
                                }
                                .padding(12)
                                .background(msg.role == .user ? Color.accentColor.opacity(0.18) : Color.secondary.opacity(0.12))
                                .clipShape(RoundedRectangle(cornerRadius: 14))
                                if msg.role != .user { Spacer(minLength: 36) }
                            }
                        }
                        if let err = session.lastError {
                            HStack(alignment: .top, spacing: 8) {
                                Image(systemName: "exclamationmark.triangle.fill")
                                    .foregroundStyle(.red)
                                    .accessibilityHidden(true)
                                Text(err)
                                    .font(.footnote)
                                    .foregroundStyle(.red)
                                    .accessibilityIdentifier("ios-error-banner")
                                Spacer()
                                Button("Dismiss") {
                                    session.clearError()
                                }
                                .font(.footnote)
                                .accessibilityLabel("Dismiss error")
                            }
                            .padding()
                            .background(Color.red.opacity(0.08))
                            .clipShape(RoundedRectangle(cornerRadius: 10))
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

                HStack(spacing: 8) {
                    TextField("Message Adeet…", text: $prompt, axis: .vertical)
                        .lineLimit(1...4)
                        .textFieldStyle(.roundedBorder)
                        .focused($inputFocused)
                        .accessibilityLabel("Message Adeet")
                        .accessibilityIdentifier("ios-chat-input")

                    Button {
                        Task { await session.toggleVoiceListening() }
                    } label: {
                        Image(systemName: session.isListening ? "mic.circle.fill" : "mic.circle")
                            .font(.title2)
                            .foregroundStyle(session.isListening ? .red : .accentColor)
                    }
                    .accessibilityLabel(session.isListening ? "Stop voice input" : "Start voice input")
                    .accessibilityIdentifier("ios-mic-btn")

                    Button {
                        let text = prompt
                        prompt = ""
                        inputFocused = false
                        Task { await session.sendMessage(text) }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill")
                            .font(.title2)
                    }
                    .accessibilityLabel("Send message")
                    .accessibilityIdentifier("ios-send-btn")
                    .disabled(session.isGenerating || prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
                .padding()
            }
            .navigationTitle(session.selectedDot?.name ?? session.selectedMode.rawValue)
        }
    }
}

struct iOSSettingsView: View {
    @ObservedObject var session: AdeetAssistantSession
    @State private var geminiKey = ""
    @State private var groqKey = ""
    @State private var openaiKey = ""
    @State private var accountInput = ""
    @State private var notice = ""
    @State private var confirmDeleteLocalData = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Account Isolation") {
                    Text("Active: \(session.account.displayName)")
                        .font(.subheadline)
                        .accessibilityIdentifier("ios-active-account")
                    HStack {
                        TextField("Switch User ID", text: $accountInput)
                            .accessibilityIdentifier("ios-switch-user-input")
                        Button("Switch") {
                            let uid = accountInput.trimmingCharacters(in: .whitespacesAndNewlines)
                            guard !uid.isEmpty else { return }
                            accountInput = ""
                            Task {
                                await session.signIn(userId: uid, displayName: uid)
                                notice = "Switched to isolated account \(uid)."
                            }
                        }
                        .accessibilityIdentifier("ios-switch-user-btn")
                    }
                    if session.account.isSignedIn {
                        Button("Sign Out", role: .destructive) {
                            session.signOut()
                            notice = "Signed out of active account."
                        }
                        .accessibilityIdentifier("ios-signout-btn")

                        Button("Delete All Local Account Data…", role: .destructive) {
                            confirmDeleteLocalData = true
                        }
                        .accessibilityIdentifier("ios-delete-account-btn")
                        .confirmationDialog(
                            "Permanently delete local data for \(session.account.displayName)?",
                            isPresented: $confirmDeleteLocalData,
                            titleVisibility: .visible
                        ) {
                            Button("Delete Permanently", role: .destructive) {
                                Task {
                                    notice = ""
                                    let rep = await session.deleteAccountData(confirmed: true)
                                    if rep.fullyDeleted {
                                        notice = "Deleted local memories, conversations, preferences, and Keychain keys."
                                    }
                                }
                            }
                            .accessibilityIdentifier("ios-confirm-delete-account-btn")
                            Button("Cancel", role: .cancel) {}
                        } message: {
                            Text("This permanently deletes this account's local memories, conversations, preferences, and iPhone Keychain API keys. Other accounts remain untouched.")
                        }
                    }
                }

                Section("AI Provider Priority & Voice") {
                    Picker("Preference", selection: $session.providerConfig.preference) {
                        Text("Auto (Gemini → Groq → OpenAI)").tag(ProviderPreference.auto)
                        Text("Google Gemini").tag(ProviderPreference.gemini)
                        Text("Groq").tag(ProviderPreference.groq)
                        Text("OpenAI").tag(ProviderPreference.openai)
                    }
                    .accessibilityIdentifier("ios-provider-picker")
                    .onChange(of: session.providerConfig.preference) { _, _ in
                        Task { await session.savePreferences() }
                    }

                    Toggle("Voice Output", isOn: $session.voiceOutputEnabled)
                        .accessibilityIdentifier("ios-voice-toggle")
                        .onChange(of: session.voiceOutputEnabled) { _, _ in
                            Task { await session.savePreferences() }
                        }

                    HStack {
                        Text("Mic: \(session.voicePermissions.microphone.displayLabel)")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        Spacer()
                        Button("Check Voice Permissions") {
                            Task { _ = await session.requestVoiceAccess() }
                        }
                        .font(.caption)
                        .accessibilityIdentifier("ios-voice-perm-btn")
                    }
                }

                Section("iPhone Keychain API Keys") {
                    SecureField("Gemini Key (AIza...)", text: $geminiKey)
                        .accessibilityIdentifier("ios-gemini-key-field")
                    HStack {
                        Button("Save Gemini Key") {
                            Task {
                                notice = ""
                                if await session.saveAPIKey(geminiKey, for: .gemini) {
                                    geminiKey = ""
                                    notice = "Gemini key saved securely to Keychain."
                                }
                            }
                        }
                        .accessibilityIdentifier("ios-save-gemini-btn")
                        Button(session.testingProviders.contains(.gemini) ? "Testing…" : "Test") {
                            Task { _ = await session.testProviderConnection(.gemini) }
                        }
                        .disabled(session.testingProviders.contains(.gemini))
                        .accessibilityIdentifier("ios-test-gemini-btn")
                        Spacer()
                        Button("Remove", role: .destructive) {
                            Task {
                                await session.removeAPIKey(for: .gemini)
                                notice = "Gemini key removed."
                            }
                        }
                        .accessibilityIdentifier("ios-remove-gemini-btn")
                    }
                    if let masked = session.keySummary?.maskedKeys[.gemini], !masked.isEmpty {
                        Text("Configured: \(masked)")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .accessibilityIdentifier("ios-gemini-status")
                    }
                    if let res = session.providerTestResults[.gemini] {
                        Text(res.statusMessage)
                            .font(.caption2)
                            .foregroundStyle(res.ok ? .green : .red)
                            .accessibilityIdentifier("ios-test-gemini-status")
                    }

                    SecureField("Groq Key (gsk_...)", text: $groqKey)
                        .accessibilityIdentifier("ios-groq-key-field")
                    HStack {
                        Button("Save Groq Key") {
                            Task {
                                notice = ""
                                if await session.saveAPIKey(groqKey, for: .groq) {
                                    groqKey = ""
                                    notice = "Groq key saved securely to Keychain."
                                }
                            }
                        }
                        .accessibilityIdentifier("ios-save-groq-btn")
                        Button(session.testingProviders.contains(.groq) ? "Testing…" : "Test") {
                            Task { _ = await session.testProviderConnection(.groq) }
                        }
                        .disabled(session.testingProviders.contains(.groq))
                        .accessibilityIdentifier("ios-test-groq-btn")
                        Spacer()
                        Button("Remove", role: .destructive) {
                            Task {
                                await session.removeAPIKey(for: .groq)
                                notice = "Groq key removed."
                            }
                        }
                    }
                    if let masked = session.keySummary?.maskedKeys[.groq], !masked.isEmpty {
                        Text("Configured: \(masked)").font(.caption).foregroundStyle(.secondary)
                    }
                    if let res = session.providerTestResults[.groq] {
                        Text(res.statusMessage)
                            .font(.caption2)
                            .foregroundStyle(res.ok ? .green : .red)
                            .accessibilityIdentifier("ios-test-groq-status")
                    }

                    SecureField("OpenAI Key (sk-...)", text: $openaiKey)
                        .accessibilityIdentifier("ios-openai-key-field")
                    HStack {
                        Button("Save OpenAI Key") {
                            Task {
                                notice = ""
                                if await session.saveAPIKey(openaiKey, for: .openai) {
                                    openaiKey = ""
                                    notice = "OpenAI key saved securely to Keychain."
                                }
                            }
                        }
                        .accessibilityIdentifier("ios-save-openai-btn")
                        Button(session.testingProviders.contains(.openai) ? "Testing…" : "Test") {
                            Task { _ = await session.testProviderConnection(.openai) }
                        }
                        .disabled(session.testingProviders.contains(.openai))
                        .accessibilityIdentifier("ios-test-openai-btn")
                        Spacer()
                        Button("Remove", role: .destructive) {
                            Task {
                                await session.removeAPIKey(for: .openai)
                                notice = "OpenAI key removed."
                            }
                        }
                    }
                    if let masked = session.keySummary?.maskedKeys[.openai], !masked.isEmpty {
                        Text("Configured: \(masked)").font(.caption).foregroundStyle(.secondary)
                    }
                    if let res = session.providerTestResults[.openai] {
                        Text(res.statusMessage)
                            .font(.caption2)
                            .foregroundStyle(res.ok ? .green : .red)
                            .accessibilityIdentifier("ios-test-openai-status")
                    }
                }

                if !notice.isEmpty {
                    Section {
                        Text(notice)
                            .foregroundStyle(.green)
                            .accessibilityIdentifier("ios-settings-notice")
                    }
                }
                if let err = session.lastError {
                    Section {
                        Text(err)
                            .foregroundStyle(.red)
                            .accessibilityIdentifier("ios-settings-error")
                    }
                }
            }
            .navigationTitle("Settings")
        }
    }
}
