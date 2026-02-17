import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var configStore: ConfigStore

    var body: some View {
        TabView {
            GeneralTab()
                .environmentObject(configStore)
                .tabItem { Label("General", systemImage: "gear") }

            AutoMoveTab()
                .environmentObject(configStore)
                .tabItem { Label("Auto-Move", systemImage: "arrow.left.arrow.right") }

            AppearanceTab()
                .environmentObject(configStore)
                .tabItem { Label("Appearance", systemImage: "paintbrush") }

            IntegrationTab()
                .environmentObject(configStore)
                .tabItem { Label("Integration", systemImage: "puzzlepiece") }
        }
        .frame(width: 450, height: 320)
        .task { await configStore.load() }
    }
}

// MARK: - General Tab

struct GeneralTab: View {
    @EnvironmentObject var configStore: ConfigStore

    var body: some View {
        Form {
            Picker("Mount Mode", selection: $configStore.mountMode) {
                Text("Sparse to Local").tag("sparse_to_local")
                Text("Local to Sparse").tag("local_to_sparse")
            }
            TextField("Default Volume", text: $configStore.defaultVolume)
            TextField("Developer Directory", text: $configStore.developerDir)
        }
        .padding()
        .onChange(of: configStore.mountMode) { Task { await configStore.save() } }
        .onChange(of: configStore.defaultVolume) { Task { await configStore.save() } }
        .onChange(of: configStore.developerDir) { Task { await configStore.save() } }
    }
}

// MARK: - Auto-Move Tab

struct AutoMoveTab: View {
    @EnvironmentObject var configStore: ConfigStore

    var body: some View {
        Form {
            Toggle("Enable Auto-Move", isOn: $configStore.autoMoveEnabled)
            TextField("Size Threshold", text: $configStore.sizeThreshold)
            TextField("Age Threshold", text: $configStore.ageThreshold)
            TextField("Disk Pressure Threshold (%)", text: $configStore.diskPressureThreshold)
            TextField("Target Headroom", text: $configStore.targetHeadroom)
            TextField("Anti-Thrash Cooldown", text: $configStore.antiThrashCooldown)
        }
        .padding()
        .onChange(of: configStore.autoMoveEnabled) { Task { await configStore.save() } }
        .onChange(of: configStore.sizeThreshold) { Task { await configStore.save() } }
        .onChange(of: configStore.ageThreshold) { Task { await configStore.save() } }
        .onChange(of: configStore.diskPressureThreshold) { Task { await configStore.save() } }
        .onChange(of: configStore.targetHeadroom) { Task { await configStore.save() } }
        .onChange(of: configStore.antiThrashCooldown) { Task { await configStore.save() } }
    }
}

// MARK: - Appearance Tab

struct AppearanceTab: View {
    @EnvironmentObject var configStore: ConfigStore

    var body: some View {
        Form {
            Picker("Theme", selection: $configStore.theme) {
                Text("System").tag("system")
                Text("Light").tag("light")
                Text("Dark").tag("dark")
            }
            Picker("Icon Style", selection: $configStore.iconStyle) {
                Text("Color").tag("color")
                Text("Monochrome").tag("monochrome")
            }
        }
        .padding()
        .onChange(of: configStore.theme) { Task { await configStore.save() } }
        .onChange(of: configStore.iconStyle) { Task { await configStore.save() } }
    }
}

// MARK: - Integration Tab

struct IntegrationTab: View {
    @EnvironmentObject var configStore: ConfigStore

    var body: some View {
        Form {
            Toggle("Show in Menu Bar", isOn: $configStore.showInMenuBar)

            Toggle("Open at Login", isOn: $configStore.openAtLogin)
                .onChange(of: configStore.openAtLogin) {
                    if configStore.openAtLogin {
                        LaunchAgentManager.install()
                    } else {
                        LaunchAgentManager.uninstall()
                    }
                }

            Toggle("Finder Context Menus", isOn: $configStore.finderContextMenus)
        }
        .padding()
    }
}
