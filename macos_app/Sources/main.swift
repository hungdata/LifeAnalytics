import ApplicationServices
import Cocoa
import CoreGraphics
import Foundation
import SwiftUI

// =============================================================================
// LifeAnalytics.app — 100% Clean-Room Native macOS Menu Bar Agent & Popover
//
// Key Engineering Improvements over Legacy Trackers:
// 1. Real-time 2.0s heartbeat & UI refresh (eliminating 5-minute 300s staleTime lag!)
// 2. Native 22-Browser Bundle-ID AppleScript URL/Title & 2-Level FocusTime Shield
// 3. Hardware HID idle time via CoreGraphics + `ioreg` fallback & AXTitle reader
// =============================================================================

struct BrowserRegistry {
    static let webkitBundleIDs: Set<String> = [
        "com.apple.Safari",
        "com.apple.SafariTechnologyPreview",
    ]

    static let chromiumBundleIDs: Set<String> = [
        "com.google.Chrome",
        "com.google.Chrome.canary",
        "com.google.Chrome.beta",
        "com.google.Chrome.dev",
        "com.brave.Browser",
        "com.brave.Browser.beta",
        "com.brave.Browser.dev",
        "com.brave.Browser.nightly",
        "com.microsoft.edgemac",
        "com.microsoft.edgemac.Beta",
        "com.microsoft.edgemac.Canary",
        "com.microsoft.edgemac.Dev",
        "com.operasoftware.Opera",
        "com.operasoftware.OperaNext",
        "com.operasoftware.OperaDeveloper",
        "com.vivaldi.Vivaldi",
        "com.vivaldi.Vivaldi.snapshot",
        "company.thebrowser.Browser", // Arc
        "org.chromium.Chromium",
        "ru.yandex.desktop.yandex-browser",
    ]

    static var allSupportedBundleIDs: Set<String> {
        webkitBundleIDs.union(chromiumBundleIDs)
    }
}

struct NativeObservation: Codable {
    let source: String
    let app_name: String
    let bundle_id: String
    let pid: Int32
    let domain: String
    let window_title: String
    let url: String
    let idle_seconds: Double
    let ax_trusted: Bool
    let supported_browsers_count: Int
    let timestamp: String
}

final class MacOSCollectorEngine {
    static let shared = MacOSCollectorEngine()
    private var deniedAutomationBundles: Set<String> = []

    func hardwareIdleSeconds() -> Double {
        let cgIdle = CGEventSource.secondsSinceLastEventType(
            .combinedSessionState,
            eventType: CGEventType(rawValue: ~0)!
        )
        if cgIdle.isFinite && cgIdle >= 0 && cgIdle < 864000 {
            return (cgIdle * 100).rounded() / 100
        }
        return ioregIdleFallback()
    }

    private func ioregIdleFallback() -> Double {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/sbin/ioreg")
        proc.arguments = ["-c", "IOHIDSystem"]
        let pipe = Pipe()
        proc.standardOutput = pipe
        proc.standardError = Pipe()
        do {
            try proc.run()
            proc.waitUntilExit()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            guard let out = String(data: data, encoding: .utf8) else { return 0.0 }
            if let range = out.range(of: #""HIDIdleTime"\s*=\s*(\d+)"#, options: .regularExpression) {
                let matched = String(out[range])
                let digits = matched.filter(\.isNumber)
                if let ns = Double(digits) {
                    return ((ns / 1_000_000_000.0) * 100).rounded() / 100
                }
            }
        } catch {}
        return 0.0
    }

