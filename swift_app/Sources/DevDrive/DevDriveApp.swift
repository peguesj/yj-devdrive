import SwiftUI

@main
struct DevDriveApp: App {
    @StateObject private var configStore = ConfigStore()

    var body: some Scene {
        MenuBarExtra("DevDrive", systemImage: "externaldrive.fill.badge.checkmark") {
            MenuBarView()
                .environmentObject(configStore)
        }
        .menuBarExtraStyle(.window)

        Settings {
            SettingsView()
                .environmentObject(configStore)
        }
    }
}
