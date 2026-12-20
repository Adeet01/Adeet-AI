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
                .frame(width: 520, height: 420)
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
    @State private var desktopControlEnabled = false

    var body: some View {
        NavigationSplitView {
            List {
                Section("Personality Modes") {
                    ForEach(PersonalityMode.allCases) { mode in
                        Button {
                            session.selectedDot = nil
                            session.selectedMode = mode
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
                    }
                }
            }
            .navigationTitle("Adeet AI")
        } detail: {
            VStack(spacing: 0) {
                HStack {
                    Text(session.selectedDot?.name ?? session.selectedMode.rawValue)
                        .font(.headline)
                    Spacer()
                    Text(session.lastProviderStatus)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    Toggle("Desktop Control", isOn: $desktopControlEnabled)
                        .toggleStyle(.switch)
                        .labelsHidden()
                }
                .padding(.horizontal)
                .padding(.vertical, 10)

                Divider()

                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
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
                            Text(err)
                                .font(.callout)
                                .foregroundStyle(.red)
                                .padding(10)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(Color.red.opacity(0.08))
                                .clipShape(RoundedRectangle(cornerRadius: 8))
                        }
                    }
                    .padding()
                }

                Divider()

                HStack(spacing: 10) {
                    TextField("Ask Adeet anything…", text: $draft, axis: .vertical)
                        .lineLimit(1...4)
                        .textFieldStyle(.roundedBorder)
                        .onSubmit {
                            let text = draft
                            draft = ""
                            Task { await session.sendMessage(text) }
                        }

                    Button("Send") {
                        let text = draft
                        draft = ""
                        Task { await session.sendMessage(text) }
                    }
                    .buttonStyle(.borderedProminent)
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
    @State private var statusMessage = ""

    var body: some View {
        Form {
            Section("Standalone Provider Order") {
                Picker("Primary Order", selection: $session.providerConfig.preference) {
                    Text("Auto (Gemini → Groq → OpenAI)").tag(ProviderPreference.auto)
                    Text("Google Gemini").tag(ProviderPreference.gemini)
                    Text("Groq").tag(ProviderPreference.groq)
                    Text("OpenAI").tag(ProviderPreference.openai)
                }
                Toggle("Voice Responses (AVSpeechSynthesizer)", isOn: $session.voiceOutputEnabled)
            }

            Section("Keychain API Keys (Per-User Isolated)") {
                SecureField("Google Gemini Key (AIza...)", text: $geminiInput)
                HStack {
                    Button("Save Gemini") {
                        Task {
                            let ok = await session.saveAPIKey(geminiInput, for: .gemini)
                            if ok { geminiInput = ""; statusMessage = "Gemini key stored in Keychain." }
                        }
                    }
                    Button("Remove") { Task { await session.removeAPIKey(for: .gemini) } }
                    Spacer()
                    Text(session.keySummary?.maskedKeys[.gemini]?.nonEmpty ?? "Not set")
                        .font(.caption).foregroundStyle(.secondary)
                }

                SecureField("Groq Key (gsk_...)", text: $groqInput)
                HStack {
                    Button("Save Groq") {
                        Task {
                            let ok = await session.saveAPIKey(groqInput, for: .groq)
                            if ok { groqInput = ""; statusMessage = "Groq key stored in Keychain." }
                        }
                    }
                    Button("Remove") { Task { await session.removeAPIKey(for: .groq) } }
                    Spacer()
                    Text(session.keySummary?.maskedKeys[.groq]?.nonEmpty ?? "Not set")
                        .font(.caption).foregroundStyle(.secondary)
                }

                SecureField("OpenAI Key (sk-...)", text: $openaiInput)
                HStack {
                    Button("Save OpenAI") {
                        Task {
                            let ok = await session.saveAPIKey(openaiInput, for: .openai)
                            if ok { openaiInput = ""; statusMessage = "OpenAI key stored in Keychain." }
                        }
                    }
                    Button("Remove") { Task { await session.removeAPIKey(for: .openai) } }
                    Spacer()
                    Text(session.keySummary?.maskedKeys[.openai]?.nonEmpty ?? "Not set")
                        .font(.caption).foregroundStyle(.secondary)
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