    private func lsappinfoFallbackName() -> String {
        let front = Process()
        front.executableURL = URL(fileURLWithPath: "/usr/bin/lsappinfo")
        front.arguments = ["front"]
        let p1 = Pipe()
        front.standardOutput = p1
        front.standardError = Pipe()
        do {
            try front.run()
            front.waitUntilExit()
            let asn = String(data: p1.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8)?
                .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            guard asn.contains("ASN:") else { return "macOS Desktop" }

            let info = Process()
            info.executableURL = URL(fileURLWithPath: "/usr/bin/lsappinfo")
            info.arguments = ["info", "-only", "name", asn]
            let p2 = Pipe()
            info.standardOutput = p2
            info.standardError = Pipe()
            try info.run()
            info.waitUntilExit()
            let out = String(data: p2.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            if let r = out.range(of: #""LSDisplayName"="([^"]+)""#, options: .regularExpression) {
                let piece = String(out[r])
                let parts = piece.split(separator: "\"")
                if parts.count >= 4 {
                    return String(parts[3])
                }
            }
        } catch {}
        return "macOS Desktop"
    }

    func readFocusedAXWindowTitle(pid: pid_t) -> String {
        guard pid > 0, AXIsProcessTrusted() else { return "" }
        let appRef = AXUIElementCreateApplication(pid)
        var focusedWin: CFTypeRef?
        let err = AXUIElementCopyAttributeValue(appRef, kAXFocusedWindowAttribute as CFString, &focusedWin)
        guard err == .success, let winObj = focusedWin else { return "" }
        var titleVal: CFTypeRef?
        let tErr = AXUIElementCopyAttributeValue(winObj as! AXUIElement, kAXTitleAttribute as CFString, &titleVal)
        if tErr == .success, let str = titleVal as? String {
            return str.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return ""
    }

    func queryBrowserActiveTab(bundleID: String) -> (domain: String, title: String, url: String) {
        guard !bundleID.isEmpty, !deniedAutomationBundles.contains(bundleID) else {
            return ("", "", "")
        }
        let script: String
        if BrowserRegistry.webkitBundleIDs.contains(bundleID) {
            script = """
            tell application id "\(bundleID)"
                if (count of windows) > 0 then
                    return (URL of current tab of front window) & "|||" & (name of current tab of front window)
                end if
            end tell
            """
        } else if BrowserRegistry.chromiumBundleIDs.contains(bundleID) {
            script = """
            tell application id "\(bundleID)"
                if (count of windows) > 0 then
                    return (URL of active tab of front window) & "|||" & (title of active tab of front window)
                end if
            end tell
            """
        } else {
            return ("", "", "")
        }

        guard let out = runOsascriptWithTimeout(script: script, timeoutSec: 0.45) else {
            deniedAutomationBundles.insert(bundleID)
            return ("", "", "")
        }
        let parts = out.components(separatedBy: "|||")
        guard parts.count >= 2 else { return ("", "", "") }
        let rawURL = parts[0].trimmingCharacters(in: .whitespacesAndNewlines)
        let tabTitle = parts[1].trimmingCharacters(in: .whitespacesAndNewlines)
        let host = (URL(string: rawURL)?.host ?? "").lowercased()
        let cleanDomain = host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
        return (cleanDomain, tabTitle, rawURL)
    }

    func redirectDistractingBrowserTab(bundleID: String, blockedDomain: String) {
        guard BrowserRegistry.allSupportedBundleIDs.contains(bundleID),
              !deniedAutomationBundles.contains(bundleID) else { return }
        let encoded = blockedDomain.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? blockedDomain
        let shieldURL = "http://127.0.0.1:8501/?focustime_blocked=1&domain=\(encoded)"
        let script: String
        if BrowserRegistry.webkitBundleIDs.contains(bundleID) {
            script = """
            tell application id "\(bundleID)"
                if (count of windows) > 0 then
                    set URL of current tab of front window to "\(shieldURL)"
                end if
            end tell
            """
        } else {
            script = """
            tell application id "\(bundleID)"
                if (count of windows) > 0 then
                    set URL of active tab of front window to "\(shieldURL)"
                end if
            end tell
            """
        }
        _ = runOsascriptWithTimeout(script: script, timeoutSec: 0.6)
        NSSound.beep()
    }

    private func runOsascriptWithTimeout(script: String, timeoutSec: TimeInterval) -> String? {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        proc.arguments = ["-e", script]
        let outPipe = Pipe()
        proc.standardOutput = outPipe
        proc.standardError = Pipe()

        let sem = DispatchSemaphore(value: 0)
        proc.terminationHandler = { _ in sem.signal() }
        do {
            try proc.run()
        } catch {
            return nil
        }
        if sem.wait(timeout: .now() + timeoutSec) == .timedOut {
            proc.terminate()
            return nil
        }
        guard proc.terminationStatus == 0 else { return nil }
        let data = outPipe.fileHandleForReading.readDataToEndOfFile()
        return String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    func captureSnapshot(enrichBrowser: Bool) -> NativeObservation {
        let frontApp = NSWorkspace.shared.frontmostApplication
        let appName = frontApp?.localizedName ?? lsappinfoFallbackName()
        let bundleID = frontApp?.bundleIdentifier ?? ""
        let pid = frontApp?.processIdentifier ?? 0
        let idle = hardwareIdleSeconds()

        var domain = ""
        var title = readFocusedAXWindowTitle(pid: pid)
        var url = ""

        if enrichBrowser && BrowserRegistry.allSupportedBundleIDs.contains(bundleID) {
            let tabInfo = queryBrowserActiveTab(bundleID: bundleID)
            domain = tabInfo.domain
            if !tabInfo.title.isEmpty { title = tabInfo.title }
            url = tabInfo.url
        }
        if title.isEmpty { title = appName }

        let iso = ISO8601DateFormatter().string(from: Date())
        return NativeObservation(
            source: "macos_native_app",
            app_name: appName,
            bundle_id: bundleID,
            pid: pid,
            domain: domain,
            window_title: title,
            url: url,
            idle_seconds: idle,
            ax_trusted: AXIsProcessTrusted(),
            supported_browsers_count: BrowserRegistry.allSupportedBundleIDs.count,
            timestamp: iso
        )
    }
}

// =============================================================================
// Observable ViewModel Driving Both Menu Bar Title & SwiftUI Popover
// =============================================================================

final class AgentViewModel: ObservableObject {
    @Published var backendOnline: Bool = false
    @Published var liveApp: String = "Starting..."
    @Published var liveDomain: String = ""
    @Published var liveCategory: String = "Productivity"
    @Published var liveLevel: Int = 0
    @Published var liveStreakSec: Double = 0
    @Published var pulseScore: Double = 0
    @Published var focusWorkSec: Double = 0
    @Published var goalHours: Double = 4.0
    @Published var goalPaceMessage: String = "On pace"
    @Published var distractionShiftsPerHr: Double = 0
    @Published var commShiftsPerHr: Double = 0
    @Published var focusSessionsCompleted: Int = 0

    @Published var focusTimeActive: Bool = false
    @Published var focusTimeRemainingSec: Int = 0
    @Published var selectedMinutes: Int = 30
    @Published var selectedBlockLevel: Int = 1 // 1 = Standard (-2), 2 = Strict (-2 & -1)
    @Published var pausedUntil: Date? = nil

    let backendURL = ProcessInfo.processInfo.environment["BACKEND_URL"] ?? "http://127.0.0.1:8000"
    var onStatusBarUpdate: ((String) -> Void)?

    var isPaused: Bool {
        if let until = pausedUntil, until > Date() { return true }
        return false
    }

    func togglePause15Min() {
        if isPaused {
            pausedUntil = nil
        } else {
            pausedUntil = Date().addingTimeInterval(15 * 60)
        }
        refreshMenuBarTitle()
    }

    func formatHMS(_ sec: Double) -> String {
        let s = max(0, Int(sec.rounded()))
        let m = (s % 3600) / 60
        let r = s % 60
        let h = s / 3600
        return h > 0 ? String(format: "%02d:%02d:%02d", h, m, r) : String(format: "%02d:%02d", m, r)
    }

    func formatMinutesSummary(_ sec: Double) -> String {
        let totalMin = Int((sec / 60.0).rounded())
        if sec > 0 && totalMin == 0 { return "\(Int(sec.rounded()))s" }
        let h = totalMin / 60
        let m = totalMin % 60
        return h > 0 ? "\(h)h \(m)m" : "\(m)m"
    }

    func refreshMenuBarTitle() {
        if isPaused {
            onStatusBarUpdate?("⏸ Paused")
        } else if focusTimeActive && focusTimeRemainingSec > 0 {
            onStatusBarUpdate?("🔴 \(formatHMS(Double(focusTimeRemainingSec)))")
        } else if backendOnline {
            onStatusBarUpdate?("⚡ \(Int(pulseScore.rounded()))")
        } else {
            onStatusBarUpdate?("⚡ LifeAnalytics")
        }
    }

    func tickHeartbeat() {
        if isPaused {
            refreshMenuBarTitle()
            return
        }
        DispatchQueue.global(qos: .utility).async {
            let snap = MacOSCollectorEngine.shared.captureSnapshot(enrichBrowser: true)
            self.sendHeartbeat(snap: snap)
            self.fetchLiveStatus()
        }
    }

    private func sendHeartbeat(snap: NativeObservation) {
        guard let url = URL(string: "\(backendURL)/api/v1/live/heartbeat") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 1.6
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let body: [String: Any] = [
            "user_id": "local_user",
            "source": snap.source,
            "app_name": snap.app_name,
            "domain": snap.domain,
            "window_title": snap.window_title,
            "url": snap.url,
            "idle_seconds": snap.idle_seconds,
            "is_audible": false,
            "timestamp": snap.timestamp,
        ]
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)

        URLSession.shared.dataTask(with: req) { data, resp, _ in
            guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let data = data,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let ft = json["focustime"] as? [String: Any],
                  let shouldBlock = ft["should_block"] as? Bool,
                  shouldBlock else { return }

            if !snap.bundle_id.isEmpty {
                MacOSCollectorEngine.shared.redirectDistractingBrowserTab(
                    bundleID: snap.bundle_id,
                    blockedDomain: snap.domain.isEmpty ? snap.app_name : snap.domain
                )
            }
        }.resume()
    }

    private func fetchLiveStatus() {
        guard let url = URL(string: "\(backendURL)/api/v1/live/status?user_id=local_user&goal_hours=\(goalHours)") else { return }
        var req = URLRequest(url: url)
        req.timeoutInterval = 1.6

        URLSession.shared.dataTask(with: req) { data, resp, _ in
            guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let data = data,
                  let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                DispatchQueue.main.async {
                    self.backendOnline = false
                    self.refreshMenuBarTitle()
                }
                return
            }

            let cur = root["current_activity"] as? [String: Any] ?? [:]
            let today = root["today"] as? [String: Any] ?? [:]
            let ft = root["focustime"] as? [String: Any] ?? [:]

            DispatchQueue.main.async {
                self.backendOnline = true
                self.liveApp = (cur["app_name"] as? String) ?? "macOS"
                self.liveDomain = (cur["domain"] as? String) ?? ""
                self.liveCategory = (cur["category"] as? String) ?? "Neutral"
                self.liveLevel = (cur["productivity_level"] as? Int) ?? 0
                self.liveStreakSec = (cur["streak_sec"] as? Double) ?? 0

                self.pulseScore = (today["productivity_pulse"] as? Double) ?? 0
                self.focusWorkSec = (today["focus_work_sec"] as? Double) ?? 0
                self.goalPaceMessage = (today["goal_pace_message"] as? String) ?? "On pace"
                self.distractionShiftsPerHr = (today["distraction_shifts_per_hour"] as? Double) ?? 0
                self.commShiftsPerHr = (today["comm_shifts_per_hour"] as? Double) ?? 0
                self.focusSessionsCompleted = (today["focus_sessions_completed"] as? Int) ?? 0

                self.focusTimeActive = (ft["is_active"] as? Bool) ?? false
                self.focusTimeRemainingSec = (ft["remaining_sec"] as? Int) ?? 0
                self.refreshMenuBarTitle()
            }
        }.resume()
    }

    func toggleFocusTime() {
        let endpoint = focusTimeActive ? "/api/v1/focustime/stop" : "/api/v1/focustime/start"
        guard let url = URL(string: "\(backendURL)\(endpoint)") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let payload: [String: Any] = focusTimeActive
            ? ["user_id": "local_user"]
            : [
                "user_id": "local_user",
                "target_minutes": selectedMinutes,
                "block_level": selectedBlockLevel,
            ]
        req.httpBody = try? JSONSerialization.data(withJSONObject: payload)
        URLSession.shared.dataTask(with: req) { _, _, _ in
            self.fetchLiveStatus()
        }.resume()
    }
}

// =============================================================================
// Dark-Mode SwiftUI Popover View (360 x 510)
// =============================================================================

struct PopoverDashboardView: View {
    @ObservedObject var vm: AgentViewModel

