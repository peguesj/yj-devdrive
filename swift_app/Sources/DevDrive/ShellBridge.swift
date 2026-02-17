import Foundation

struct ShellBridge {
    static func runCommand(_ args: [String]) async -> (output: String, exitCode: Int32) {
        await withCheckedContinuation { continuation in
            let process = Process()
            let pipe = Pipe()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
            process.arguments = args
            process.standardOutput = pipe
            process.standardError = pipe
            do {
                try process.run()
                process.waitUntilExit()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                let output = String(data: data, encoding: .utf8) ?? ""
                continuation.resume(returning: (output.trimmingCharacters(in: .whitespacesAndNewlines), process.terminationStatus))
            } catch {
                continuation.resume(returning: ("Error: \(error.localizedDescription)", 1))
            }
        }
    }

    static func btau(_ subcommand: String...) async -> String {
        let result = await runCommand(["btau"] + subcommand)
        return result.output
    }

    static func dtf(_ subcommand: String...) async -> String {
        let result = await runCommand(["dtf"] + subcommand)
        return result.output
    }

    static func loadConfig() async -> [String: String] {
        let output = await btau("config", "show")
        var config: [String: String] = [:]
        for line in output.components(separatedBy: "\n") {
            let parts = line.split(separator: ":", maxSplits: 1)
            if parts.count == 2 {
                let key = parts[0].trimmingCharacters(in: .whitespaces)
                let value = parts[1].trimmingCharacters(in: .whitespaces)
                config[key] = value
            }
        }
        return config
    }

    static func setConfig(key: String, value: String) async {
        _ = await btau("config", "set", key, value)
    }
}
