import Foundation
import Combine

@MainActor
final class ConfigStore: ObservableObject {
    // General
    @Published var mountMode: String = "sparse_to_local"
    @Published var defaultVolume: String = ""
    @Published var developerDir: String = "~/Developer"

    // Auto-Move
    @Published var autoMoveEnabled: Bool = false
    @Published var sizeThreshold: String = "500MB"
    @Published var ageThreshold: String = "30d"
    @Published var diskPressureThreshold: String = "85"
    @Published var targetHeadroom: String = "10GB"
    @Published var antiThrashCooldown: String = "24h"

    // Appearance
    @Published var theme: String = "system"
    @Published var iconStyle: String = "color"

    // Integration
    @Published var showInMenuBar: Bool = true
    @Published var openAtLogin: Bool = false
    @Published var finderContextMenus: Bool = false

    // Status
    @Published var autoMoveStatus: String = "Idle"

    func load() async {
        let config = await ShellBridge.loadConfig()
        mountMode = config["mount_mode"] ?? mountMode
        defaultVolume = config["default_volume"] ?? defaultVolume
        developerDir = config["developer_dir"] ?? developerDir
        autoMoveEnabled = config["auto_move_enabled"] == "true"
        sizeThreshold = config["size_threshold"] ?? sizeThreshold
        ageThreshold = config["age_threshold"] ?? ageThreshold
        diskPressureThreshold = config["disk_pressure_threshold"] ?? diskPressureThreshold
        targetHeadroom = config["target_headroom"] ?? targetHeadroom
        antiThrashCooldown = config["anti_thrash_cooldown"] ?? antiThrashCooldown
        theme = config["theme"] ?? theme
        iconStyle = config["icon_style"] ?? iconStyle
        openAtLogin = LaunchAgentManager.isInstalled()
    }

    func save() async {
        await ShellBridge.setConfig(key: "mount_mode", value: mountMode)
        await ShellBridge.setConfig(key: "default_volume", value: defaultVolume)
        await ShellBridge.setConfig(key: "developer_dir", value: developerDir)
        await ShellBridge.setConfig(key: "auto_move_enabled", value: autoMoveEnabled ? "true" : "false")
        await ShellBridge.setConfig(key: "size_threshold", value: sizeThreshold)
        await ShellBridge.setConfig(key: "age_threshold", value: ageThreshold)
        await ShellBridge.setConfig(key: "disk_pressure_threshold", value: diskPressureThreshold)
        await ShellBridge.setConfig(key: "target_headroom", value: targetHeadroom)
        await ShellBridge.setConfig(key: "anti_thrash_cooldown", value: antiThrashCooldown)
        await ShellBridge.setConfig(key: "theme", value: theme)
        await ShellBridge.setConfig(key: "icon_style", value: iconStyle)
    }
}