    private func badgeColor(_ lvl: Int) -> Color {
        switch lvl {
        case 2: return Color(red: 0.15, green: 0.39, blue: 0.92)
        case 1: return Color(red: 0.03, green: 0.57, blue: 0.70)
        case -1: return Color(red: 0.85, green: 0.47, blue: 0.02)
        case -2: return Color(red: 0.86, green: 0.15, blue: 0.15)
        default: return Color.gray
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            // Header Pill
            HStack {
                Text(vm.isPaused ? "⏸ Tracking Paused" : (vm.focusTimeActive ? "🔴 FocusTime Shield" : "🟢 Live Tracking (2s)"))
                    .font(.system(size: 12, weight: .bold))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(vm.focusTimeActive ? Color.red.opacity(0.25) : Color.blue.opacity(0.25))
                    .cornerRadius(999)
                Spacer()
                Text(vm.backendOnline ? "API Online" : "API Offline")
                    .font(.system(size: 11))
                    .foregroundColor(vm.backendOnline ? .green : .orange)
            }

            // Currently Tracked Foreground App & Domain Card
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text(vm.liveDomain.isEmpty ? vm.liveApp : "\(vm.liveApp) · \(vm.liveDomain)")
                        .font(.system(size: 14, weight: .bold))
                        .lineLimit(1)
                    Spacer()
                    Text(vm.formatHMS(vm.liveStreakSec))
                        .font(.system(size: 14, weight: .heavy, design: .monospaced))
                        .foregroundColor(.yellow)
                }
                HStack(spacing: 8) {
                    Text("\(vm.liveLevel > 0 ? "+\(vm.liveLevel)" : "\(vm.liveLevel)") · \(vm.liveCategory)")
                        .font(.system(size: 11, weight: .bold))
                        .foregroundColor(.white)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 2)
                        .background(badgeColor(vm.liveLevel))
                        .cornerRadius(6)
                    Spacer()
                }
            }
            .padding(10)
            .background(Color.white.opacity(0.06))
            .cornerRadius(10)

