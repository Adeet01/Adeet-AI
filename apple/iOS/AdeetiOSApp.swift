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
                            } label: {
                                HStack {
                                    Text(mode.rawValue)
                                    Spacer()
                                    if session.selectedMode == mode && session.selectedDot == nil {
                                        Image(systemName: "checkmark").foregroundStyle(.tint)
                                    }
                                }
                            }
                        }
                    }
                    Section("Personal Agents (Dots)") {
                        ForEach(AdeetDot.defaultDots) { dot in
                            VStack(alignment: .leading, spacing: 4) {
                                Text(dot.name).font(.headline)
                                Text(dot.role).font(.subheadline).foregroundStyle(.secondary)
                            }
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

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        if session.messages.isEmpty {
                            ContentUnavailableView(
                                "Adeet AI",
                                systemImage: "sparkles",
                                description: Text("Standalone iPhone assistant using your own Keychain keys (Gemini → Groq → OpenAI).")
                            )
                            .padding(.top, 40)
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
                            Text(err)
                                .font(.footnote)
                                .foregroundStyle(.red)
                                .padding()
                        }
                    }
                    .padding()
                }

                Divider()

                HStack(spacing: 8) {
                    TextField("Message Adeet…", text: $prompt, axis: .vertical)
                        .lineLimit(1...4)
                        .textFieldStyle(.roundedBorder)

                    Button {
                        let text = prompt
                        prompt = ""
                        Task { await session.sendMessage(text) }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill")
                            .font(.title2)
                    }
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
    @State private var notice = ""

    var body: some View {
        NavigationStack {
            Form {
                Section("AI Provider Priority") {
                    Picker("Preference", selection: $session.providerConfig.preference) {
                        Text("Auto (Gemini → Groq → OpenAI)").tag(ProviderPreference.auto)
                        Text("Google Gemini").tag(ProviderPreference.gemini)
                        Text("Groq").tag(ProviderPreference.groq)
                        Text("OpenAI").tag(ProviderPreference.openai)
                    }
                    Toggle("Voice Output", isOn: $session.voiceOutputEnabled)
                }

                Section("iPhone Keychain API Keys") {
                    SecureField("Gemini Key (AIza...)", text: $geminiKey)
                    Button("Save Gemini Key") {
                        Task {
                            if await session.saveAPIKey(geminiKey, for: .gemini) {
                                geminiKey = ""
                                notice = "Gemini key saved securely to Keychain."
                            }
                        }
                    }
                    if let masked = session.keySummary?.maskedKeys[.gemini], !masked.isEmpty {
                        Text("Configured: \(masked)").font(.caption).foregroundStyle(.secondary)
                    }

                    SecureField("Groq Key (gsk_...)", text: $groqKey)
                    Button("Save Groq Key") {
                        Task {
                            if await session.saveAPIKey(groqKey, for: .groq) {
                                groqKey = ""
                                notice = "Groq key saved securely to Keychain."
                            }
                        }
                    }
                    if let masked = session.keySummary?.maskedKeys[.groq], !masked.isEmpty {
                        Text("Configured: \(masked)").font(.caption).foregroundStyle(.secondary)
                    }

                    SecureField("OpenAI Key (sk-...)", text: $openaiKey)
                    Button("Save OpenAI Key") {
                        Task {
                            if await session.saveAPIKey(openaiKey, for: .openai) {
                                openaiKey = ""
                                notice = "OpenAI key saved securely to Keychain."
                            }
                        }
                    }
                    if let masked = session.keySummary?.maskedKeys[.openai], !masked.isEmpty {
                        Text("Configured: \(masked)").font(.caption).foregroundStyle(.secondary)
                    }
                }

                if !notice.isEmpty {
                    Section { Text(notice).foregroundStyle(.green) }
                }
                if let err = session.lastError {
                    Section { Text(err).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Settings")
        }
    }
}
