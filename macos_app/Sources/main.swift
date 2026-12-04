import ApplicationServices
import Cocoa
import CoreGraphics
import CoreServices
import Foundation
import SwiftUI

// =============================================================================
// LifeAnalytics.app — Clean-Room Native macOS Menu Bar Agent (v5.0 UX Polish)
//
// Highlights:
// 1. Official `AEDeterminePermissionToAutomateTarget` non-blocking permission probe
//    (eliminating 0.45s osascript timeout traps so macOS "Allow" dialogs never get killed!)
// 2. Smart `AXTitle` browser title cleaning & domain inference even before Automation
// 3. 1-Click `requestAllMacOSPermissions()` inside both the SwiftUI Menu Bar Popover
//    AND remotely triggerable from the Web Dashboard (`http://127.0.0.1:8501`)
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
    let automation_status: String
    let supported_browsers_count: Int
    let timestamp: String
}

final class MacOSCollectorEngine {
    static let shared = MacOSCollectorEngine()
    private var deniedAutomationBundles: Set<String> = []
    private var isPromptingPermissions: Bool = false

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
                let digits = String(out[range]).filter(\.isNumber)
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
                let parts = String(out[r]).split(separator: "\"")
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

    /// Official macOS TCC check via `AEDeterminePermissionToAutomateTarget`.
    /// When `askUser == false`, returns instantly without popping or killing consent dialogs:
    ///   0 (`noErr`) -> granted
    ///   -1744 (`errAEEventWouldRequireUserConsent`) -> needs_consent
    ///   -1743 (`errAEEventNotPermitted`) -> denied
    func checkAutomationPermission(bundleID: String, askUser: Bool) -> OSStatus {
        guard !bundleID.isEmpty, let data = bundleID.data(using: .utf8) else {
            return OSStatus(paramErr)
        }
        var targetDesc = AEAddressDesc()
        let createErr: OSErr = data.withUnsafeBytes { rawBuf in
            guard let base = rawBuf.baseAddress else { return OSErr(paramErr) }
            return AECreateDesc(DescType(typeApplicationBundleID), base, data.count, &targetDesc)
        }
        guard createErr == noErr else { return OSStatus(createErr) }
        defer { AEDisposeDesc(&targetDesc) }

        return AEDeterminePermissionToAutomateTarget(
            &targetDesc,
            AEEventClass(kCoreEventClass),
            AEEventID(kAEGetData),
            askUser
        )
    }

    func overallAutomationStatus(preferredBundleID: String = "") -> String {
        if !preferredBundleID.isEmpty && BrowserRegistry.allSupportedBundleIDs.contains(preferredBundleID) {
            let st = checkAutomationPermission(bundleID: preferredBundleID, askUser: false)
            if st == noErr { return "granted" }
            if st == -1743 { return "denied" }
            if st == -1744 { return "needs_consent" }
        }

        let runningBrowsers = NSWorkspace.shared.runningApplications.compactMap { app -> String? in
            guard let bid = app.bundleIdentifier, BrowserRegistry.allSupportedBundleIDs.contains(bid) else {
                return nil
            }
            return bid
        }
        if runningBrowsers.isEmpty {
            return "granted_or_idle"
        }

        var sawNeedsConsent = false
        var sawDenied = false
        for bid in runningBrowsers {
            let st = checkAutomationPermission(bundleID: bid, askUser: false)
            if st == noErr {
                return "granted"
            } else if st == -1743 {
                sawDenied = true
            } else if st == -1744 {
                sawNeedsConsent = true
            }
        }
        if sawDenied { return "denied" }
        if sawNeedsConsent { return "needs_consent" }
        return "needs_consent"
    }

    /// Smart `AXTitle` fallback: strips browser suffixes and infers known domains when URL Automation isn't granted yet.
    func inferBrowserContextFromAXTitle(_ rawAXTitle: String) -> (cleanTitle: String, inferredDomain: String) {
        guard !rawAXTitle.isEmpty else { return ("", "") }
        var title = rawAXTitle

        // Strip trailing Chrome/Brave/Edge profile suffixes and browser names
        let browserPatterns = [
            #" - Audio playing - Google Chrome.*$"#,
            #" - Google Chrome.*$"#,
            #" - Brave.*$"#,
            #" - Microsoft Edge.*$"#,
            #" - Arc.*$"#,
            #" - Vivaldi.*$"#,
            #" - Opera.*$"#,
            #" — Safari.*$"#,
            #" - Safari.*$"#,
        ]
        for pat in browserPatterns {
            if let r = title.range(of: pat, options: .regularExpression) {
                title.removeSubrange(r)
            }
        }
        title = title.trimmingCharacters(in: .whitespacesAndNewlines)

        let lower = title.lowercased()
        var inferred = ""
        let domainHints: [(markers: [String], domain: String)] = [
            (["- youtube", "youtube"], "youtube.com"),
            (["github", "pull request", "issues ·"], "github.com"),
            (["chatgpt"], "chatgpt.com"),
            (["claude"], "claude.ai"),
            (["coursera"], "coursera.org"),
            (["leetcode"], "leetcode.com"),
            (["kaggle"], "kaggle.com"),
            (["stack overflow", "stackoverflow"], "stackoverflow.com"),
            (["google docs", "google tài liệu"], "docs.google.com"),
            (["lifeanalytics"], "localhost:8501"),
            (["facebook"], "facebook.com"),
            (["tiktok"], "tiktok.com"),
            (["instagram"], "instagram.com"),
            (["netflix"], "netflix.com"),
            (["reddit"], "reddit.com"),
            (["zalo"], "chat.zalo.me"),
        ]
        for item in domainHints {
            if item.markers.contains(where: { lower.contains($0) }) {
                inferred = item.domain
                break
            }
        }
        return (title, inferred)
    }