            // Daily Goal Progress & Daily Review Metrics
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("🎯 Focus Work: \(vm.formatMinutesSummary(vm.focusWorkSec)) / \(String(format: "%.1fh", vm.goalHours))")
                        .font(.system(size: 13, weight: .bold))
                    Spacer()
                    Text(vm.goalPaceMessage)
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(.cyan)
                }
                ProgressView(value: min(1.0, vm.focusWorkSec / max(1.0, vm.goalHours * 3600.0)))
                    .tint(.cyan)

                HStack {
                    VStack(alignment: .leading) {
                        Text("\(Int(vm.pulseScore.rounded()))")
                            .font(.system(size: 22, weight: .heavy))
                            .foregroundColor(.green)
                        Text("Pulse (0-100)")
                            .font(.system(size: 10))
                            .foregroundColor(.secondary)
                    }
                    Spacer()
                    VStack(alignment: .leading) {
                        Text(String(format: "%.1f/hr", vm.distractionShiftsPerHr))
                            .font(.system(size: 15, weight: .bold))
                        Text("Distraction shifts")
                            .font(.system(size: 10))
                            .foregroundColor(.secondary)
                    }
                    Spacer()
                    VStack(alignment: .leading) {
                        Text(String(format: "%.1f/hr", vm.commShiftsPerHr))
                            .font(.system(size: 15, weight: .bold))
                        Text("Comm shifts")
                            .font(.system(size: 10))
                            .foregroundColor(.secondary)
                    }
                }
            }
            .padding(10)
            .background(Color.white.opacity(0.06))
            .cornerRadius(10)

            // 2-Level FocusTime Launcher
            VStack(alignment: .leading, spacing: 8) {
                Text("⚡ FocusTime Distraction Shield")
                    .font(.system(size: 13, weight: .bold))

                Picker("Duration", selection: $vm.selectedMinutes) {
                    Text("15m").tag(15)
                    Text("30m").tag(30)
                    Text("50m").tag(50)
                }
                .pickerStyle(.segmented)

                Picker("Level", selection: $vm.selectedBlockLevel) {
                    Text("Standard (-2)").tag(1)
                    Text("Strict (-2 & -1 Comms)").tag(2)
                }
                .pickerStyle(.segmented)

                Button(action: { vm.toggleFocusTime() }) {
                    Text(
                        vm.focusTimeActive
                            ? "⏹ Stop FocusTime (\(vm.formatHMS(Double(vm.focusTimeRemainingSec))))"
                            : "▶ Start \(vm.selectedMinutes)m FocusTime"
                    )
                    .font(.system(size: 13, weight: .bold))
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 6)
                }
                .buttonStyle(.borderedProminent)
                .tint(vm.focusTimeActive ? .red : .blue)
            }
            .padding(10)
            .background(Color.white.opacity(0.06))
            .cornerRadius(10)

            Spacer()

            // Footer Actions
            HStack {
                Button(vm.isPaused ? "▶ Resume" : "⏸ Pause 15m") {
                    vm.togglePause15Min()
                }
                Spacer()
                Button("📊 Open Web Dashboard") {
                    if let url = URL(string: "http://127.0.0.1:8501") {
                        NSWorkspace.shared.open(url)
                    }
                }
                Spacer()
                Button("Quit") {
                    NSApplication.shared.terminate(nil)
                }
            }
            .font(.system(size: 11, weight: .semibold))
        }
        .padding(14)
        .frame(width: 360, height: 500)
        .preferredColorScheme(.dark)
    }
}

