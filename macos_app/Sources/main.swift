import ApplicationServices
import Cocoa
import CoreGraphics
import CoreServices
import Foundation
import SwiftUI

// =============================================================================
// LifeAnalytics.app — Clean-Room Native macOS Menu Bar Agent (v7.0 Hyper-Focus)
//
// Highlights:
// 1. Sub-second (<0.6s) 2-Layer Hyper-Focus Distraction Blocker:
//    - Layer 1: Instant NSAppleScript/osascript tab redirect (Facebook, TikTok, Shorts...)
//    - Layer 2: Unbeatable Always-On-Top Full-Screen macOS Shield (`NSWindow.Level.screenSaver`)
// 2. Official `AEDeterminePermissionToAutomateTarget` + Smart `AXTitle` Fallback
// 3. 1-Click macOS Permissions + Proactive Real-Time OpenAI Suggestions in Menu Bar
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

struct HyperFocusRules {
    static let level1Domains: [String] = [
        "facebook.com",
        "fb.com",
        "m.facebook.com",
        "web.facebook.com",
        "tiktok.com",
        "instagram.com",
        "threads.net",
        "x.com",
        "twitter.com",
        "reddit.com",
        "netflix.com",
        "twitch.tv",
        "9gag.com",
        "chess.com",
        "lichess.org",
        "poki.com",
        "crazygames.com",
        "itch.io",
        "steampowered.com",
        "epicgames.com",
        "riotgames.com",
        "roblox.com",
        "miniclip.com",
        "shopee.vn",
        "lazada.vn",
    ]

    static let level1GameAndEntertainmentApps: [String] = [
        "chess",
        "com.apple.chess",
        "steam",
        "com.valvesoftware.steam",
        "epic games",
        "riot",
        "league",
        "valorant",
        "minecraft",
        "roblox",
        "battle.net",
        "geforcenow",
        "apple arcade",
        "com.apple.tv",
    ]

    static let level1TitleMarkers: [String] = [
        "facebook",
        "tiktok",
        "instagram",
        "threads",
        "netflix",
        "9gag",
        "chess.com",
        "lichess",
        "youtube shorts",
        "#shorts",
    ]

    static let level2CommDomains: [String] = [
        "messenger.com",
        "chat.zalo.me",
        "zalo.me",
        "web.telegram.org",
        "telegram.org",
        "discord.com",
    ]

    static let level2CommApps: [String] = [
        "zalo",
        "messenger",
        "telegram",
        "discord",
    ]

    static func matchBlockedTarget(
        snap: NativeObservation,
        blockLevel: Int,
        extraDomains: [String],
        extraApps: [String],
        dynamicTargets: Set<String>
    ) -> String? {
        if snap.bundle_id == "io.hungdata.LifeAnalytics" {
            return nil
        }
        let urlLower = snap.url.lowercased()
        let domLower = snap.domain.lowercased()
        let titleLower = snap.window_title.lowercased()
        let appLower = snap.app_name.lowercased()
        let bundleLower = snap.bundle_id.lowercased()
        let catLower = snap.app_category.lowercased()
        let isBrowser = BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id)

        // Never loop on already-redirected Shield URL or local LifeAnalytics dashboard
        if urlLower.contains("focustime_blocked=1")
            || domLower == "127.0.0.1"
            || domLower == "localhost"
            || titleLower.contains("lifeanalytics")
            || titleLower.contains("hyper focus đang bật") {
            return nil
        }

        // 1. Native macOS Game & Entertainment App Detection (`LSApplicationCategoryType` + Known/Custom Apps)
        if !isBrowser {
            if catLower.contains("game") || catLower.contains("entertainment") {
                return snap.app_name
            }
            for g in level1GameAndEntertainmentApps {
                if appLower == g || bundleLower == g || appLower.contains(g) || bundleLower.contains(g) {
                    return snap.app_name
                }
            }
            for customApp in extraApps where !customApp.isEmpty {
                let ca = customApp.lowercased()
                if appLower == ca || appLower.contains(ca) || bundleLower.contains(ca) {
                    return snap.app_name
                }
            }
            if dynamicTargets.contains(appLower) || (!bundleLower.isEmpty && dynamicTargets.contains(bundleLower)) {
                return snap.app_name
            }
        }