    func openSystemSettingsPane(_ anchor: String) {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?\(anchor)") {
            NSWorkspace.shared.open(url)
        }
    }

    /// 1-Click Official Permission Requester (Accessibility + Browser Automation + System Settings Jump).
    func requestAllMacOSPermissions(completion: (() -> Void)? = nil) {
        guard !isPromptingPermissions else { return }
        isPromptingPermissions = true
        deniedAutomationBundles.removeAll()

        DispatchQueue.main.async {
            let promptKey = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
            let trusted = AXIsProcessTrustedWithOptions([promptKey: true] as CFDictionary)
            if !trusted {
                self.openSystemSettingsPane("Privacy_Accessibility")
            }
        }

        DispatchQueue.global(qos: .userInitiated).async {
            defer {
                self.isPromptingPermissions = false
                DispatchQueue.main.async { completion?() }
            }

            let runningSet = Set(
                NSWorkspace.shared.runningApplications.compactMap { $0.bundleIdentifier }
            )
            let priorityOrder = [
                "com.google.Chrome",
                "com.apple.Safari",
                "company.thebrowser.Browser",
                "com.brave.Browser",
                "com.microsoft.edgemac",
            ]
            var targets: [String] = priorityOrder.filter { runningSet.contains($0) }
            for bid in BrowserRegistry.allSupportedBundleIDs where runningSet.contains(bid) && !targets.contains(bid) {
                targets.append(bid)
            }

            var anyDeniedOrNeedsSettings = targets.isEmpty
            for bid in targets {
                let status = self.checkAutomationPermission(bundleID: bid, askUser: true)
                if status == -1743 {
                    anyDeniedOrNeedsSettings = true
                } else {
                    // Execute a harmless AppleEvent with NO premature kill timeout so macOS registers the switch
                    let scriptSrc = """
                    tell application id "\(bid)"
                        count of windows
                    end tell
                    """
                    var errDict: NSDictionary?
                    let appleScript = NSAppleScript(source: scriptSrc)
                    _ = appleScript?.executeAndReturnError(&errDict)
                    if errDict != nil {
                        anyDeniedOrNeedsSettings = true
                    }
                }
            }

            if anyDeniedOrNeedsSettings {
                DispatchQueue.main.async {
                    self.openSystemSettingsPane("Privacy_Automation")
                }
            }
        }
    }

    func queryBrowserActiveTab(bundleID: String) -> (domain: String, title: String, url: String, status: String) {
        guard !bundleID.isEmpty, BrowserRegistry.allSupportedBundleIDs.contains(bundleID) else {
            return ("", "", "", "not_browser")
        }
        if deniedAutomationBundles.contains(bundleID) {
            return ("", "", "", "denied")
        }

        let perm = checkAutomationPermission(bundleID: bundleID, askUser: false)
        if perm == -1744 {
            return ("", "", "", "needs_consent")
        }
        if perm == -1743 {
            deniedAutomationBundles.insert(bundleID)
            return ("", "", "", "denied")
        }
        if perm != noErr {
            return ("", "", "", "unavailable")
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
        } else {
            script = """
            tell application id "\(bundleID)"
                if (count of windows) > 0 then
                    return (URL of active tab of front window) & "|||" & (title of active tab of front window)
                end if
            end tell
            """
        }

        guard let out = runOsascript(script: script, timeoutSec: 2.0) else {
            return ("", "", "", "granted")
        }
        let parts = out.components(separatedBy: "|||")
        guard parts.count >= 2 else { return ("", "", "", "granted") }
        let rawURL = parts[0].trimmingCharacters(in: .whitespacesAndNewlines)
        let tabTitle = parts[1].trimmingCharacters(in: .whitespacesAndNewlines)
        let host = (URL(string: rawURL)?.host ?? "").lowercased()
        let cleanDomain = host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
        return (cleanDomain, tabTitle, rawURL, "granted")
    }

    func redirectDistractingBrowserTab(bundleID: String, blockedDomain: String) {
        guard BrowserRegistry.allSupportedBundleIDs.contains(bundleID),
              checkAutomationPermission(bundleID: bundleID, askUser: false) == noErr else { return }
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
        _ = runOsascript(script: script, timeoutSec: 2.0)
        NSSound.beep()
    }

    private func runOsascript(script: String, timeoutSec: TimeInterval) -> String? {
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
        let axTrusted = AXIsProcessTrusted()

        var domain = ""
        let rawAXTitle = readFocusedAXWindowTitle(pid: pid)
        var title = rawAXTitle
        var url = ""
        var autoStatus = overallAutomationStatus(preferredBundleID: bundleID)

        if BrowserRegistry.allSupportedBundleIDs.contains(bundleID) {
            if enrichBrowser {
                let tabInfo = queryBrowserActiveTab(bundleID: bundleID)
                domain = tabInfo.domain
                if !tabInfo.title.isEmpty { title = tabInfo.title }
                url = tabInfo.url
                autoStatus = tabInfo.status
            }
            // Smart AXTitle fallback whenever AppleScript URL isn't available yet
            if domain.isEmpty && !rawAXTitle.isEmpty {
                let fallback = inferBrowserContextFromAXTitle(rawAXTitle)
                if !fallback.cleanTitle.isEmpty { title = fallback.cleanTitle }
                if !fallback.inferredDomain.isEmpty { domain = fallback.inferredDomain }
            }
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
            ax_trusted: axTrusted,
            automation_status: autoStatus,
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
    @Published var axTrusted: Bool = AXIsProcessTrusted()
    @Published var automationStatus: String = "needs_consent"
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
    @Published var selectedBlockLevel: Int = 1
    @Published var pausedUntil: Date? = nil

    @Published var aiHeadline: String = "Đang đồng bộ gợi ý AI thời gian thực..."
    @Published var aiSuggestion: String = "Mở IDE hoặc tài liệu học tập để nhận gợi ý hành động tự động."
    @Published var aiProvider: String = "rule_fallback"

    let backendURL = ProcessInfo.processInfo.environment["BACKEND_URL"] ?? "http://127.0.0.1:8000"
    var onStatusBarUpdate: ((String) -> Void)?

    var isPaused: Bool {
        if let until = pausedUntil, until > Date() { return true }
        return false
    }

    var automationGranted: Bool {
        automationStatus == "granted" || automationStatus == "granted_or_idle"
    }

    func requestPermissionsNow() {
        MacOSCollectorEngine.shared.requestAllMacOSPermissions { [weak self] in
            self?.tickHeartbeat()
        }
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
            DispatchQueue.main.async {
                self.axTrusted = snap.ax_trusted
                self.automationStatus = snap.automation_status
            }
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
            "ax_trusted": snap.ax_trusted,
            "automation_status": snap.automation_status,
            "timestamp": snap.timestamp,
        ]
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)

        URLSession.shared.dataTask(with: req) { data, resp, _ in
            guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let data = data,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }

            if let triggerPrompt = json["trigger_permission_prompt"] as? Bool, triggerPrompt {
                MacOSCollectorEngine.shared.requestAllMacOSPermissions { [weak self] in
                    self?.tickHeartbeat()
                }
            }

            if let ft = json["focustime"] as? [String: Any],
               let shouldBlock = ft["should_block"] as? Bool,
               shouldBlock,
               !snap.bundle_id.isEmpty {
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
            let nudge = root["live_ai_suggestion"] as? [String: Any] ?? [:]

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

                if let head = nudge["headline"] as? String, !head.isEmpty {
                    self.aiHeadline = head
                }
                if let sug = nudge["suggestion"] as? String, !sug.isEmpty {
                    self.aiSuggestion = sug
                }
                if let prov = nudge["provider"] as? String, !prov.isEmpty {
                    self.aiProvider = prov
                }
                self.refreshMenuBarTitle()
            }
        }.resume()
    }

    func refreshAISuggestionNow() {
        guard let url = URL(string: "\(backendURL)/api/v1/ai/refresh-live-suggestion") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 8.0
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let payload: [String: Any] = ["user_id": "local_user", "goal_hours": goalHours]
        req.httpBody = try? JSONSerialization.data(withJSONObject: payload)
        URLSession.shared.dataTask(with: req) { data, resp, _ in
            guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let data = data,
                  let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let nudge = root["live_ai_suggestion"] as? [String: Any] else { return }
            DispatchQueue.main.async {
                if let head = nudge["headline"] as? String { self.aiHeadline = head }
                if let sug = nudge["suggestion"] as? String { self.aiSuggestion = sug }
                if let prov = nudge["provider"] as? String { self.aiProvider = prov }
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
// Dark-Mode SwiftUI Popover View (360 x 560)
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
        VStack(alignment: .leading, spacing: 10) {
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

            // macOS Permissions Banner & 1-Click Auto-Grant Button
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) {
                    Text(vm.axTrusted ? "Accessibility: 🟢 Đã bật" : "Accessibility: 🟠 Cần bật")
                        .font(.system(size: 10, weight: .semibold))
                    Spacer()
                    Text(vm.automationGranted ? "URL Tab: 🟢 Đã bật" : "URL Tab: 🟠 Cần cấp quyền")
                        .font(.system(size: 10, weight: .semibold))
                }
                if !vm.axTrusted || !vm.automationGranted {
                    Button(action: { vm.requestPermissionsNow() }) {
                        Text("🔓 Cấp Quyền Đọc Tab Web & Cửa Sổ (Tự Mở Cài Đặt)")
                            .font(.system(size: 11, weight: .bold))
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 4)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(.orange)
                }
                HStack(spacing: 10) {
                    Button("⚙️ Mở Accessibility") {
                        MacOSCollectorEngine.shared.openSystemSettingsPane("Privacy_Accessibility")
                    }
                    Spacer()
                    Button("🌐 Mở Automation") {
                        MacOSCollectorEngine.shared.openSystemSettingsPane("Privacy_Automation")
                    }
                }
                .font(.system(size: 10))
            }
            .padding(8)
            .background(Color.white.opacity(0.06))
            .cornerRadius(10)

            // Currently Tracked Foreground App & Domain Card
            VStack(alignment: .leading, spacing: 5) {
                HStack {
                    Text(vm.liveDomain.isEmpty ? vm.liveApp : "\(vm.liveApp) · \(vm.liveDomain)")
                        .font(.system(size: 13, weight: .bold))
                        .lineLimit(1)
                    Spacer()
                    Text(vm.formatHMS(vm.liveStreakSec))
                        .font(.system(size: 13, weight: .heavy, design: .monospaced))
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
            .padding(9)
            .background(Color.white.opacity(0.06))
            .cornerRadius(10)

            // Proactive Real-Time AI Smart Suggest Card
            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    Text("🤖 AI Suggest · \(vm.aiProvider)")
                        .font(.system(size: 10, weight: .bold))
                        .foregroundColor(.cyan)
                    Spacer()
                    Button("🔄") {
                        vm.refreshAISuggestionNow()
                    }
                    .buttonStyle(.borderless)
                    .font(.system(size: 11))
                }
                Text(vm.aiHeadline)
                    .font(.system(size: 11.5, weight: .bold))
                    .lineLimit(2)
                Text(vm.aiSuggestion)
                    .font(.system(size: 10.5))
                    .foregroundColor(.secondary)
                    .lineLimit(3)
            }
            .padding(8)
            .background(Color.cyan.opacity(0.10))
            .cornerRadius(10)

            // Daily Goal Progress & Daily Review Metrics
            VStack(alignment: .leading, spacing: 7) {
                HStack {
                    Text("🎯 Focus Work: \(vm.formatMinutesSummary(vm.focusWorkSec)) / \(String(format: "%.1fh", vm.goalHours))")
                        .font(.system(size: 12, weight: .bold))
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
                            .font(.system(size: 20, weight: .heavy))
                            .foregroundColor(.green)
                        Text("Pulse (0-100)")
                            .font(.system(size: 10))
                            .foregroundColor(.secondary)
                    }
                    Spacer()
                    VStack(alignment: .leading) {
                        Text(String(format: "%.1f/hr", vm.distractionShiftsPerHr))
                            .font(.system(size: 14, weight: .bold))
                        Text("Distraction shifts")
                            .font(.system(size: 10))
                            .foregroundColor(.secondary)
                    }
                    Spacer()
                    VStack(alignment: .leading) {
                        Text(String(format: "%.1f/hr", vm.commShiftsPerHr))
                            .font(.system(size: 14, weight: .bold))
                        Text("Comm shifts")
                            .font(.system(size: 10))
                            .foregroundColor(.secondary)
                    }
                }
            }
            .padding(9)
            .background(Color.white.opacity(0.06))
            .cornerRadius(10)

            // 2-Level FocusTime Launcher
            VStack(alignment: .leading, spacing: 7) {
                Text("⚡ FocusTime Distraction Shield")
                    .font(.system(size: 12, weight: .bold))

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
                    .font(.system(size: 12, weight: .bold))
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 5)
                }
                .buttonStyle(.borderedProminent)
                .tint(vm.focusTimeActive ? .red : .blue)
            }
            .padding(9)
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
        .padding(12)
        .frame(width: 360, height: 620)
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

        popover.contentSize = NSSize(width: 360, height: 620)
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