// =============================================================================
// NSApplicationDelegate Managing Menu Bar `NSStatusItem` & `NSPopover`
// =============================================================================

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private let popover = NSPopover()
    private let viewModel = AgentViewModel()
    private var timer: Timer?

    func applicationDidFinishLaunching(_ notification: Notification) {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem.button?.title = "⚡ LifeAnalytics"
        statusItem.button?.action = #selector(togglePopover(_:))
        statusItem.button?.target = self

        popover.contentSize = NSSize(width: 360, height: 500)
        popover.behavior = .transient
        popover.contentViewController = NSHostingController(rootView: PopoverDashboardView(vm: viewModel))

        viewModel.onStatusBarUpdate = { [weak self] title in
            self?.statusItem.button?.title = title
        }

        viewModel.tickHeartbeat()
        timer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            self?.viewModel.tickHeartbeat()
        }
    }

    @objc private func togglePopover(_ sender: AnyObject?) {
        guard let button = statusItem.button else { return }
        if popover.isShown {
            popover.performClose(sender)
        } else {
            popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            NSApplication.shared.activate(ignoringOtherApps: true)
        }
    }
}

// =============================================================================
// Entrypoint (`--headless-once` CLI Probe OR Menu Bar GUI App)
// =============================================================================

if CommandLine.arguments.contains("--headless-once") {
    let obs = MacOSCollectorEngine.shared.captureSnapshot(enrichBrowser: false)
    let encoder = JSONEncoder()
    if let jsonData = try? encoder.encode(obs),
       let jsonStr = String(data: jsonData, encoding: .utf8) {
        print(jsonStr)
    }
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
