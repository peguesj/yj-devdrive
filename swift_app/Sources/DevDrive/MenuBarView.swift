import SwiftUI

struct MenuBarView: View {
    @EnvironmentObject var configStore: ConfigStore
    @State private var volumes: [String] = []
    @State private var isLoading = false
    private let refreshTimer = Timer.publish(every: 60, on: .main, in: .common).autoconnect()

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            // Volumes Section
            Section {
                if isLoading {
                    ProgressView()
                        .controlSize(.small)
                } else if volumes.isEmpty {
                    Text("No volumes found")
                        .foregroundStyle(.secondary)
                        .font(.caption)
                } else {
                    ForEach(volumes, id: \.self) { volume in
                        Label(volume, systemImage: "externaldrive.fill")
                            .font(.caption)
                    }
                }
            } header: {
                Text("Volumes")
                    .font(.headline)
            }

            Divider()

            // Quick Actions
            Section {
                Button("Mount") {
                    Task { _ = await ShellBridge.btau("mount") }
                }
                Button("Unmount") {
                    Task { _ = await ShellBridge.btau("unmount") }
                }
                Button("Rebuild Forest") {
                    Task { _ = await ShellBridge.btau("forest", "rebuild") }
                }
                Button("Run DTF Scan") {
                    Task { _ = await ShellBridge.dtf("scan") }
                }
            } header: {
                Text("Quick Actions")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }

            Divider()

            // Auto-Move Status
            Section {
                HStack {
                    Circle()
                        .fill(configStore.autoMoveEnabled ? .green : .gray)
                        .frame(width: 8, height: 8)
                    Text("Auto-Move: \(configStore.autoMoveStatus)")
                        .font(.caption)
                }
            } header: {
                Text("Auto-Move")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }

            Divider()

            SettingsLink {
                Text("Settings...")
            }

            Button("Quit") {
                NSApplication.shared.terminate(nil)
            }
            .keyboardShortcut("q")
        }
        .padding()
        .frame(width: 260)
        .task { await refreshVolumes() }
        .onReceive(refreshTimer) { _ in
            Task { await refreshVolumes() }
        }
    }

    private func refreshVolumes() async {
        isLoading = true
        let output = await ShellBridge.btau("discover")
        volumes = output.components(separatedBy: "\n").filter { !$0.isEmpty }
        isLoading = false
    }
}