        // 2. Web & Browser Distractions (Domains, YouTube Shorts, Dynamic AI Targets, AXTitle Markers)
        if urlLower.contains("youtube.com/shorts") {
            return "youtube.com/shorts"
        }

        let allL1Domains = Set(level1Domains + extraDomains.map { $0.lowercased() }).union(dynamicTargets)
        if !domLower.isEmpty {
            for bd in allL1Domains where !bd.isEmpty {
                if domLower == bd || domLower.hasSuffix("." + bd) {
                    return domLower
                }
            }
        }

        for marker in level1TitleMarkers {
            if titleLower.contains(marker) {
                return domLower.isEmpty ? "\(snap.app_name) (\(marker.capitalized))" : domLower
            }
        }

        // 3. Strict Level 2: Comms & Chat Apps/Sites
        if blockLevel >= 2 {
            if !domLower.isEmpty {
                for cd in level2CommDomains {
                    if domLower == cd || domLower.hasSuffix("." + cd) {
                        return domLower
                    }
                }
            }
            for commApp in level2CommApps {
                if appLower.contains(commApp) {
                    return snap.app_name
                }
            }
        }

        return nil
    }
}

struct NativeObservation: Codable {
    let source: String
    let app_name: String
    let app_category: String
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

    func checkAutomationPermission(
        bundleID: String,
        askUser: Bool,
        eventID: AEEventID = AEEventID(kAEGetData)
    ) -> OSStatus {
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
            eventID,
            askUser
        )
    }

    /// Pre-warm `kAESetData` permission when starting Hyper-Focus so tab redirection is authorized.
    func prewarmSetURLPermissionsOnRunningBrowsers() {
        DispatchQueue.global(qos: .userInitiated).async {
            let running = NSWorkspace.shared.runningApplications.compactMap { $0.bundleIdentifier }
            for bid in running where BrowserRegistry.allSupportedBundleIDs.contains(bid) {
                _ = self.checkAutomationPermission(
                    bundleID: bid,
                    askUser: true,
                    eventID: AEEventID(kAESetData)
                )
            }
        }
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

    func inferBrowserContextFromAXTitle(_ rawAXTitle: String) -> (cleanTitle: String, inferredDomain: String) {
        guard !rawAXTitle.isEmpty else { return ("", "") }
        var title = rawAXTitle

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
            (["youtube shorts", "#shorts"], "youtube.com/shorts"),
            (["- youtube", "youtube"], "youtube.com"),
            (["github", "pull request", "issues ·"], "github.com"),
            (["chatgpt"], "chatgpt.com"),
            (["claude"], "claude.ai"),
            (["coursera"], "coursera.org"),
            (["quizlet"], "quizlet.com"),
            (["leetcode"], "leetcode.com"),
            (["kaggle"], "kaggle.com"),
            (["stack overflow", "stackoverflow"], "stackoverflow.com"),
            (["google docs", "google tài liệu"], "docs.google.com"),
            (["lifeanalytics"], "localhost:8501"),
            (["facebook"], "facebook.com"),
            (["tiktok"], "tiktok.com"),
            (["instagram"], "instagram.com"),
            (["threads"], "threads.net"),
            (["chess.com", "play chess"], "chess.com"),
            (["lichess"], "lichess.org"),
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
                _ = self.checkAutomationPermission(bundleID: bid, askUser: true, eventID: AEEventID(kAESetData))
                if status == -1743 {
                    anyDeniedOrNeedsSettings = true
                } else {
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

    /// Layer 1 Blocker: Redirects active tab via in-process `NSAppleScript` + `osascript` fallback
    /// WITHOUT gating on `checkAutomationPermission == noErr`!
    @discardableResult
    func redirectDistractingBrowserTab(bundleID: String, blockedDomain: String) -> Bool {
        guard BrowserRegistry.allSupportedBundleIDs.contains(bundleID) else { return false }
        let encoded = blockedDomain.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? blockedDomain
        let shieldURL = "http://127.0.0.1:8501/?focustime_blocked=1&domain=\(encoded)"
        let script: String
        if BrowserRegistry.webkitBundleIDs.contains(bundleID) {
            script = """
            tell application id "\(bundleID)"
                if (count of windows) > 0 then
                    set curU to URL of current tab of front window
                    if curU does not contain "focustime_blocked=1" then
                        set URL of current tab of front window to "\(shieldURL)"
                    end if
                end if
            end tell
            """
        } else {
            script = """
            tell application id "\(bundleID)"
                if (count of windows) > 0 then
                    set curU to URL of active tab of front window
                    if curU does not contain "focustime_blocked=1" then
                        set URL of active tab of front window to "\(shieldURL)"
                    end if
                end if
            end tell
            """
        }

        var errDict: NSDictionary?
        if let appleScript = NSAppleScript(source: script) {
            _ = appleScript.executeAndReturnError(&errDict)
            if errDict == nil {
                return true
            }
        }
        return runOsascript(script: script, timeoutSec: 2.0) != nil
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
        let appCategory: String = {
            guard let bURL = frontApp?.bundleURL,
                  let cat = Bundle(url: bURL)?.object(forInfoDictionaryKey: "LSApplicationCategoryType") as? String else {
                return ""
            }
            return cat
        }()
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
            app_category: appCategory,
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
// Layer 2 Blocker: Always-On-Top Full-Screen Native macOS Hyper-Focus Shield
// =============================================================================

struct HyperFocusShieldOverlayView: View {
    @ObservedObject var vm: AgentViewModel
    let blockedTarget: String
    let onReturnToWork: () -> Void
    let onEmergencyStop: () -> Void

    var body: some View {
        ZStack {
            LinearGradient(
                colors: [
                    Color(red: 0.16, green: 0.03, blue: 0.06),
                    Color(red: 0.05, green: 0.08, blue: 0.16),
                ],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            .ignoresSafeArea()

            VStack(spacing: 22) {
                Text("🛡️")
                    .font(.system(size: 76))

                Text(
                    blockedTarget.contains(".")
                        ? "HYPER FOCUS ĐANG BẬT — ĐÃ CHẶN TRANG XAO NHÃNG: \(blockedTarget)!"
                        : "HYPER FOCUS ĐANG BẬT — ĐÃ KHÓA ỨNG DỤNG / GAME: \(blockedTarget)!"
                )
                    .font(.system(size: 27, weight: .black))
                    .foregroundColor(Color(red: 0.99, green: 0.65, blue: 0.65))
                    .multilineTextAlignment(.center)

                HStack(spacing: 16) {
                    Text("🚫 Mục tiêu vừa chặn: \(blockedTarget)")
                        .font(.system(size: 16, weight: .bold))
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(Color.red.opacity(0.28))
                        .cornerRadius(999)

                    Text("⏱ Còn lại: \(vm.formatHMS(Double(vm.focusTimeRemainingSec)))")
                        .font(.system(size: 16, weight: .heavy, design: .monospaced))
                        .foregroundColor(.yellow)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(Color.white.opacity(0.10))
                        .cornerRadius(999)

                    Text("🛡️ Đã chặn \(max(1, vm.blockedAttempts)) lần xao nhãng")
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(.cyan)
                }

                Text("Mỗi lần chuyển sang mạng xã hội làm tiêu tốn ~23 phút để não bộ lấy lại trạng thái Deep Flow.\nHãy đóng tab xao nhãng và quay lại hoàn thành mục tiêu ngay lúc này!")
                    .font(.system(size: 16))
                    .foregroundColor(.white.opacity(0.88))
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 680)

                Button(action: onReturnToWork) {
                    Text("🚀 Đóng Tab Xao Nhãng & Quay Lại Học / Code Ngay")
                        .font(.system(size: 18, weight: .heavy))
                        .foregroundColor(.black)
                        .padding(.horizontal, 34)
                        .padding(.vertical, 16)
                        .background(Color(red: 0.06, green: 0.82, blue: 0.54))
                        .cornerRadius(14)
                }
                .buttonStyle(.plain)
                .padding(.top, 8)

                Button(action: onEmergencyStop) {
                    Text("Tắt Hyper Focus khẩn cấp")
                        .font(.system(size: 12, weight: .medium))
                        .foregroundColor(.white.opacity(0.55))
                        .underline()
                }
                .buttonStyle(.plain)
                .padding(.top, 14)
            }
            .padding(42)
        }
        .preferredColorScheme(.dark)
    }
}

final class HyperFocusShieldController {
    static let shared = HyperFocusShieldController()
    private var shieldWindow: NSWindow?
    private(set) var isVisible: Bool = false

    func presentShield(
        blockedTarget: String,
        offendingBundleID: String,
        offendingPID: pid_t,
        vm: AgentViewModel
    ) {
        DispatchQueue.main.async {
            let screenFrame = NSScreen.main?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
            if self.shieldWindow == nil {
                let win = NSWindow(
                    contentRect: screenFrame,
                    styleMask: [.borderless],
                    backing: .buffered,
                    defer: false
                )
                win.level = .screenSaver
                win.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
                win.isOpaque = false
                win.backgroundColor = NSColor.black.withAlphaComponent(0.94)
                win.isReleasedWhenClosed = false
                self.shieldWindow = win
            } else {
                self.shieldWindow?.setFrame(screenFrame, display: true)
            }

            let root = HyperFocusShieldOverlayView(
                vm: vm,
                blockedTarget: blockedTarget,
                onReturnToWork: {
                    self.dismissAndReturnToProductiveWork(
                        offendingBundleID: offendingBundleID,
                        offendingPID: offendingPID,
                        blockedTarget: blockedTarget,
                        vm: vm
                    )
                },
                onEmergencyStop: {
                    self.dismissShield()
                    vm.stopFocusTimeNow()
                }
            )
            self.shieldWindow?.contentView = NSHostingView(rootView: root)
            self.shieldWindow?.makeKeyAndOrderFront(nil)
            NSApplication.shared.activate(ignoringOtherApps: true)
            if !self.isVisible {
                if let sound = NSSound(named: NSSound.Name("Funk")) {
                    sound.play()
                } else {
                    NSSound.beep()
                }
            }
            self.isVisible = true
        }
    }

    func dismissShield() {
        DispatchQueue.main.async {
            self.shieldWindow?.orderOut(nil)
            self.isVisible = false
        }
    }

    private func dismissAndReturnToProductiveWork(
        offendingBundleID: String,
        offendingPID: pid_t,
        blockedTarget: String,
        vm: AgentViewModel
    ) {
        vm.markShieldGraceCooldown(seconds: 2.5)
        dismissShield()

        DispatchQueue.global(qos: .userInitiated).async {
            if BrowserRegistry.allSupportedBundleIDs.contains(offendingBundleID) {
                _ = MacOSCollectorEngine.shared.redirectDistractingBrowserTab(
                    bundleID: offendingBundleID,
                    blockedDomain: blockedTarget
                )
            } else if offendingPID > 0 {
                DispatchQueue.main.async {
                    NSRunningApplication(processIdentifier: offendingPID)?.hide()
                }
            }

            DispatchQueue.main.async {
                if let safeApp = vm.lastProductiveApp, !safeApp.isTerminated {
                    safeApp.activate()
                } else if let url = URL(string: "http://127.0.0.1:8501") {
                    NSWorkspace.shared.open(url)
                }
            }
        }
    }
}

// =============================================================================
// Observable ViewModel Driving Menu Bar, 0.6s Hyper-Focus Enforcer & Popover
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
    @Published var activeBlockLevel: Int = 1
    @Published var blockedAttempts: Int = 0
    @Published var serverBlockedDomains: [String] = HyperFocusRules.level1Domains
    @Published var serverBlockedApps: [String] = ["Chess", "Steam", "Epic Games Launcher", "Roblox", "Minecraft", "TV"]
    @Published var dynamicBlockedTargets: Set<String> = []
    @Published var selectedMinutes: Int = 30
    @Published var selectedBlockLevel: Int = 1
    @Published var pausedUntil: Date? = nil

    @Published var aiHeadline: String = "Đang đồng bộ gợi ý AI thời gian thực..."
    @Published var aiSuggestion: String = "Mở IDE hoặc tài liệu học tập để nhận gợi ý hành động tự động."
    @Published var aiProvider: String = "rule_fallback"

    let backendURL = ProcessInfo.processInfo.environment["BACKEND_URL"] ?? "http://127.0.0.1:8000"
    var onStatusBarUpdate: ((String) -> Void)?
    var lastProductiveApp: NSRunningApplication?
    private let guardQueue = DispatchQueue(label: "io.hungdata.LifeAnalytics.hyperfocus.guard")
    private var isGuardRunning: Bool = false
    private var graceCooldownUntil: Date = .distantPast

    var isPaused: Bool {
        if let until = pausedUntil, until > Date() { return true }
        return false
    }

    var automationGranted: Bool {
        automationStatus == "granted" || automationStatus == "granted_or_idle"
    }

    func markShieldGraceCooldown(seconds: TimeInterval) {
        graceCooldownUntil = Date().addingTimeInterval(seconds)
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
            HyperFocusShieldController.shared.dismissShield()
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
            onStatusBarUpdate?("🛡️ \(formatHMS(Double(focusTimeRemainingSec)))")
        } else if backendOnline {
            onStatusBarUpdate?("⚡ \(Int(pulseScore.rounded()))")
        } else {
            onStatusBarUpdate?("⚡ LifeAnalytics")
        }
    }

    /// Sub-second (<0.6s) local Hyper-Focus enforcer — catches Facebook/TikTok immediately!
    func tickFastHyperFocusGuard() {
        if !focusTimeActive || isPaused {
            if HyperFocusShieldController.shared.isVisible {
                HyperFocusShieldController.shared.dismissShield()
            }
            if let front = NSWorkspace.shared.frontmostApplication,
               front.bundleIdentifier != "io.hungdata.LifeAnalytics" {
                lastProductiveApp = front
            }
            return
        }

        if Date() < graceCooldownUntil || HyperFocusShieldController.shared.isVisible {
            return
        }

        guard !isGuardRunning else { return }
        isGuardRunning = true
        let blkLevel = activeBlockLevel
        let extraDoms = serverBlockedDomains
        let extraApps = serverBlockedApps
        let dynTargets = dynamicBlockedTargets

        guardQueue.async { [weak self] in
            defer { self?.isGuardRunning = false }
            guard let self = self else { return }
            let snap = MacOSCollectorEngine.shared.captureSnapshot(enrichBrowser: true)

            if let matchedTarget = HyperFocusRules.matchBlockedTarget(
                snap: snap,
                blockLevel: blkLevel,
                extraDomains: extraDoms,
                extraApps: extraApps,
                dynamicTargets: dynTargets
            ) {
                let isBrowser = BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id)
                if isBrowser && !snap.bundle_id.isEmpty {
                    _ = MacOSCollectorEngine.shared.redirectDistractingBrowserTab(
                        bundleID: snap.bundle_id,
                        blockedDomain: matchedTarget
                    )
                }
                DispatchQueue.main.async {
                    if !isBrowser && snap.pid > 0 {
                        NSRunningApplication(processIdentifier: snap.pid)?.hide()
                    }
                    self.blockedAttempts += 1
                    HyperFocusShieldController.shared.presentShield(
                        blockedTarget: matchedTarget,
                        offendingBundleID: snap.bundle_id,
                        offendingPID: snap.pid,
                        vm: self
                    )
                }
                self.recordBlockedAttemptOnServer(target: matchedTarget)
            } else if snap.bundle_id != "io.hungdata.LifeAnalytics" {
                DispatchQueue.main.async {
                    if let front = NSWorkspace.shared.frontmostApplication,
                       front.bundleIdentifier == snap.bundle_id && !BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id) {
                        self.lastProductiveApp = front
                    }
                }
            }
        }
    }

    private func recordBlockedAttemptOnServer(target: String) {
        guard let url = URL(string: "\(backendURL)/api/v1/focustime/record-block") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 1.5
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(
            withJSONObject: ["user_id": "local_user", "blocked_target": target]
        )
        URLSession.shared.dataTask(with: req).resume()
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
            "app_category": snap.app_category,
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
               snap.bundle_id != "io.hungdata.LifeAnalytics" {
                let targetName = snap.domain.isEmpty ? snap.app_name : snap.domain
                let isBrowser = BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id)
                if isBrowser && !snap.bundle_id.isEmpty {
                    _ = MacOSCollectorEngine.shared.redirectDistractingBrowserTab(
                        bundleID: snap.bundle_id,
                        blockedDomain: targetName
                    )
                }
                DispatchQueue.main.async {
                    self.dynamicBlockedTargets.insert(targetName.lowercased())
                    if !isBrowser && snap.pid > 0 {
                        NSRunningApplication(processIdentifier: snap.pid)?.hide()
                    }
                    if !HyperFocusShieldController.shared.isVisible {
                        HyperFocusShieldController.shared.presentShield(
                            blockedTarget: targetName,
                            offendingBundleID: snap.bundle_id,
                            offendingPID: snap.pid,
                            vm: self
                        )
                    }
                }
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
                let wasActive = self.focusTimeActive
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
                self.activeBlockLevel = (ft["block_level"] as? Int) ?? 1
                if let srvAttempts = ft["blocked_attempts"] as? Int {
                    self.blockedAttempts = max(self.blockedAttempts, srvAttempts)
                }
                if let bdoms = ft["blocked_domains"] as? [String], !bdoms.isEmpty {
                    self.serverBlockedDomains = bdoms
                }
                if let bapps = ft["blocked_apps"] as? [String], !bapps.isEmpty {
                    self.serverBlockedApps = bapps
                }

                if !wasActive && self.focusTimeActive {
                    MacOSCollectorEngine.shared.prewarmSetURLPermissionsOnRunningBrowsers()
                } else if wasActive && !self.focusTimeActive {
                    self.dynamicBlockedTargets.removeAll()
                    HyperFocusShieldController.shared.dismissShield()
                }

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

    func stopFocusTimeNow() {
        focusTimeActive = false
        focusTimeRemainingSec = 0
        dynamicBlockedTargets.removeAll()
        refreshMenuBarTitle()
        guard let url = URL(string: "\(backendURL)/api/v1/focustime/stop") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: ["user_id": "local_user"])
        URLSession.shared.dataTask(with: req) { _, _, _ in
            self.fetchLiveStatus()
        }.resume()
    }

    func toggleFocusTime() {
        if focusTimeActive {
            stopFocusTimeNow()
            return
        }
        // Optimistic instant local activation + prewarm set-URL permission!
        focusTimeActive = true
        focusTimeRemainingSec = selectedMinutes * 60
        activeBlockLevel = selectedBlockLevel
        refreshMenuBarTitle()
        MacOSCollectorEngine.shared.prewarmSetURLPermissionsOnRunningBrowsers()

        guard let url = URL(string: "\(backendURL)/api/v1/focustime/start") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let payload: [String: Any] = [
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
// Dark-Mode SwiftUI Popover View (360 x 620)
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
            HStack {
                Text(vm.isPaused ? "⏸ Tracking Paused" : (vm.focusTimeActive ? "🛡️ Hyper Focus ON" : "🟢 Live Tracking (2s)"))
                    .font(.system(size: 12, weight: .bold))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(vm.focusTimeActive ? Color.red.opacity(0.28) : Color.blue.opacity(0.25))
                    .cornerRadius(999)
                Spacer()
                Text(vm.backendOnline ? "API Online" : "API Offline")
                    .font(.system(size: 11))
                    .foregroundColor(vm.backendOnline ? .green : .orange)
            }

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
                    if vm.blockedAttempts > 0 {
                        Text("🛡️ Đã chặn \(vm.blockedAttempts)")
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundColor(.red)
                    }
                }
            }
            .padding(9)
            .background(Color.white.opacity(0.06))
            .cornerRadius(10)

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

            VStack(alignment: .leading, spacing: 7) {
                Text("🛡️ Hyper Focus Shield (Chặn cứng Facebook, TikTok, MXH)")
                    .font(.system(size: 12, weight: .bold))

                Picker("Duration", selection: $vm.selectedMinutes) {
                    Text("15m").tag(15)
                    Text("30m").tag(30)
                    Text("50m").tag(50)
                }
                .pickerStyle(.segmented)

                Picker("Level", selection: $vm.selectedBlockLevel) {
                    Text("Standard (-2 MXH)").tag(1)
                    Text("Strict (-2 & -1 Chat)").tag(2)
                }
                .pickerStyle(.segmented)

                Button(action: { vm.toggleFocusTime() }) {
                    Text(
                        vm.focusTimeActive
                            ? "⏹ Dừng Hyper Focus (\(vm.formatHMS(Double(vm.focusTimeRemainingSec))))"
                            : "🛡️ Bật \(vm.selectedMinutes)m Hyper Focus"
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
// NSApplicationDelegate Managing Menu Bar, 2.0s Heartbeat & 0.6s Hyper-Focus Guard
// =============================================================================

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private let popover = NSPopover()
    private let viewModel = AgentViewModel()
    private var heartbeatTimer: Timer?
    private var guardTimer: Timer?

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
        heartbeatTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            self?.viewModel.tickHeartbeat()
        }
        guardTimer = Timer.scheduledTimer(withTimeInterval: 0.6, repeats: true) { [weak self] _ in
            self?.viewModel.tickFastHyperFocusGuard()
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
