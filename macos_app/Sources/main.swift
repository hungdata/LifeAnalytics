import ApplicationServices
import Cocoa
import CommonCrypto
import CoreAudio
import CoreGraphics
import CoreServices
import Foundation
import SwiftUI

/// Server endpoints & shared secret. Resolution order: `defaults write io.hungdata.LifeAnalytics <key> <value>`
/// -> environment variable -> cloud production default. Lets fresh installs connect seamlessly out of the box.
enum LifeConfig {
    static let defaultBackendURL = "https://lifeanalytics-api.onrender.com"
    static let defaultDashboardURL = "https://deep-work-time.streamlit.app"
    static let defaultSafeReturnURL = "https://www.google.com"

    private static func setting(_ defaultsKey: String, env envKey: String, fallback: String) -> String {
        if let v = UserDefaults.standard.string(forKey: defaultsKey)?.trimmingCharacters(in: .whitespacesAndNewlines),
           !v.isEmpty {
            return v
        }
        if let v = ProcessInfo.processInfo.environment[envKey]?.trimmingCharacters(in: .whitespacesAndNewlines),
           !v.isEmpty {
            return v
        }
        return fallback
    }

    private static func stripSlash(_ s: String) -> String {
        s.hasSuffix("/") ? String(s.dropLast()) : s
    }

    static var backendURL: String { stripSlash(setting("backendURL", env: "BACKEND_URL", fallback: defaultBackendURL)) }
    static var dashboardURL: String {
        stripSlash(setting("dashboardURL", env: "STREAMLIT_DASHBOARD_URL", fallback: defaultDashboardURL))
    }
    static var dashboardHost: String { (URL(string: dashboardURL)?.host ?? "").lowercased() }
    static var safeReturnURL: String {
        stripSlash(setting("safeReturnURL", env: "LIFE_SAFE_RETURN_URL", fallback: defaultSafeReturnURL))
    }
    static var safeReturnHost: String {
        let h = (URL(string: safeReturnURL)?.host ?? "google.com").lowercased()
        return h.hasPrefix("www.") ? String(h.dropFirst(4)) : h
    }
    static var apiKey: String { setting("apiKey", env: "LIFE_API_KEY", fallback: "") }
    static var deviceToken: String { setting("deviceToken", env: "LIFE_DEVICE_TOKEN", fallback: "") }
    static var userEmail: String { setting("userEmail", env: "LIFE_USER_EMAIL", fallback: "") }
    static var userDisplayName: String { setting("userDisplayName", env: "LIFE_USER_NAME", fallback: "") }
    static var isPaired: Bool { !deviceToken.isEmpty || !apiKey.isEmpty }

    /// Resolve optional local `OPENAI_API_KEY` from UserDefaults, environment, or git-ignored workspace `.env`
    /// so client-side AI YouTube fallback works seamlessly even before a cloud backend redeploy.
    static var openAIKey: String {
        let direct = setting("openAIKey", env: "OPENAI_API_KEY", fallback: "")
        if !direct.isEmpty { return direct }
        let home = FileManager.default.homeDirectoryForCurrentUser
        let candidates = [
            home.appendingPathComponent("Desktop/Life_analysis/.env"),
            URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent(".env"),
        ]
        for fileURL in candidates {
            guard let content = try? String(contentsOf: fileURL, encoding: .utf8) else { continue }
            for rawLine in content.components(separatedBy: .newlines) {
                let line = rawLine.trimmingCharacters(in: .whitespacesAndNewlines)
                guard line.hasPrefix("OPENAI_API_KEY=") else { continue }
                var val = String(line.dropFirst("OPENAI_API_KEY=".count)).trimmingCharacters(in: .whitespacesAndNewlines)
                if (val.hasPrefix("\"") && val.hasSuffix("\"")) || (val.hasPrefix("'") && val.hasSuffix("'")) {
                    val = String(val.dropFirst().dropLast())
                }
                if val.hasPrefix("sk-") && val.count > 16 {
                    return val
                }
            }
        }
        return ""
    }

    /// Attach `Authorization: Bearer` for scoped user/device tokens (`la_dev_...` / `la_sess_...`) or `X-API-Key`.
    static func authorize(_ req: inout URLRequest) {
        let token = !deviceToken.isEmpty ? deviceToken : apiKey
        guard !token.isEmpty else { return }
        if token.hasPrefix("la_dev_") || token.hasPrefix("la_sess_") {
            req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        } else {
            req.setValue(token, forHTTPHeaderField: "X-API-Key")
        }
    }
}

// =============================================================================
// LifeAnalytics.app — Clean-Room Native macOS Menu Bar Agent (v7.0 Hyper-Focus)
//
// Highlights:
// 1. Sub-second (<0.6s) 2-Layer Hyper-Focus Distraction Blocker:
//    - Layer 1: Instant NSAppleScript/osascript tab redirect (Facebook, TikTok, Shorts...)
//    - Layer 2: Non-locking Floating macOS Shield Card (`ShieldPanelWindow` @ `.floating` level)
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

    static let mixedYouTubeHosts: Set<String> = [
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
    ]

    enum YouTubeLocalVerdict: Equatable {
        case allowNavigation
        case allowStudy
        case blockDistraction(String)
        case ambiguous
    }

    static let youtubeStudySignals: [String] = [
        "lộ trình", "toán", "giải tích", "vi phân", "tích phân", "đạo hàm", "ma trận", "jacobian",
        "định thức", "vector", "phương trình", "chuỗi số", "biến đổi", "định lý", "hàm số", "cực trị",
        "lượng giác", "logarit", "số phức", "tổ hợp", "đồ thị", "đại số", "rời rạc", "xác suất",
        "thống kê", "hình học", "vật lý", "hóa học", "hoá học", "sinh học", "lịch sử", "địa lý",
        "ngữ văn", "kinh tế", "tài chính", "kế toán", "triết học", "pháp luật", "y khoa", "giải phẫu",
        "lập trình", "thuật toán", "cấu trúc dữ liệu", "khoa học máy tính", "công nghệ thông tin",
        "trí tuệ nhân tạo", "học máy", "khoa học dữ liệu", "mạng máy tính", "hệ điều hành",
        "cơ sở dữ liệu", "an toàn thông tin", "bài giảng", "giáo trình", "khóa học", "khoá học",
        "chuyên đề", "ôn thi", "luyện thi", "giải đề", "chữa đề", "đề thi", "bài tập", "hướng dẫn",
        "kiến thức", "khoa học", "nghiên cứu", "tài liệu", "phương pháp học", "tự học", "học tiếng",
        "tiếng anh", "tiếng nhật", "tiếng trung", "tiếng hàn", "ngữ pháp", "từ vựng", "ielts", "toeic",
        "toefl", "jlpt", "hsk", "topik", "sat", "python", "javascript", "typescript", "java", "c++",
        "c#", "golang", "rust", "swift", "kotlin", "sql", "postgresql", "mongodb", "docker",
        "kubernetes", "linux", "git", "github", "fastapi", "django", "react", "nextjs", "next.js",
        "nodejs", "node.js", "flutter", "aws", "algorithm", "data structure", "system design",
        "machine learning", "deep learning", "neural network", "linear algebra", "calculus",
        "discrete math", "statistics", "probability", "physics", "chemistry", "biology", "economics",
        "lecture", "tutorial", "course", "full course", "crash course", "lesson", "seminar", "workshop",
        "documentary", "study with me", "pomodoro", "lofi study", "nhạc học bài", "nhạc tập trung",
        "mit opencourseware", "stanford", "harvard", "cs50", "3blue1brown", "freecodecamp", "fireship",
        "khan academy", "veritasium", "ted-ed", "coursera", "udemy", "28tech", "howkteam", "f8 official",
        "vietjack", "hocmai", "vuihoc", "tuyensinh247", "unity", "unreal engine", "godot", "pygame",
        "gamedev", "game development", "lập trình game", "blender", "drone", "arduino", "esp32",
        "raspberry pi", "robotics", "iot",
    ]

    static let youtubeGamingAndEntertainmentSignals: [String] = [
        "valorant", "league of legends", "liên minh huyền thoại", "lmht", "liên quân", "arena of valor",
        "tốc chiến", "wild rift", "pubg", "free fire", "genshin impact", "genshin", "honkai",
        "star rail", "wuthering waves", "zenless zone zero", "minecraft", "roblox", "cs:go",
        "counter-strike", "dota 2", "dota2", "elden ring", "black myth", "wukong", "gta 5", "gta v",
        "fc online", "fifa", "đấu trường chân lý", "fortnite", "apex legends", "overwatch", "warzone",
        "clash royale", "clash of clans", "brawl stars", "play together", "mobile legends", "naraka",
        "gameplay", "walkthrough", "playthrough", "let's play", "lets play", "speedrun", "leo rank",
        "thách đấu", "highlight game", "stream game", "livestream game", "trực tiếp game", "chơi game",
        "cày thuê", "gacha", "roll banner", "esports", "chung kết thế giới", "cktg", "mixigaming",
        "độ mixi", "cris devil gamer", "thầy giáo ba", "pewpew", "official mv", "music video",
        "karaoke", "nhạc remix", "vinahouse", "nonstop", "rap việt", "anh trai say hi",
        "anh trai vượt ngàn chông gai", "2 ngày 1 đêm", "running man", "phim hài", "danh hài",
        "thách thức danh hài", "faptv", "ghiền mì gõ", "kem xôi", "gameshow", "game show",
        "sân khấu hài", "tiểu phẩm hài", "clip hài", "video hài", "hài tết", "hài hước",
        "nhịn cười", "cười xỉu", "sitcom", "web drama", "nhạc chế", "parody", "trấn thành",
        "trường giang", "việt hương", "hoài linh", "lê dương bảo lâm", "mạc văn khoa", "huỳnh phương",
        "thái vũ", "vinh râu", "phim hành động", "phim ngôn tình", "phim chiếu rạp", "review phim",
        "tóm tắt phim", "tấu hài", "hài kịch", "hài độc thoại", "funny clip", "funny moments",
        "try not to laugh", "prank", "troll", "mukbang", "asmr eating", "showbiz", "drama", "scandal",
        "hóng biến", "tiktok dance", "tiktok compilation", "reaction video",
    ]

    static let youtubeDistractingGenres: Set<String> = [
        "entertainment", "comedy", "gaming", "film & animation", "music", "sports",
    ]

    static let youtubeEducationalGenres: Set<String> = [
        "education", "science & technology",
    ]

    static func isMixedYouTubeHost(_ rawDomain: String) -> Bool {
        let clean = rawDomain.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return mixedYouTubeHosts.contains(clean)
    }

    static func extractYouTubeSearchQuery(from rawURL: String) -> String {
        let trimmed = rawURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        let normalized = trimmed.contains("://") ? trimmed : "https://\(trimmed)"
        guard let comps = URLComponents(string: normalized) else { return "" }
        if let q = comps.queryItems?.first(where: { ["search_query", "q"].contains($0.name.lowercased()) })?.value {
            return q.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return ""
    }

    static func stripYouTubeChrome(from rawTitle: String) -> String {
        var s = rawTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        if let r = s.range(of: #"^\(\d+\)\s*"#, options: .regularExpression) {
            s.removeSubrange(r)
        }
        if let r = s.range(of: #"\s*[-\u2013\u2014]\s*YouTube.*$"#, options: [.regularExpression, .caseInsensitive]) {
            s.removeSubrange(r)
        }
        return s.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func evaluateYouTubeLink(
        url: String,
        domain: String,
        windowTitle: String,
        oembedTitle: String = "",
        oembedAuthor: String = "",
        genre: String = "",
        keywords: String = ""
    ) -> YouTubeLocalVerdict {
        let urlLower = url.lowercased()
        let domLower = domain.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let rawTitleLower = windowTitle.lowercased()

        if urlLower.contains("youtube.com/shorts")
            || urlLower.contains("youtu.be/shorts")
            || domLower == "youtube.com/shorts"
            || rawTitleLower.contains("#shorts")
            || rawTitleLower.contains("youtube shorts") {
            return .blockDistraction("youtube.com/shorts")
        }
        if domLower == "gaming.youtube.com" || urlLower.contains("gaming.youtube.com") {
            return .blockDistraction("gaming.youtube.com")
        }

        let vid = extractYouTubeVideoID(from: url)
        let searchQ = extractYouTubeSearchQuery(from: url).lowercased()
        let cleanTitle = stripYouTubeChrome(from: windowTitle).lowercased()
        let combined = [cleanTitle, oembedTitle.lowercased(), oembedAuthor.lowercased(), keywords.lowercased(), searchQ]
            .filter { !$0.isEmpty && $0 != "youtube" }
            .joined(separator: " ")

        if vid == nil && combined.isEmpty && genre.isEmpty {
            return .allowNavigation
        }

        let hasStudy = youtubeStudySignals.contains { combined.contains($0) }
        let hasGameOrEnt = youtubeGamingAndEntertainmentSignals.contains { combined.contains($0) }

        if hasStudy && !hasGameOrEnt {
            return .allowStudy
        }
        if hasGameOrEnt && !hasStudy {
            if let v = vid {
                return .blockDistraction("youtube.com/watch?v=\(v)")
            }
            return .blockDistraction("YouTube (Game / Giải trí)")
        }

        let genreLower = genre.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !genreLower.isEmpty {
            if youtubeEducationalGenres.contains(genreLower) {
                return .allowStudy
            }
            if youtubeDistractingGenres.contains(genreLower) && !hasStudy {
                if let v = vid {
                    return .blockDistraction("youtube.com/watch?v=\(v)")
                }
                return .blockDistraction("YouTube (Game / Giải trí)")
            }
        }

        if vid == nil {
            return .allowNavigation
        }
        return .ambiguous
    }

    static func extractYouTubeVideoID(from rawURL: String) -> String? {
        let trimmed = rawURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let normalized = trimmed.contains("://") ? trimmed : "https://\(trimmed)"
        guard let comps = URLComponents(string: normalized),
              let rawHost = comps.host?.lowercased() else {
            return nil
        }
        let host = rawHost.hasPrefix("www.") ? String(rawHost.dropFirst(4)) : rawHost
        guard host == "youtube.com" || host.hasSuffix(".youtube.com") || host == "youtu.be" else {
            return nil
        }
        let segments = comps.path.split(separator: "/").map(String.init)
        var candidate: String? = nil

        if host == "youtu.be", let first = segments.first {
            if first.lowercased() == "shorts", segments.count >= 2 {
                candidate = segments[1]
            } else {
                candidate = first
            }
        } else {
            if let vItem = comps.queryItems?.first(where: { $0.name.lowercased() == "v" })?.value, !vItem.isEmpty {
                candidate = vItem
            } else if segments.count >= 2,
                      ["shorts", "live", "embed", "v"].contains(segments[0].lowercased()) {
                candidate = segments[1]
            }
        }

        guard let vid = candidate, vid.count >= 6, vid.count <= 20 else { return nil }
        let allowed = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")
        guard vid.unicodeScalars.allSatisfy({ allowed.contains($0) }) else { return nil }
        return vid
    }

    /// Mirrors the backend's `is_target_snoozed`, so the local guard honours 2-minute exception passes.
    static func isSnoozed(snap: NativeObservation, matchedTarget: String, activeKeys: Set<String>) -> Bool {
        if activeKeys.isEmpty { return false }
        let hosts = [snap.domain, matchedTarget].map { raw -> String in
            let low = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return low.hasPrefix("www.") ? String(low.dropFirst(4)) : low
        }
        var names = Set(hosts + [snap.app_name.lowercased(), "__all__"])
        if let vid = extractYouTubeVideoID(from: snap.url) {
            names.insert("yt:v:\(vid.lowercased())")
        }
        return !names.isDisjoint(with: activeKeys)
            || activeKeys.contains { key in key.contains(".") && hosts.contains { $0.hasSuffix("." + key) } }
    }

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

        // Never loop on already-redirected Shield URL, safe search (Google), or local/cloud LifeAnalytics dashboard
        let dashHost = LifeConfig.dashboardHost
        let safeHost = LifeConfig.safeReturnHost
        if urlLower.contains("focustime_blocked=1")
            || domLower == "127.0.0.1"
            || domLower == "localhost"
            || (!dashHost.isEmpty && (domLower == dashHost || domLower.hasSuffix("." + dashHost)))
            || (!safeHost.isEmpty && (domLower == safeHost || domLower.hasSuffix("." + safeHost)))
            || domLower == "google.com"
            || domLower.hasSuffix(".google.com")
            || titleLower.contains("lifeanalytics")
            || titleLower.contains("deep-work-time")
            || titleLower.contains("hyper focus đang bật")
            || titleLower.contains("đã giữ nhịp")
            || titleLower.contains("đã giữ mạch") {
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

        // 2. Web & Browser Distractions (Domains, YouTube Shorts, Per-Video AI YouTube Targets, AXTitle Markers)
        if urlLower.contains("youtube.com/shorts")
            || urlLower.contains("youtu.be/shorts")
            || domLower == "youtube.com/shorts" {
            return "youtube.com/shorts"
        }
        if domLower == "gaming.youtube.com" || urlLower.contains("gaming.youtube.com") {
            return "gaming.youtube.com"
        }

        if isMixedYouTubeHost(domLower) {
            if titleLower.contains("#shorts") || titleLower.contains("youtube shorts") {
                return "youtube.com/shorts"
            }
            // Check per-video dynamic AI / custom blocklist FIRST before keyword rules
            if let vid = extractYouTubeVideoID(from: snap.url) {
                let vidLower = vid.lowercased()
                let customMatched = extraDomains.contains { rawItem in
                    let item = rawItem.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                    return !item.isEmpty && !isMixedYouTubeHost(item) && item.contains(vidLower)
                }
                if dynamicTargets.contains("yt:v:\(vidLower)") || customMatched {
                    return "youtube.com/watch?v=\(vid)"
                }
            } else if !titleLower.isEmpty && dynamicTargets.contains("yt:t:\(titleLower)") {
                return "YouTube (Game / Giải trí)"
            }
            let localVerdict = evaluateYouTubeLink(url: snap.url, domain: domLower, windowTitle: snap.window_title)
            if case .blockDistraction(let reasonTarget) = localVerdict {
                return reasonTarget
            }
            return nil
        }

        let allL1Domains = Set(level1Domains + extraDomains.map { $0.lowercased() })
            .union(dynamicTargets)
            .subtracting(mixedYouTubeHosts)
        if !domLower.isEmpty {
            for bd in allL1Domains where !bd.isEmpty && !bd.hasPrefix("yt:") {
                if domLower == bd || domLower.hasSuffix("." + bd) {
                    return domLower
                }
            }
        }

        if domLower.isEmpty {
            for marker in level1TitleMarkers {
                if titleLower.contains(marker) {
                    return "\(snap.app_name) (\(marker.capitalized))"
                }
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
    let is_audible: Bool
    let ax_trusted: Bool
    let automation_status: String
    let supported_browsers_count: Int
    let timestamp: String
}

struct YouTubeRichMetadata {
    let title: String
    let author: String
    let genre: String
    let keywords: String
}

final class YouTubeOEmbedResolver {
    static let shared = YouTubeOEmbedResolver()
    private var cache: [String: YouTubeRichMetadata] = [:]
    private let lock = NSLock()

    private static func firstRegexGroup(_ pattern: String, in text: String) -> String {
        guard let regex = try? NSRegularExpression(pattern: pattern, options: [.caseInsensitive]) else { return "" }
        let ns = text as NSString
        guard let match = regex.firstMatch(in: text, options: [], range: NSRange(location: 0, length: ns.length)),
              match.numberOfRanges >= 2 else { return "" }
        return ns.substring(with: match.range(at: 1))
            .replacingOccurrences(of: "\\u0026", with: "&")
            .replacingOccurrences(of: "&amp;", with: "&")
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    func resolveRich(videoID: String, timeoutSec: TimeInterval = 1.8) -> YouTubeRichMetadata {
        let key = videoID.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !key.isEmpty else {
            return YouTubeRichMetadata(title: "", author: "", genre: "", keywords: "")
        }

        lock.lock()
        if let hit = cache[key] {
            lock.unlock()
            return hit
        }
        lock.unlock()

        let watchURL = "https://www.youtube.com/watch?v=\(key)"
        var oembedTitle = ""
        var oembedAuthor = ""
        var pageGenre = ""
        var pageKeywords = ""

        let group = DispatchGroup()

        if let encoded = watchURL.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed),
           let endpoint = URL(string: "https://www.youtube.com/oembed?url=\(encoded)&format=json") {
            var req = URLRequest(url: endpoint)
            req.timeoutInterval = timeoutSec
            group.enter()
            URLSession.shared.dataTask(with: req) { data, resp, _ in
                defer { group.leave() }
                guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                      let data = data,
                      let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    return
                }
                oembedTitle = ((json["title"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                oembedAuthor = ((json["author_name"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            }.resume()
        }

        if let pageURL = URL(string: watchURL) {
            var pageReq = URLRequest(url: pageURL)
            pageReq.timeoutInterval = timeoutSec
            pageReq.setValue("Mozilla/5.0", forHTTPHeaderField: "User-Agent")
            pageReq.setValue("en-US,en;q=0.9", forHTTPHeaderField: "Accept-Language")
            group.enter()
            URLSession.shared.dataTask(with: pageReq) { data, resp, _ in
                defer { group.leave() }
                guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                      let data = data else { return }
                let slice = data.count > 350_000 ? data.prefix(350_000) : data[...]
                guard let html = String(data: Data(slice), encoding: .utf8) else { return }
                let g1 = Self.firstRegexGroup(#"itemprop="genre"\s+content="([^"]+)""#, in: html)
                let g2 = g1.isEmpty ? Self.firstRegexGroup(#""category"\s*:\s*"([^"]+)""#, in: html) : g1
                pageGenre = g2
                pageKeywords = String(Self.firstRegexGroup(#"<meta\s+name="keywords"\s+content="([^"]+)""#, in: html).prefix(260))
            }.resume()
        }

        _ = group.wait(timeout: .now() + timeoutSec + 0.25)
        let meta = YouTubeRichMetadata(
            title: oembedTitle,
            author: oembedAuthor,
            genre: pageGenre,
            keywords: pageKeywords
        )

        lock.lock()
        if cache.count >= 1024, let firstKey = cache.keys.first {
            cache.removeValue(forKey: firstKey)
        }
        cache[key] = meta
        lock.unlock()
        return meta
    }

    func resolve(videoID: String, timeoutSec: TimeInterval = 1.8) -> (title: String, author: String) {
        let rich = resolveRich(videoID: videoID, timeoutSec: timeoutSec)
        return (rich.title, rich.author)
    }
}

final class MacOSCollectorEngine {
    static let shared = MacOSCollectorEngine()
    private var deniedAutomationBundles: Set<String> = []
    private var isPromptingPermissions: Bool = false

    /// Detect whether any macOS audio output device is actively playing sound (lectures/videos).
    func isSystemAudioPlaying() -> Bool {
        var devicesAddr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDevices,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var propSize: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(
            AudioObjectID(kAudioObjectSystemObject),
            &devicesAddr,
            0,
            nil,
            &propSize
        ) == noErr, propSize > 0 else {
            return false
        }

        let count = Int(propSize) / MemoryLayout<AudioDeviceID>.size
        var devices = [AudioDeviceID](repeating: 0, count: count)
        guard AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject),
            &devicesAddr,
            0,
            nil,
            &propSize,
            &devices
        ) == noErr else {
            return false
        }

        for devID in devices where devID != 0 {
            var outStreamsAddr = AudioObjectPropertyAddress(
                mSelector: kAudioDevicePropertyStreams,
                mScope: kAudioDevicePropertyScopeOutput,
                mElement: kAudioObjectPropertyElementMain
            )
            var streamSize: UInt32 = 0
            if AudioObjectGetPropertyDataSize(devID, &outStreamsAddr, 0, nil, &streamSize) != noErr || streamSize == 0 {
                continue
            }

            var runningAddr = AudioObjectPropertyAddress(
                mSelector: kAudioDevicePropertyDeviceIsRunningSomewhere,
                mScope: kAudioDevicePropertyScopeOutput,
                mElement: kAudioObjectPropertyElementMain
            )
            var isRunning: UInt32 = 0
            var runSize = UInt32(MemoryLayout<UInt32>.size)
            if AudioObjectGetPropertyData(devID, &runningAddr, 0, nil, &runSize, &isRunning) == noErr && isRunning != 0 {
                return true
            }
        }
        return false
    }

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
        let dashDomain = LifeConfig.dashboardHost.isEmpty ? "deep-work-time.streamlit.app" : LifeConfig.dashboardHost
        var inferred = ""
        let domainHints: [(markers: [String], domain: String)] = [
            (["deep-work-time", "hyper focus", "đã giữ nhịp", "đã giữ mạch", "focustime_blocked"], dashDomain),
            (["lifeanalytics"], "localhost:8501"),
            (["google docs", "google tài liệu"], "docs.google.com"),
            (["google search", "tìm trên google", "tìm kiếm trên google", "- google"], "google.com"),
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

        let promptAndCheckAX: () -> Bool = {
            let promptKey = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
            let trusted = AXIsProcessTrustedWithOptions([promptKey: true] as CFDictionary)
            if !trusted {
                self.openSystemSettingsPane("Privacy_Accessibility")
            }
            return trusted
        }

        let axInitiallyTrusted: Bool = Thread.isMainThread
            ? promptAndCheckAX()
            : DispatchQueue.main.sync(execute: promptAndCheckAX)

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

            var anyExplicitlyDenied = false
            for bid in targets {
                let status = self.checkAutomationPermission(bundleID: bid, askUser: true)
                _ = self.checkAutomationPermission(bundleID: bid, askUser: true, eventID: AEEventID(kAESetData))
                if status == -1743 {
                    anyExplicitlyDenied = true
                } else {
                    let scriptSrc = """
                    tell application id "\(bid)"
                        count of windows
                    end tell
                    """
                    var errDict: NSDictionary?
                    let appleScript = NSAppleScript(source: scriptSrc)
                    _ = appleScript?.executeAndReturnError(&errDict)
                    if let errNum = errDict?[NSAppleScript.errorNumber] as? Int, errNum == -1743 {
                        anyExplicitlyDenied = true
                    }
                }
            }

            // Never hijack System Settings away from Privacy_Accessibility when Accessibility is still needed
            if axInitiallyTrusted && anyExplicitlyDenied {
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

    func appleScriptEscaped(_ s: String) -> String {
        s.replacingOccurrences(of: "\\", with: "\\\\")
         .replacingOccurrences(of: "\"", with: "\\\"")
    }

    /// Layer 1 Blocker: Redirects active tab via thread-safe `osascript` (or main-thread `NSAppleScript`).
    @discardableResult
    func redirectBrowserTabToURL(
        bundleID: String,
        targetURL: String,
        skipIfURLContains: String?,
        onlyIfURLContains: String? = nil
    ) -> Bool {
        guard BrowserRegistry.allSupportedBundleIDs.contains(bundleID) else { return false }
        let escapedBid = appleScriptEscaped(bundleID)
        let escapedURL = appleScriptEscaped(targetURL)
        let tabProp = BrowserRegistry.webkitBundleIDs.contains(bundleID) ? "current tab" : "active tab"

        let script: String
        if let skip = skipIfURLContains, !skip.isEmpty {
            let escapedSkip = appleScriptEscaped(skip)
            if let mustContain = onlyIfURLContains, !mustContain.isEmpty {
                let escapedMust = appleScriptEscaped(mustContain)
                script = """
                tell application id "\(escapedBid)"
                    if (count of windows) > 0 then
                        set curU to URL of \(tabProp) of front window
                        if curU contains "\(escapedSkip)" then
                            return "already_safe"
                        else if curU contains "\(escapedMust)" then
                            set URL of \(tabProp) of front window to "\(escapedURL)"
                            return "redirected"
                        else
                            return "tab_changed"
                        end if
                    else
                        return "no_window"
                    end if
                end tell
                """
            } else {
                script = """
                tell application id "\(escapedBid)"
                    if (count of windows) > 0 then
                        set curU to URL of \(tabProp) of front window
                        if curU does not contain "\(escapedSkip)" then
                            set URL of \(tabProp) of front window to "\(escapedURL)"
                            return "redirected"
                        else
                            return "already_safe"
                        end if
                    else
                        return "no_window"
                    end if
                end tell
                """
            }
        } else {
            script = """
            tell application id "\(escapedBid)"
                if (count of windows) > 0 then
                    set URL of \(tabProp) of front window to "\(escapedURL)"
                    return "redirected"
                else
                    return "no_window"
                end if
            end tell
            """
        }

        if Thread.isMainThread {
            var errDict: NSDictionary?
            if let appleScript = NSAppleScript(source: script) {
                let result = appleScript.executeAndReturnError(&errDict)
                if errDict == nil {
                    let resStr = (result.stringValue ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                    return resStr == "redirected" || resStr == "already_safe"
                }
            }
        }
        guard let out = runOsascript(script: script, timeoutSec: 1.5) else {
            return false
        }
        let cleanOut = out.trimmingCharacters(in: .whitespacesAndNewlines)
        return cleanOut == "redirected" || cleanOut == "already_safe"
    }

    /// Layer 1 Blocker: Redirects distracting browser tab to the real `deep-work-time` cloud shield page.
    @discardableResult
    func redirectDistractingBrowserTab(
        bundleID: String,
        blockedDomain: String,
        onlyIfURLContains: String? = nil
    ) -> Bool {
        guard BrowserRegistry.allSupportedBundleIDs.contains(bundleID) else { return false }
        let encoded = blockedDomain.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? blockedDomain
        let shieldURL = "\(LifeConfig.dashboardURL)/?focustime_blocked=1&domain=\(encoded)"
        return redirectBrowserTabToURL(
            bundleID: bundleID,
            targetURL: shieldURL,
            skipIfURLContains: "focustime_blocked=1",
            onlyIfURLContains: onlyIfURLContains
        )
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
        let audible = isSystemAudioPlaying()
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
            is_audible: audible,
            ax_trusted: axTrusted,
            automation_status: autoStatus,
            supported_browsers_count: BrowserRegistry.allSupportedBundleIDs.count,
            timestamp: iso
        )
    }
}

// =============================================================================
// Daylight Chronometer Design System (Unified Native macOS Sheet Tokens)
// =============================================================================

struct DeepWorkTheme {
    static let air = Color(red: 0.969, green: 0.984, blue: 1.000)         // #F7FBFF
    static let surface = Color.white                                       // #FFFFFF
    static let well = Color(red: 0.965, green: 0.976, blue: 0.988)        // #F6F9FC
    static let glacier = Color(red: 0.933, green: 0.957, blue: 0.980)     // #EEF4FA
    static let line = Color(red: 0.882, green: 0.918, blue: 0.953)        // #E1EAF3
    static let hairline = Color(red: 0.925, green: 0.949, blue: 0.973)    // #ECF2F8
    static let ink = Color(red: 0.055, green: 0.118, blue: 0.180)         // #0E1E2E
    static let muted = Color(red: 0.357, green: 0.431, blue: 0.510)       // #5B6E82
    static let cobalt = Color(red: 0.114, green: 0.388, blue: 0.929)      // #1D63ED
    static let cobaltSoft = Color(red: 0.929, green: 0.957, blue: 1.000)  // #EDF4FF
    static let mint = Color(red: 0.075, green: 0.541, blue: 0.388)        // #138A63
    static let mintSoft = Color(red: 0.910, green: 0.969, blue: 0.945)    // #E8F7F1
    static let amber = Color(red: 0.788, green: 0.478, blue: 0.086)       // #C97A16
    static let amberSoft = Color(red: 0.996, green: 0.953, blue: 0.780)   // #FEF3C7
    static let coral = Color(red: 0.851, green: 0.176, blue: 0.294)       // #D92D4B
    static let coralSoft = Color(red: 1.000, green: 0.941, blue: 0.953)   // #FFF0F3
}

// =============================================================================
// Layer 2 Blocker: Non-Locking Floating macOS Hyper-Focus Shield Card
// =============================================================================

struct HyperFocusShieldOverlayView: View {
    @ObservedObject var vm: AgentViewModel
    let blockedTarget: String
    let onReturnToWork: () -> Void
    let onEmergencyStop: () -> Void

    @ViewBuilder
    private func cardContent(isCompact: Bool) -> some View {
        VStack(alignment: .leading, spacing: isCompact ? 11 : 18) {
            HStack(alignment: .center, spacing: 8) {
                Text("deep-work-time · Hyper Focus đang bật")
                    .font(.system(size: isCompact ? 11.5 : 12, weight: .semibold))
                    .foregroundColor(DeepWorkTheme.cobalt)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(DeepWorkTheme.cobaltSoft)
                    .cornerRadius(6)
                    .lineLimit(1)

                Text(
                    vm.focusTimeRemainingSec > 0
                        ? "Còn lại \(vm.formatHMS(Double(vm.focusTimeRemainingSec)))"
                        : "Phiên bảo vệ đang hoạt động"
                )
                    .font(.system(size: isCompact ? 11.5 : 12, weight: .semibold).monospacedDigit())
                    .foregroundColor(DeepWorkTheme.mint)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(DeepWorkTheme.mintSoft)
                    .cornerRadius(6)
                    .lineLimit(1)

                if !isCompact {
                    Text("Đã giữ \(max(1, vm.blockedAttempts)) lần")
                        .font(.system(size: 12, weight: .medium))
                        .foregroundColor(DeepWorkTheme.muted)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(DeepWorkTheme.glacier)
                        .cornerRadius(6)
                        .lineLimit(1)
                }

                Spacer(minLength: 4)

                Button(action: onReturnToWork) {
                    Text("✕")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(DeepWorkTheme.muted)
                        .frame(width: 26, height: 26)
                        .background(DeepWorkTheme.glacier)
                        .cornerRadius(6)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Đóng màn hình chắn")
            }

            if isCompact {
                Text("Đã giữ \(max(1, vm.blockedAttempts)) lần")
                    .font(.system(size: 11.5, weight: .medium))
                    .foregroundColor(DeepWorkTheme.muted)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(DeepWorkTheme.glacier)
                    .cornerRadius(6)
            }

            Text(
                blockedTarget.contains(".")
                    ? "Đã giữ mạch làm việc sâu trước \(blockedTarget)"
                    : "Đã tạm khóa ứng dụng giải trí \(blockedTarget)"
            )
            .font(.system(size: isCompact ? 19 : 25, weight: .semibold))
            .foregroundColor(DeepWorkTheme.ink)
            .lineLimit(isCompact ? 2 : 3)
            .fixedSize(horizontal: false, vertical: true)

            Text("Mỗi lần ngắt quãng sang mạng xã hội hoặc trò chơi khiến não bộ cần trung bình 23 phút để khôi phục độ sâu tập trung. Bấm \"Quay về\" để trở lại Google hoặc cửa sổ làm việc an toàn.")
                .font(.system(size: isCompact ? 12.5 : 14.5, weight: .regular))
                .foregroundColor(DeepWorkTheme.muted)
                .lineSpacing(isCompact ? 2.5 : 4)
                .fixedSize(horizontal: false, vertical: true)

            Text("Nhấn Esc hoặc bấm Quay về để thoát (không khóa chuyển ứng dụng).")
                .font(.system(size: isCompact ? 11.5 : 12.5, weight: .medium))
                .foregroundColor(DeepWorkTheme.muted)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: 12) {
                Button(action: onReturnToWork) {
                    Text("Quay về")
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(.white)
                        .padding(.horizontal, 22)
                        .padding(.vertical, isCompact ? 9 : 11)
                        .background(DeepWorkTheme.cobalt)
                        .cornerRadius(9)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)

                Button(action: onEmergencyStop) {
                    Text("Tắt Hyper Focus")
                        .font(.system(size: 13, weight: .medium))
                        .foregroundColor(DeepWorkTheme.muted)
                        .padding(.horizontal, 14)
                        .padding(.vertical, isCompact ? 9 : 11)
                        .background(DeepWorkTheme.glacier)
                        .cornerRadius(9)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            .padding(.top, isCompact ? 2 : 4)
        }
        .padding(isCompact ? 20 : 38)
        .frame(maxWidth: isCompact ? .infinity : 600, alignment: .leading)
        .background(DeepWorkTheme.surface)
        .overlay(
            RoundedRectangle(cornerRadius: 16)
                .stroke(DeepWorkTheme.line, lineWidth: 1)
        )
        .cornerRadius(16)
        .shadow(color: Color.black.opacity(0.06), radius: isCompact ? 12 : 24, x: 0, y: 6)
        .padding(isCompact ? 10 : 32)
    }

    var body: some View {
        GeometryReader { geo in
            let isCompact = geo.size.height <= 460 || geo.size.width <= 620
            ZStack {
                DeepWorkTheme.air
                    .ignoresSafeArea()
                cardContent(isCompact: isCompact)
            }
            .frame(width: geo.size.width, height: geo.size.height)
        }
        .preferredColorScheme(.light)
    }
}

final class ShieldPanelWindow: NSWindow {
    var onEscapeOrClose: (() -> Void)?

    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }

    override func cancelOperation(_ sender: Any?) {
        onEscapeOrClose?()
    }

    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 {
            onEscapeOrClose?()
            return
        }
        super.keyDown(with: event)
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        let flags = event.modifierFlags.intersection(.deviceIndependentFlagsMask)
        if event.keyCode == 53 || (flags.contains(.command) && event.charactersIgnoringModifiers?.lowercased() == "w") {
            onEscapeOrClose?()
            return true
        }
        return super.performKeyEquivalent(with: event)
    }
}

final class HyperFocusShieldController {
    static let shared = HyperFocusShieldController()
    static let cardSize = NSSize(width: 560, height: 390)

    private var shieldWindow: ShieldPanelWindow?
    private(set) var isVisible: Bool = false

    private init() {
        NotificationCenter.default.addObserver(
            forName: NSApplication.didChangeScreenParametersNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            guard let self = self, self.isVisible, let win = self.shieldWindow else { return }
            win.setContentSize(Self.cardSize)
            win.center()
        }
    }

    private func makeShieldWindow() -> ShieldPanelWindow {
        let win = ShieldPanelWindow(
            contentRect: NSRect(origin: .zero, size: Self.cardSize),
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        win.level = .floating
        win.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        win.isOpaque = false
        win.hasShadow = true
        win.isMovableByWindowBackground = false
        win.backgroundColor = NSColor(calibratedRed: 0.969, green: 0.984, blue: 1.0, alpha: 1.0)
        win.isReleasedWhenClosed = false
        return win
    }

    private func mountOverlay(
        on win: ShieldPanelWindow,
        blockedTarget: String,
        vm: AgentViewModel,
        onReturnToWork: @escaping () -> Void,
        onEmergencyStop: @escaping () -> Void
    ) {
        let root = HyperFocusShieldOverlayView(
            vm: vm,
            blockedTarget: blockedTarget,
            onReturnToWork: onReturnToWork,
            onEmergencyStop: onEmergencyStop
        )
        let hosting = NSHostingView(rootView: root.environment(\.colorScheme, .light))
        hosting.appearance = NSAppearance(named: .aqua)
        if #available(macOS 13.0, *) {
            hosting.sizingOptions = []
        }
        hosting.frame = NSRect(origin: .zero, size: Self.cardSize)
        hosting.autoresizingMask = [.width, .height]
        win.contentView = hosting
        win.onEscapeOrClose = onReturnToWork
        hosting.layoutSubtreeIfNeeded()
        win.setContentSize(Self.cardSize)
        win.center()
    }

    func buildShieldWindowForTesting(
        blockedTarget: String,
        vm: AgentViewModel,
        onReturnToWork: @escaping () -> Void,
        onEmergencyStop: @escaping () -> Void
    ) -> ShieldPanelWindow {
        let win = makeShieldWindow()
        mountOverlay(
            on: win,
            blockedTarget: blockedTarget,
            vm: vm,
            onReturnToWork: onReturnToWork,
            onEmergencyStop: onEmergencyStop
        )
        return win
    }

    func presentShield(
        blockedTarget: String,
        offendingBundleID: String,
        offendingPID: pid_t,
        vm: AgentViewModel
    ) {
        DispatchQueue.main.async {
            let win: ShieldPanelWindow
            if let existing = self.shieldWindow {
                win = existing
            } else {
                win = self.makeShieldWindow()
                self.shieldWindow = win
            }

            let returnAction: () -> Void = {
                self.dismissAndReturnToProductiveWork(
                    offendingBundleID: offendingBundleID,
                    offendingPID: offendingPID,
                    blockedTarget: blockedTarget,
                    vm: vm
                )
            }
            let stopAction: () -> Void = {
                self.dismissShield()
                vm.stopFocusTimeNow()
            }

            self.mountOverlay(
                on: win,
                blockedTarget: blockedTarget,
                vm: vm,
                onReturnToWork: returnAction,
                onEmergencyStop: stopAction
            )
            if !self.isVisible {
                NSApplication.shared.activate(ignoringOtherApps: true)
                if let sound = NSSound(named: NSSound.Name("Glass")) {
                    sound.play()
                } else {
                    NSSound.beep()
                }
            }
            win.makeKeyAndOrderFront(nil)
            self.isVisible = true
        }
    }

    func dismissShield() {
        let hideNow: () -> Void = {
            self.shieldWindow?.orderOut(nil)
            self.isVisible = false
        }
        if Thread.isMainThread {
            hideNow()
        } else {
            DispatchQueue.main.async(execute: hideNow)
        }
    }

    private func activateAppCleanly(_ app: NSRunningApplication?) {
        guard let app = app, !app.isTerminated else { return }
        if #available(macOS 14.0, *) {
            NSApplication.shared.yieldActivation(to: app)
            app.activate()
        } else {
            app.activate(options: .activateIgnoringOtherApps)
        }
    }

    private func dismissAndReturnToProductiveWork(
        offendingBundleID: String,
        offendingPID: pid_t,
        blockedTarget: String,
        vm: AgentViewModel
    ) {
        vm.markShieldGraceCooldown(seconds: 5.0)
        dismissShield()

        DispatchQueue.global(qos: .userInitiated).async {
            if BrowserRegistry.allSupportedBundleIDs.contains(offendingBundleID) {
                let redirected = MacOSCollectorEngine.shared.redirectBrowserTabToURL(
                    bundleID: offendingBundleID,
                    targetURL: LifeConfig.safeReturnURL,
                    skipIfURLContains: nil
                )
                DispatchQueue.main.async {
                    if redirected {
                        if offendingPID > 0 {
                            self.activateAppCleanly(NSRunningApplication(processIdentifier: offendingPID))
                        } else if let app = NSRunningApplication.runningApplications(withBundleIdentifier: offendingBundleID).first {
                            self.activateAppCleanly(app)
                        }
                    } else if let safeURL = URL(string: LifeConfig.safeReturnURL) {
                        NSWorkspace.shared.open(safeURL)
                    } else if let safeApp = vm.lastProductiveApp, !safeApp.isTerminated {
                        self.activateAppCleanly(safeApp)
                    }
                }
            } else {
                DispatchQueue.main.async {
                    if offendingPID > 0 {
                        NSRunningApplication(processIdentifier: offendingPID)?.hide()
                    }
                    if let safeApp = vm.lastProductiveApp,
                       !safeApp.isTerminated,
                       let bid = safeApp.bundleIdentifier,
                       !BrowserRegistry.allSupportedBundleIDs.contains(bid) {
                        self.activateAppCleanly(safeApp)
                    } else if let safeURL = URL(string: LifeConfig.safeReturnURL) {
                        NSWorkspace.shared.open(safeURL)
                    } else if let finder = NSRunningApplication.runningApplications(withBundleIdentifier: "com.apple.finder").first {
                        self.activateAppCleanly(finder)
                    }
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
    @Published var liveIsIdle: Bool = false
    @Published var liveApp: String = "Đang nhận diện cửa sổ..."
    @Published var liveDomain: String = ""
    @Published var liveCategory: String = "Neutral"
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
    private var approvedYouTubeVideos: Set<String> = []
    private var inFlightYouTubeVideos: Set<String> = []
    private let ytInspectLock = NSLock()
    @Published var selectedMinutes: Int = 30
    @Published var selectedBlockLevel: Int = 1
    @Published var pausedUntil: Date? = nil

    @Published var aiHeadline: String = "Sẵn sàng ghi nhận nhịp tập trung thực tế"
    @Published var aiSuggestion: String = "Mở trình soạn thảo mã hoặc tài liệu học tập để nhận gợi ý hành động tự động."
    @Published var aiProvider: String = "rule_fallback"

    @Published var isAuthenticated: Bool = LifeConfig.isPaired
    @Published var accountEmail: String = LifeConfig.userEmail
    @Published var accountName: String = LifeConfig.userDisplayName
    @Published var isPairingInProgress: Bool = false
    @Published var activePairCode: String = ""
    @Published var pairingStatusText: String = ""
    @Published var authUnauthorized: Bool = false

    private var activeClaimVerifier: String = ""
    private var activeClaimChallenge: String = ""
    private var pairPollTimer: Timer?
    private var pairPollTicks: Int = 0

    private static let categoryVI: [String: String] = [
        "Coding": "Lập trình",
        "Education": "Học tập",
        "Productivity": "Hiệu suất",
        "Neutral": "Trung tính",
        "Social Media": "Mạng xã hội",
        "Entertainment": "Giải trí",
        "Personal": "Cá nhân",
        "Other": "Khác",
    ]

    private static let paceVI: [String: String] = [
        "Goal met!": "Đạt mục tiêu ngày",
        "On pace": "Đúng tiến độ",
        "Tight pace": "Cần tăng nhịp",
    ]

    func localizedCategory(_ raw: String) -> String {
        Self.categoryVI[raw] ?? (raw.isEmpty ? "Trung tính" : raw)
    }

    func localizedPace(_ raw: String) -> String {
        if !backendOnline && focusWorkSec <= 0 {
            return "Chờ máy chủ"
        }
        return Self.paceVI[raw] ?? raw
    }

    var paceColor: Color {
        if !backendOnline && focusWorkSec <= 0 {
            return DeepWorkTheme.muted
        }
        if goalPaceMessage.lowercased().contains("tight") {
            return DeepWorkTheme.amber
        }
        return DeepWorkTheme.mint
    }

    var localizedAIProvider: String {
        aiProvider.lowercased().hasPrefix("openai")
            ? "Gợi ý trực tiếp từ OpenAI"
            : "Ghi chú nhịp làm việc"
    }

    func applyLocalObservationFallback(_ snap: NativeObservation) {
        liveIsIdle = snap.idle_seconds >= 120.0
        liveApp = snap.app_name.isEmpty ? "Màn hình chính macOS" : snap.app_name
        liveDomain = snap.domain
        let appL = snap.app_name.lowercased()
        let domL = snap.domain.lowercased()
        let catL = snap.app_category.lowercased()
        let combined = "\(appL) \(domL) \(snap.window_title.lowercased())"

        if (!BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id))
            && (catL.contains("game") || catL.contains("entertainment")) {
            liveLevel = -2
            liveCategory = "Entertainment"
        } else if ["facebook.com", "fb.com", "tiktok.com", "instagram.com", "threads.net", "reddit.com", "x.com", "twitter.com"]
            .contains(where: { !domL.isEmpty && (domL == $0 || domL.hasSuffix("." + $0)) }) {
            liveLevel = -2
            liveCategory = "Social Media"
        } else if ["netflix.com", "twitch.tv", "chess.com", "lichess.org", "youtube.com/shorts", "gaming.youtube.com"]
            .contains(where: { combined.contains($0) || snap.url.lowercased().contains($0) }) {
            liveLevel = -2
            liveCategory = "Entertainment"
        } else if HyperFocusRules.isMixedYouTubeHost(domL) {
            let ytStudy = ["lecture", "bài giảng", "giáo trình", "khóa học", "lập trình", "python", "algorithm", "thuật toán", "calculus", "giải tích", "linear algebra", "ielts", "toeic", "jlpt", "tutorial", "course", "ôn thi", "giải đề"]
            let ytGame = ["valorant", "league of legends", "liên minh", "liên quân", "minecraft", "roblox", "genshin", "gameplay", "stream game", "mixigaming", "official mv", "review phim", "phim hài", "#shorts"]
            if ytGame.contains(where: { combined.contains($0) }) && !ytStudy.contains(where: { combined.contains($0) }) {
                liveLevel = -2
                liveCategory = "Entertainment"
            } else if ytStudy.contains(where: { combined.contains($0) }) {
                liveLevel = 2
                liveCategory = "Education"
            } else {
                liveLevel = 0
                liveCategory = "Neutral"
            }
        } else if ["zalo", "messenger", "telegram", "discord"]
            .contains(where: { combined.contains($0) }) {
            liveLevel = -1
            liveCategory = "Social Media"
        } else if ["code", "cursor", "xcode", "pycharm", "intellij", "terminal", "iterm", "warp", "github.com", "gitlab.com", "leetcode.com"]
            .contains(where: { combined.contains($0) }) {
            liveLevel = 2
            liveCategory = "Coding"
        } else if ["coursera.org", "edx.org", "udemy.com", "kaggle.com", "arxiv.org"]
            .contains(where: { combined.contains($0) }) {
            liveLevel = 2
            liveCategory = "Education"
        } else if ["notion", "obsidian", "preview", "notes", "slack", "docs.google.com", "lifeanalytics", "127.0.0.1", "localhost"]
            .contains(where: { combined.contains($0) }) {
            liveLevel = 1
            liveCategory = "Productivity"
        } else {
            liveLevel = 0
            liveCategory = "Neutral"
        }
    }

    var backendURL: String { LifeConfig.backendURL }
    var onStatusBarUpdate: ((String, String) -> Void)?
    var onLayoutNeedsSync: (() -> Void)?
    var lastProductiveApp: NSRunningApplication?
    private let guardQueue = DispatchQueue(label: "io.hungdata.LifeAnalytics.hyperfocus.guard")
    private var isGuardRunning: Bool = false
    private var graceCooldownUntil: Date = .distantPast
    private var snoozedUntil: [String: Date] = [:]
    private var lastHeartbeatAt: Date = .distantPast
    private var activeSnoozeKeys: Set<String> {
        let now = Date()
        return Set(snoozedUntil.filter { $0.value > now }.keys)
    }

    private static func randomFriendlyPairCode() -> String {
        let chars = Array("ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
        var bytes = [UInt8](repeating: 0, count: 8)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        return String(bytes.map { chars[Int($0) % chars.count] })
    }

    private static func randomClaimVerifier() -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        return Data(bytes).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    private static func sha256Hex(_ input: String) -> String {
        let data = Data(input.utf8)
        var digest = [UInt8](repeating: 0, count: Int(CC_SHA256_DIGEST_LENGTH))
        data.withUnsafeBytes { rawBuf in
            _ = CC_SHA256(rawBuf.baseAddress, CC_LONG(data.count), &digest)
        }
        return digest.map { String(format: "%02x", $0) }.joined()
    }

    func formattedPairCode(_ code: String) -> String {
        let clean = code.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        if clean.count == 8 {
            return "\(clean.prefix(4))-\(clean.suffix(4))"
        }
        return clean
    }

    func beginGoogleBrowserPairing(openBrowser: Bool = true) {
        let reuseExisting = isPairingInProgress && !activePairCode.isEmpty && !activeClaimVerifier.isEmpty
        let code = reuseExisting ? activePairCode : Self.randomFriendlyPairCode()
        let verifier = reuseExisting ? activeClaimVerifier : Self.randomClaimVerifier()
        let challenge = reuseExisting ? activeClaimChallenge : Self.sha256Hex(verifier)
        let hostDev = (Host.current().localizedName ?? "MacBook").trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanDevName = hostDev.isEmpty ? "LifeAnalytics macOS" : "\(hostDev) (macOS)"

        activePairCode = code
        activeClaimVerifier = verifier
        activeClaimChallenge = challenge
        isPairingInProgress = true
        pairPollTicks = 0
        pairingStatusText = "Đang chờ bạn xác nhận Google trên trình duyệt..."
        onLayoutNeedsSync?()

        sendPairInit(pairCode: code, challenge: challenge, deviceName: cleanDevName)

        if openBrowser {
            var comps = URLComponents(string: LifeConfig.dashboardURL)
            var items = comps?.queryItems ?? []
            items.append(URLQueryItem(name: "pair", value: code))
            items.append(URLQueryItem(name: "ch", value: challenge))
            items.append(URLQueryItem(name: "device", value: cleanDevName))
            comps?.queryItems = items
            if let url = comps?.url {
                NSWorkspace.shared.open(url)
            }
        }

        pairPollTimer?.invalidate()
        pairPollTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            self?.pollPairClaim(deviceName: cleanDevName)
        }
    }

    func completeDeepLinkPairing(emailHint: String = "", nameHint: String = "") {
        stopPairingTimer()
        if !emailHint.isEmpty {
            UserDefaults.standard.set(emailHint, forKey: "userEmail")
            accountEmail = emailHint
        }
        if !nameHint.isEmpty {
            UserDefaults.standard.set(nameHint, forKey: "userDisplayName")
            accountName = nameHint
        }
        isAuthenticated = true
        authUnauthorized = false
        pairingStatusText = ""
        onLayoutNeedsSync?()
        tickHeartbeat()
    }

    func stopPairingTimer() {
        pairPollTimer?.invalidate()
        pairPollTimer = nil
        isPairingInProgress = false
    }

    func signOutAndResetAccount() {
        stopPairingTimer()
        UserDefaults.standard.removeObject(forKey: "deviceToken")
        UserDefaults.standard.removeObject(forKey: "apiKey")
        UserDefaults.standard.removeObject(forKey: "userEmail")
        UserDefaults.standard.removeObject(forKey: "userDisplayName")
        isAuthenticated = false
        authUnauthorized = false
        backendOnline = false
        focusTimeActive = false
        accountEmail = ""
        accountName = ""
        activePairCode = ""
        activeClaimVerifier = ""
        activeClaimChallenge = ""
        HyperFocusShieldController.shared.dismissShield()
        refreshMenuBarTitle()
        onLayoutNeedsSync?()
    }

    private func sendPairInit(pairCode: String, challenge: String, deviceName: String) {
        guard let url = URL(string: "\(backendURL)/api/v1/auth/pair-sessions/init") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 8.0
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(
            withJSONObject: [
                "pair_code": pairCode,
                "claim_challenge": challenge,
                "device_name": deviceName,
            ]
        )
        URLSession.shared.dataTask(with: req).resume()
    }

    private func pollPairClaim(deviceName: String) {
        guard isPairingInProgress, !activePairCode.isEmpty, !activeClaimVerifier.isEmpty else {
            stopPairingTimer()
            return
        }
        pairPollTicks += 1
        if pairPollTicks > 300 {
            stopPairingTimer()
            pairingStatusText = "Hết thời gian chờ (10 phút). Bấm 'Đăng nhập bằng Google' để thử lại."
            onLayoutNeedsSync?()
            return
        }
        // Re-send /init periodically in case Render Free tier was waking up when pairing started.
        if pairPollTicks % 6 == 0 {
            sendPairInit(pairCode: activePairCode, challenge: activeClaimChallenge, deviceName: deviceName)
        }
        guard let url = URL(string: "\(backendURL)/api/v1/auth/pair-sessions/claim") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 5.0
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(
            withJSONObject: [
                "pair_code": activePairCode,
                "claim_verifier": activeClaimVerifier,
            ]
        )
        URLSession.shared.dataTask(with: req) { [weak self] data, resp, _ in
            guard let self = self else { return }
            guard let http = resp as? HTTPURLResponse,
                  let data = data,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                return
            }
            DispatchQueue.main.async {
                if http.statusCode == 410 {
                    self.stopPairingTimer()
                    self.pairingStatusText = "Mã ghép nối đã hết hạn. Bấm nút bên trên để tạo lại."
                    self.onLayoutNeedsSync?()
                    return
                }
                let status = (json["status"] as? String) ?? ""
                if status == "approved", let tok = json["device_token"] as? String, !tok.isEmpty {
                    let email = (json["email"] as? String) ?? ""
                    let name = (json["display_name"] as? String) ?? ""
                    UserDefaults.standard.set(tok, forKey: "deviceToken")
                    UserDefaults.standard.set(tok, forKey: "apiKey")
                    self.completeDeepLinkPairing(emailHint: email, nameHint: name)
                }
            }
        }.resume()
    }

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
        if !isAuthenticated {
            onStatusBarUpdate?("circle.circle", " Đăng nhập")
        } else if isPaused {
            onStatusBarUpdate?("pause.circle", " Tạm dừng")
        } else if focusTimeActive && focusTimeRemainingSec > 0 {
            onStatusBarUpdate?("timer", " \(formatHMS(Double(focusTimeRemainingSec)))")
        } else if backendOnline && focusWorkSec >= 60 {
            onStatusBarUpdate?("circle.circle", " \(formatMinutesSummary(focusWorkSec))")
        } else {
            onStatusBarUpdate?("circle.circle", " LifeAnalytics")
        }
    }

    /// Sub-second (<0.6s) local Hyper-Focus enforcer — catches Facebook/TikTok immediately!
    func tickFastHyperFocusGuard() {
        if !focusTimeActive || isPaused {
            if HyperFocusShieldController.shared.isVisible {
                HyperFocusShieldController.shared.dismissShield()
            }
            if let front = NSWorkspace.shared.frontmostApplication,
               let bid = front.bundleIdentifier,
               bid != "io.hungdata.LifeAnalytics",
               !BrowserRegistry.allSupportedBundleIDs.contains(bid) {
                lastProductiveApp = front
            }
            return
        }

        if HyperFocusShieldController.shared.isVisible {
            if Date() < graceCooldownUntil || isGuardRunning {
                return
            }
            isGuardRunning = true
            let blkLevel = activeBlockLevel
            let extraDoms = serverBlockedDomains
            let extraApps = serverBlockedApps
            let dynTargets = dynamicBlockedTargets
            let snoozeKeys = activeSnoozeKeys
            guardQueue.async { [weak self] in
                defer { self?.isGuardRunning = false }
                guard let self = self else { return }
                let snap = MacOSCollectorEngine.shared.captureSnapshot(enrichBrowser: true)
                let matched = HyperFocusRules.matchBlockedTarget(
                    snap: snap,
                    blockLevel: blkLevel,
                    extraDomains: extraDoms,
                    extraApps: extraApps,
                    dynamicTargets: dynTargets
                )
                let allowed = matched.map {
                    HyperFocusRules.isSnoozed(snap: snap, matchedTarget: $0, activeKeys: snoozeKeys)
                } ?? true
                if snap.bundle_id != "io.hungdata.LifeAnalytics", allowed {
                    DispatchQueue.main.async {
                        HyperFocusShieldController.shared.dismissShield()
                        if matched == nil,
                           let front = NSWorkspace.shared.frontmostApplication,
                           front.bundleIdentifier == snap.bundle_id,
                           !BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id) {
                            self.lastProductiveApp = front
                        }
                    }
                }
            }
            return
        }

        if Date() < graceCooldownUntil {
            return
        }

        guard !isGuardRunning else { return }
        isGuardRunning = true
        let blkLevel = activeBlockLevel
        let extraDoms = serverBlockedDomains
        let extraApps = serverBlockedApps
        let dynTargets = dynamicBlockedTargets
        let snoozeKeys = activeSnoozeKeys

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
                if HyperFocusRules.isSnoozed(snap: snap, matchedTarget: matchedTarget, activeKeys: snoozeKeys) {
                    return
                }
                let isBrowser = BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id)
                var redirectSucceeded = false
                if isBrowser && !snap.bundle_id.isEmpty {
                    redirectSucceeded = MacOSCollectorEngine.shared.redirectDistractingBrowserTab(
                        bundleID: snap.bundle_id,
                        blockedDomain: matchedTarget
                    )
                }
                DispatchQueue.main.async {
                    if !isBrowser && snap.pid > 0 {
                        NSRunningApplication(processIdentifier: snap.pid)?.hide()
                    }
                    self.blockedAttempts += 1
                    if isBrowser && redirectSucceeded {
                        self.markShieldGraceCooldown(seconds: 1.2)
                        if HyperFocusShieldController.shared.isVisible {
                            HyperFocusShieldController.shared.dismissShield()
                        }
                    } else {
                        HyperFocusShieldController.shared.presentShield(
                            blockedTarget: matchedTarget,
                            offendingBundleID: snap.bundle_id,
                            offendingPID: snap.pid,
                            vm: self
                        )
                    }
                }
                self.recordBlockedAttemptOnServer(target: matchedTarget)
            } else if snap.bundle_id != "io.hungdata.LifeAnalytics" {
                if HyperFocusRules.isMixedYouTubeHost(snap.domain),
                   let ytVid = HyperFocusRules.extractYouTubeVideoID(from: snap.url) {
                    let vidLow = ytVid.lowercased()
                    self.ytInspectLock.lock()
                    let alreadyKnown = self.approvedYouTubeVideos.contains(vidLow)
                        || self.inFlightYouTubeVideos.contains(vidLow)
                        || dynTargets.contains("yt:v:\(vidLow)")
                    self.ytInspectLock.unlock()
                    if !alreadyKnown {
                        let quickVerdict = HyperFocusRules.evaluateYouTubeLink(
                            url: snap.url,
                            domain: snap.domain,
                            windowTitle: snap.window_title
                        )
                        if case .allowStudy = quickVerdict {
                            self.ytInspectLock.lock()
                            self.approvedYouTubeVideos.insert(vidLow)
                            self.ytInspectLock.unlock()
                        } else if case .ambiguous = quickVerdict {
                            self.inspectAmbiguousYouTubeVideoAsync(snap: snap, videoID: ytVid)
                        }
                    }
                }
                DispatchQueue.main.async {
                    // A pass is granted on the shield page: sync faster there than the 5s cloud cadence.
                    if snap.url.lowercased().contains("focustime_blocked=1"),
                       Date().timeIntervalSince(self.lastHeartbeatAt) >= 2.0 {
                        self.tickHeartbeat()
                    }
                    if let front = NSWorkspace.shared.frontmostApplication,
                       front.bundleIdentifier == snap.bundle_id && !BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id) {
                        self.lastProductiveApp = front
                    }
                }
            }
        }
    }

    /// Inspect an unfamiliar YouTube watch link via Backend `/api/v1/ai/classify-youtube`,
    /// OpenAI `gpt-4o-mini` fallback, and YouTube official `genre`/`keywords` metadata (once per `videoID`).
    private func inspectAmbiguousYouTubeVideoAsync(snap: NativeObservation, videoID: String) {
        let vidLow = videoID.lowercased()
        ytInspectLock.lock()
        if approvedYouTubeVideos.contains(vidLow) || inFlightYouTubeVideos.contains(vidLow) {
            ytInspectLock.unlock()
            return
        }
        inFlightYouTubeVideos.insert(vidLow)
        ytInspectLock.unlock()

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            defer {
                self?.ytInspectLock.lock()
                self?.inFlightYouTubeVideos.remove(vidLow)
                self?.ytInspectLock.unlock()
            }
            guard let self = self else { return }

            let richMeta = YouTubeOEmbedResolver.shared.resolveRich(videoID: videoID)
            var decidedShouldBlock: Bool? = nil

            // 1. Try Backend AI YouTube Classifier endpoint first
            if let clsURL = URL(string: "\(self.backendURL)/api/v1/ai/classify-youtube") {
                var req = URLRequest(url: clsURL)
                LifeConfig.authorize(&req)
                req.httpMethod = "POST"
                req.timeoutInterval = 3.5
                req.setValue("application/json", forHTTPHeaderField: "Content-Type")
                req.httpBody = try? JSONSerialization.data(
                    withJSONObject: [
                        "user_id": "local_user",
                        "url": snap.url,
                        "window_title": richMeta.title.isEmpty ? snap.window_title : richMeta.title,
                        "prefer_ai": true,
                    ]
                )
                let sem = DispatchSemaphore(value: 0)
                URLSession.shared.dataTask(with: req) { data, resp, _ in
                    defer { sem.signal() }
                    guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                          let data = data,
                          let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                          let blk = json["should_block_in_focustime"] as? Bool else {
                        return
                    }
                    decidedShouldBlock = blk
                }.resume()
                _ = sem.wait(timeout: .now() + 3.7)
            }

            // 2. Fallback to direct OpenAI `gpt-4o-mini` if Backend endpoint is not deployed yet
            if decidedShouldBlock == nil {
                let oaiKey = LifeConfig.openAIKey
                if !oaiKey.isEmpty, let oaiURL = URL(string: "https://api.openai.com/v1/chat/completions") {
                    let effTitle = richMeta.title.isEmpty ? snap.window_title : richMeta.title
                    let prompt = """
                    Phân loại video YouTube cho chế độ tập trung học tập (Hyper Focus).
                    URL: https://www.youtube.com/watch?v=\(videoID)
                    YouTube Genre: \(richMeta.genre)
                    Channel: \(richMeta.author)
                    Title: \(effTitle)
                    Keywords: \(richMeta.keywords)
                    Trả về JSON: {"should_block": true hoặc false, "productivity_level": 2 hoặc 0 hoặc -2}
                    (true / -2 nếu là chơi game, hài kịch, gameshow, phim, MV ca nhạc giải trí, drama, vlog giải trí; false / +2 nếu là học tập, bài giảng, toán, khoa học, lập trình, ngoại ngữ, kỹ thuật, nghiên cứu).
                    """
                    var req = URLRequest(url: oaiURL)
                    req.httpMethod = "POST"
                    req.timeoutInterval = 4.5
                    req.setValue("Bearer \(oaiKey)", forHTTPHeaderField: "Authorization")
                    req.setValue("application/json", forHTTPHeaderField: "Content-Type")
                    req.httpBody = try? JSONSerialization.data(
                        withJSONObject: [
                            "model": "gpt-4o-mini",
                            "temperature": 0.1,
                            "response_format": ["type": "json_object"],
                            "messages": [
                                ["role": "system", "content": "You are a precise YouTube study-vs-entertainment JSON classifier."],
                                ["role": "user", "content": prompt],
                            ],
                        ]
                    )
                    let sem = DispatchSemaphore(value: 0)
                    URLSession.shared.dataTask(with: req) { data, resp, _ in
                        defer { sem.signal() }
                        guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                              let data = data,
                              let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                              let choices = root["choices"] as? [[String: Any]],
                              let msg = choices.first?["message"] as? [String: Any],
                              let content = msg["content"] as? String,
                              let contentData = content.data(using: .utf8),
                              let parsed = try? JSONSerialization.jsonObject(with: contentData) as? [String: Any] else {
                            return
                        }
                        if let blk = parsed["should_block"] as? Bool {
                            decidedShouldBlock = blk
                        } else if let lvl = parsed["productivity_level"] as? Int {
                            decidedShouldBlock = (lvl <= -2)
                        }
                    }.resume()
                    _ = sem.wait(timeout: .now() + 4.7)
                }
            }

            // 3. Fallback to rich YouTube metadata (`genre` + `keywords` + `author` + `title`)
            if decidedShouldBlock == nil {
                let verdict = HyperFocusRules.evaluateYouTubeLink(
                    url: snap.url,
                    domain: snap.domain,
                    windowTitle: snap.window_title,
                    oembedTitle: richMeta.title,
                    oembedAuthor: richMeta.author,
                    genre: richMeta.genre,
                    keywords: richMeta.keywords
                )
                if case .blockDistraction = verdict {
                    decidedShouldBlock = true
                } else {
                    decidedShouldBlock = false
                }
            }

            guard decidedShouldBlock == true else {
                self.ytInspectLock.lock()
                self.approvedYouTubeVideos.insert(vidLow)
                self.ytInspectLock.unlock()
                return
            }

            let targetLabel = "youtube.com/watch?v=\(videoID)"
            DispatchQueue.main.async {
                self.dynamicBlockedTargets.insert("yt:v:\(vidLow)")
                guard self.focusTimeActive,
                      !self.isPaused,
                      Date() >= self.graceCooldownUntil else {
                    return
                }
                self.guardQueue.async {
                    let isBrowser = BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id)
                    var redirectSucceeded = false
                    if isBrowser && !snap.bundle_id.isEmpty {
                        redirectSucceeded = MacOSCollectorEngine.shared.redirectDistractingBrowserTab(
                            bundleID: snap.bundle_id,
                            blockedDomain: targetLabel,
                            onlyIfURLContains: videoID
                        )
                    }
                    if redirectSucceeded {
                        DispatchQueue.main.async {
                            self.blockedAttempts += 1
                            self.markShieldGraceCooldown(seconds: 1.2)
                        }
                        self.recordBlockedAttemptOnServer(target: targetLabel)
                    }
                }
            }
        }
    }

    private func recordBlockedAttemptOnServer(target: String) {
        guard let url = URL(string: "\(backendURL)/api/v1/focustime/record-block") else { return }
        var req = URLRequest(url: url)
        LifeConfig.authorize(&req)
        req.httpMethod = "POST"
        req.timeoutInterval = 3.0
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(
            withJSONObject: ["user_id": "local_user", "blocked_target": target]
        )
        URLSession.shared.dataTask(with: req).resume()
    }

    func tickHeartbeat() {
        if !isAuthenticated {
            refreshMenuBarTitle()
            return
        }
        if isPaused {
            refreshMenuBarTitle()
            return
        }
        lastHeartbeatAt = Date()
        DispatchQueue.global(qos: .utility).async {
            let snap = MacOSCollectorEngine.shared.captureSnapshot(enrichBrowser: true)
            DispatchQueue.main.async {
                let permChanged = (self.axTrusted != snap.ax_trusted) || (self.automationStatus != snap.automation_status)
                self.axTrusted = snap.ax_trusted
                self.automationStatus = snap.automation_status
                if !self.backendOnline {
                    self.applyLocalObservationFallback(snap)
                }
                if permChanged {
                    self.onLayoutNeedsSync?()
                }
            }
            self.sendHeartbeat(snap: snap) { [weak self] in
                self?.fetchLiveStatus(fallbackSnap: snap)
            }
        }
    }

    private func sendHeartbeat(snap: NativeObservation, completion: (() -> Void)? = nil) {
        guard let url = URL(string: "\(backendURL)/api/v1/live/heartbeat") else {
            completion?()
            return
        }
        var req = URLRequest(url: url)
        LifeConfig.authorize(&req)
        req.httpMethod = "POST"
        req.timeoutInterval = 4.0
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
            "is_audible": snap.is_audible,
            "ax_trusted": snap.ax_trusted,
            "automation_status": snap.automation_status,
            "timestamp": snap.timestamp,
        ]
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)

        URLSession.shared.dataTask(with: req) { data, resp, _ in
            defer { completion?() }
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
                let rawBaseTarget = (snap.domain.isEmpty ? snap.app_name : snap.domain)
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                let cleanLower = rawBaseTarget.lowercased()
                let dashHost = LifeConfig.dashboardHost
                let safeHost = LifeConfig.safeReturnHost
                let isSafeExempt = cleanLower.isEmpty
                    || cleanLower == "127.0.0.1"
                    || cleanLower == "localhost"
                    || cleanLower == "google.com"
                    || cleanLower.hasSuffix(".google.com")
                    || (!safeHost.isEmpty && (cleanLower == safeHost || cleanLower.hasSuffix("." + safeHost)))
                    || (!dashHost.isEmpty && (cleanLower == dashHost || cleanLower.hasSuffix("." + dashHost)))
                    || snap.url.lowercased().contains("focustime_blocked=1")
                if isSafeExempt {
                    return
                }

                let isMixedYT = HyperFocusRules.isMixedYouTubeHost(snap.domain)
                let ytVid = isMixedYT ? HyperFocusRules.extractYouTubeVideoID(from: snap.url) : nil
                let srvTarget = ((ft["blocked_target"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                let srvDynKey = ((ft["dynamic_block_key"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                let hasPerLinkServerEngine = (json["classification_source"] as? String) != nil || !srvTarget.isEmpty

                let targetName: String
                let dynKeyToInsert: String
                if isMixedYT {
                    var richMeta = YouTubeRichMetadata(title: "", author: "", genre: "", keywords: "")
                    if let vid = ytVid {
                        richMeta = YouTubeOEmbedResolver.shared.resolveRich(videoID: vid)
                    }
                    let localVerdict = HyperFocusRules.evaluateYouTubeLink(
                        url: snap.url,
                        domain: snap.domain,
                        windowTitle: snap.window_title,
                        oembedTitle: richMeta.title,
                        oembedAuthor: richMeta.author,
                        genre: richMeta.genre,
                        keywords: richMeta.keywords
                    )

                    // Never block YouTube navigation or confirmed study videos (even if an older cloud server lacks per-link AI)
                    switch localVerdict {
                    case .allowNavigation, .allowStudy:
                        return
                    case .ambiguous:
                        if !hasPerLinkServerEngine {
                            if let vid = ytVid {
                                self.inspectAmbiguousYouTubeVideoAsync(snap: snap, videoID: vid)
                            }
                            return
                        }
                    case .blockDistraction:
                        break
                    }

                    if !srvTarget.isEmpty && !HyperFocusRules.isMixedYouTubeHost(srvTarget) {
                        targetName = srvTarget
                    } else if case .blockDistraction(let localTarget) = localVerdict {
                        targetName = localTarget
                    } else if let vid = ytVid {
                        targetName = "youtube.com/watch?v=\(vid)"
                    } else {
                        targetName = "YouTube (Game / Giải trí)"
                    }
                    if !srvDynKey.isEmpty {
                        dynKeyToInsert = srvDynKey
                    } else if let vid = ytVid {
                        dynKeyToInsert = "yt:v:\(vid.lowercased())"
                    } else {
                        let cleanT = snap.window_title.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                        dynKeyToInsert = (!cleanT.isEmpty && cleanT != "youtube") ? "yt:t:\(cleanT)" : ""
                    }
                } else {
                    targetName = !srvTarget.isEmpty ? srvTarget : rawBaseTarget
                    dynKeyToInsert = cleanLower
                }

                let isBrowser = BrowserRegistry.allSupportedBundleIDs.contains(snap.bundle_id)
                DispatchQueue.main.async {
                    guard self.focusTimeActive,
                          !self.isPaused,
                          Date() >= self.graceCooldownUntil,
                          NSWorkspace.shared.frontmostApplication?.bundleIdentifier == snap.bundle_id else {
                        return
                    }
                    if !dynKeyToInsert.isEmpty && !HyperFocusRules.isMixedYouTubeHost(dynKeyToInsert) {
                        self.dynamicBlockedTargets.insert(dynKeyToInsert)
                    }
                    self.guardQueue.async {
                        var redirectSucceeded = false
                        if isBrowser && !snap.bundle_id.isEmpty {
                            redirectSucceeded = MacOSCollectorEngine.shared.redirectDistractingBrowserTab(
                                bundleID: snap.bundle_id,
                                blockedDomain: targetName,
                                onlyIfURLContains: ytVid
                            )
                        }
                        DispatchQueue.main.async {
                            guard self.focusTimeActive,
                                  !self.isPaused,
                                  Date() >= self.graceCooldownUntil,
                                  NSWorkspace.shared.frontmostApplication?.bundleIdentifier == snap.bundle_id else {
                                return
                            }
                            if !isBrowser && snap.pid > 0 {
                                NSRunningApplication(processIdentifier: snap.pid)?.hide()
                            }
                            if isBrowser && redirectSucceeded {
                                self.markShieldGraceCooldown(seconds: 1.2)
                            } else if isBrowser && isMixedYT && ytVid != nil {
                                // On YouTube, if redirect skipped because tab already switched to another study video, avoid stale shield
                                let currentSnap = MacOSCollectorEngine.shared.captureSnapshot(enrichBrowser: true)
                                if HyperFocusRules.extractYouTubeVideoID(from: currentSnap.url)?.lowercased() == ytVid?.lowercased()
                                    && !HyperFocusShieldController.shared.isVisible {
                                    HyperFocusShieldController.shared.presentShield(
                                        blockedTarget: targetName,
                                        offendingBundleID: snap.bundle_id,
                                        offendingPID: snap.pid,
                                        vm: self
                                    )
                                }
                            } else if !HyperFocusShieldController.shared.isVisible {
                                HyperFocusShieldController.shared.presentShield(
                                    blockedTarget: targetName,
                                    offendingBundleID: snap.bundle_id,
                                    offendingPID: snap.pid,
                                    vm: self
                                )
                            }
                        }
                    }
                }
            }
        }.resume()
    }

    private func fetchLiveStatus(fallbackSnap: NativeObservation? = nil) {
        guard let url = URL(string: "\(backendURL)/api/v1/live/status?user_id=local_user&goal_hours=\(goalHours)") else { return }
        var req = URLRequest(url: url)
        LifeConfig.authorize(&req)
        req.timeoutInterval = 4.0

        URLSession.shared.dataTask(with: req) { data, resp, _ in
            guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let data = data,
                  let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
                DispatchQueue.main.async {
                    self.backendOnline = false
                    if status == 401 {
                        self.authUnauthorized = true
                    }
                    if let snap = fallbackSnap {
                        self.applyLocalObservationFallback(snap)
                    }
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
                self.authUnauthorized = false
                let isTracking = (cur["is_tracking"] as? Bool) ?? false
                let srvApp = ((cur["app_name"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                if isTracking && !srvApp.isEmpty {
                    self.liveIsIdle = (cur["is_idle"] as? Bool) ?? false
                    self.liveApp = srvApp
                    self.liveDomain = (cur["domain"] as? String) ?? ""
                    self.liveCategory = (cur["category"] as? String) ?? "Neutral"
                    self.liveLevel = (cur["productivity_level"] as? Int) ?? 0
                    self.liveStreakSec = (cur["streak_sec"] as? Double) ?? 0
                } else if let snap = fallbackSnap {
                    self.applyLocalObservationFallback(snap)
                }

                self.pulseScore = (today["productivity_pulse"] as? Double) ?? 0
                self.focusWorkSec = (today["focus_work_sec"] as? Double) ?? 0
                self.goalPaceMessage = (today["goal_pace_message"] as? String) ?? "On pace"
                self.distractionShiftsPerHr = (today["distraction_shifts_per_hour"] as? Double) ?? 0
                self.commShiftsPerHr = (today["comm_shifts_per_hour"] as? Double) ?? 0
                self.focusSessionsCompleted = (today["focus_sessions_completed"] as? Int) ?? 0

                self.focusTimeActive = (ft["is_active"] as? Bool) ?? false
                self.focusTimeRemainingSec = (ft["remaining_sec"] as? Int) ?? 0
                self.activeBlockLevel = (ft["block_level"] as? Int) ?? 1
                if self.focusTimeActive {
                    self.selectedBlockLevel = self.activeBlockLevel
                    if let srvMin = ft["target_minutes"] as? Int, [15, 30, 50].contains(srvMin) {
                        self.selectedMinutes = srvMin
                    }
                }
                if let srvAttempts = ft["blocked_attempts"] as? Int {
                    self.blockedAttempts = max(self.blockedAttempts, srvAttempts)
                }
                if let bdoms = ft["blocked_domains"] as? [String], !bdoms.isEmpty {
                    self.serverBlockedDomains = bdoms
                }
                if let bapps = ft["blocked_apps"] as? [String], !bapps.isEmpty {
                    self.serverBlockedApps = bapps
                }
                self.snoozedUntil = ((ft["snoozed_targets"] as? [String: Int]) ?? [:])
                    .mapValues { Date().addingTimeInterval(TimeInterval($0)) }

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
        LifeConfig.authorize(&req)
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
                self.onLayoutNeedsSync?()
            }
        }.resume()
    }

    func syncPreviewFromBackendIfOnline(timeoutSec: TimeInterval = 1.0) {
        guard let url = URL(string: "\(backendURL)/api/v1/live/status?user_id=local_user&goal_hours=\(goalHours)") else { return }
        var req = URLRequest(url: url)
        LifeConfig.authorize(&req)
        req.timeoutInterval = timeoutSec
        let sem = DispatchSemaphore(value: 0)
        var fetchedRoot: [String: Any]?
        URLSession.shared.dataTask(with: req) { data, resp, _ in
            defer { sem.signal() }
            guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let data = data,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
            fetchedRoot = json
        }.resume()
        _ = sem.wait(timeout: .now() + timeoutSec + 0.2)
        guard let root = fetchedRoot else { return }

        let cur = root["current_activity"] as? [String: Any] ?? [:]
        let today = root["today"] as? [String: Any] ?? [:]
        let ft = root["focustime"] as? [String: Any] ?? [:]
        let nudge = root["live_ai_suggestion"] as? [String: Any] ?? [:]
        let perms = root["permissions"] as? [String: Any] ?? [:]

        self.backendOnline = true
        if let srvAX = perms["ax_trusted"] as? Bool {
            self.axTrusted = srvAX
        }
        if let srvAuto = perms["automation_status"] as? String, srvAuto != "unknown" {
            self.automationStatus = srvAuto
        }
        let isTracking = (cur["is_tracking"] as? Bool) ?? false
        let srvApp = ((cur["app_name"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if isTracking && !srvApp.isEmpty {
            self.liveIsIdle = (cur["is_idle"] as? Bool) ?? false
            self.liveApp = srvApp
            self.liveDomain = (cur["domain"] as? String) ?? ""
            self.liveCategory = (cur["category"] as? String) ?? "Neutral"
            self.liveLevel = (cur["productivity_level"] as? Int) ?? 0
            self.liveStreakSec = (cur["streak_sec"] as? Double) ?? 0
        }
        self.pulseScore = (today["productivity_pulse"] as? Double) ?? 0
        self.focusWorkSec = (today["focus_work_sec"] as? Double) ?? 0
        self.goalPaceMessage = (today["goal_pace_message"] as? String) ?? "On pace"
        self.distractionShiftsPerHr = (today["distraction_shifts_per_hour"] as? Double) ?? 0
        self.commShiftsPerHr = (today["comm_shifts_per_hour"] as? Double) ?? 0
        self.focusSessionsCompleted = (today["focus_sessions_completed"] as? Int) ?? 0
        self.focusTimeActive = (ft["is_active"] as? Bool) ?? false
        self.focusTimeRemainingSec = (ft["remaining_sec"] as? Int) ?? 0
        self.activeBlockLevel = (ft["block_level"] as? Int) ?? 1
        if let head = nudge["headline"] as? String, !head.isEmpty { self.aiHeadline = head }
        if let sug = nudge["suggestion"] as? String, !sug.isEmpty { self.aiSuggestion = sug }
        if let prov = nudge["provider"] as? String, !prov.isEmpty { self.aiProvider = prov }
    }

    func stopFocusTimeNow() {
        focusTimeActive = false
        focusTimeRemainingSec = 0
        dynamicBlockedTargets.removeAll()
        refreshMenuBarTitle()
        guard let url = URL(string: "\(backendURL)/api/v1/focustime/stop") else { return }
        var req = URLRequest(url: url)
        LifeConfig.authorize(&req)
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
        LifeConfig.authorize(&req)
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
// Daylight Chronometer SwiftUI Components & Unified Popover Sheet (388pt)
// =============================================================================

struct ChronometerBrandMark: View {
    var body: some View {
        ZStack {
            Circle()
                .stroke(DeepWorkTheme.ink, lineWidth: 1.75)
                .frame(width: 15, height: 15)
            Circle()
                .fill(DeepWorkTheme.cobalt)
                .frame(width: 5.5, height: 5.5)
        }
        .frame(width: 16, height: 16)
    }
}

struct SixteenBlocksGoalBar: View {
    let focusWorkSec: Double
    let goalHours: Double

    var body: some View {
        let totalGoalSec = max(900.0, goalHours * 3600.0)
        let blockSec = totalGoalSec / 16.0
        HStack(spacing: 3) {
            ForEach(0..<16, id: \.self) { idx in
                let rem = max(0.0, focusWorkSec - Double(idx) * blockSec)
                let ratio = CGFloat(min(1.0, rem / blockSec))
                GeometryReader { geo in
                    ZStack(alignment: .leading) {
                        RoundedRectangle(cornerRadius: 2)
                            .fill(DeepWorkTheme.glacier)
                        if ratio > 0 {
                            RoundedRectangle(cornerRadius: 2)
                                .fill(DeepWorkTheme.cobalt)
                                .frame(width: max(2, geo.size.width * ratio))
                        }
                    }
                }
                .frame(height: 7)
            }
        }
        .frame(height: 7)
    }
}

struct DaylightSegmentedControl<Value: Hashable>: View {
    let options: [(label: String, value: Value)]
    @Binding var selection: Value
    var isDisabled: Bool = false

    var body: some View {
        HStack(spacing: 3) {
            ForEach(Array(options.enumerated()), id: \.offset) { _, item in
                let isSelected = (selection == item.value)
                Button(action: {
                    if !isDisabled {
                        selection = item.value
                    }
                }) {
                    Text(item.label)
                        .font(.system(size: 11.5, weight: isSelected ? .semibold : .medium))
                        .foregroundColor(isSelected ? DeepWorkTheme.ink : DeepWorkTheme.muted)
                        .lineLimit(1)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 6)
                        .padding(.horizontal, 4)
                        .background(
                            Group {
                                if isSelected {
                                    RoundedRectangle(cornerRadius: 6)
                                        .fill(DeepWorkTheme.surface)
                                        .shadow(color: Color.black.opacity(0.06), radius: 1.5, x: 0, y: 1)
                                } else {
                                    Color.clear
                                }
                            }
                        )
                }
                .buttonStyle(.plain)
            }
        }
        .padding(3)
        .background(
            RoundedRectangle(cornerRadius: 8)
                .fill(Color(red: 0.906, green: 0.933, blue: 0.965))
        )
        .opacity(isDisabled ? 0.80 : 1.0)
    }
}

struct PopoverDashboardView: View {
    @ObservedObject var vm: AgentViewModel
    @State private var showAccountConfig: Bool = false
    @State private var showManualToken: Bool = false
    @State private var showAdvancedBackend: Bool = false
    @State private var backendDraft: String = LifeConfig.backendURL
    @State private var tokenDraft: String = (!LifeConfig.deviceToken.isEmpty ? LifeConfig.deviceToken : LifeConfig.apiKey)
    @State private var saveNotice: String = ""
    @State private var copiedPairCode: Bool = false

    private func badgePalette(_ lvl: Int) -> (bg: Color, fg: Color) {
        switch lvl {
        case 2: return (DeepWorkTheme.cobaltSoft, Color(red: 0.082, green: 0.286, blue: 0.722))
        case 1: return (DeepWorkTheme.mintSoft, Color(red: 0.043, green: 0.420, blue: 0.298))
        case -1: return (DeepWorkTheme.amberSoft, Color(red: 0.573, green: 0.251, blue: 0.055))
        case -2: return (DeepWorkTheme.coralSoft, Color(red: 0.651, green: 0.106, blue: 0.220))
        default: return (DeepWorkTheme.glacier, DeepWorkTheme.ink)
        }
    }

    private var statusDotColor: Color {
        if !vm.isAuthenticated || vm.authUnauthorized { return DeepWorkTheme.cobalt }
        if vm.isPaused { return DeepWorkTheme.amber }
        if vm.focusTimeActive { return DeepWorkTheme.cobalt }
        return vm.backendOnline ? DeepWorkTheme.mint : DeepWorkTheme.amber
    }

    private var statusLabelText: String {
        if !vm.isAuthenticated { return vm.isPairingInProgress ? "Đang chờ Google" : "Chưa đăng nhập" }
        if vm.authUnauthorized { return "Hết hạn phiên" }
        if vm.isPaused { return "Đang tạm dừng" }
        if vm.focusTimeActive { return "Hyper Focus" }
        return vm.backendOnline ? "Trực tiếp 2s" : "Ngoại tuyến"
    }

    private var pulseRingColor: Color {
        if vm.pulseScore <= 0 && vm.focusWorkSec <= 0 { return DeepWorkTheme.line }
        if vm.pulseScore >= 75 { return DeepWorkTheme.mint }
        if vm.pulseScore >= 60 { return DeepWorkTheme.cobalt }
        if vm.pulseScore >= 45 { return DeepWorkTheme.amber }
        return DeepWorkTheme.coral
    }

    private var primaryFocusTitle: String {
        vm.liveDomain.isEmpty ? vm.liveApp : vm.liveDomain
    }

    private var secondaryFocusContext: String {
        if vm.isPaused {
            return "Đã tạm dừng ghi nhận trong 15 phút"
        }
        if vm.liveIsIdle {
            return "Tạm nghỉ do không thao tác"
        }
        if !vm.liveDomain.isEmpty {
            return vm.liveApp
        }
        return vm.backendOnline ? "Đang ghi nhận cửa sổ hoạt động" : "Đang đo cục bộ trên macOS"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            // 1. Masthead
            HStack(alignment: .center, spacing: 8) {
                ChronometerBrandMark()
                Text("LifeAnalytics")
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(DeepWorkTheme.ink)
                Spacer()
                HStack(spacing: 6) {
                    Circle()
                        .fill(statusDotColor)
                        .frame(width: 6.5, height: 6.5)
                    Text(statusLabelText)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(DeepWorkTheme.ink)
                }
                .padding(.horizontal, 9)
                .padding(.vertical, 4)
                .background(DeepWorkTheme.well)
                .overlay(RoundedRectangle(cornerRadius: 999).stroke(DeepWorkTheme.line, lineWidth: 1))
                .cornerRadius(999)
            }
            .padding(.horizontal, 16)
            .padding(.top, 13)
            .padding(.bottom, 11)
            .background(DeepWorkTheme.surface)

            Rectangle()
                .fill(DeepWorkTheme.line)
                .frame(height: 1)

            if !vm.isAuthenticated {
                VStack(alignment: .leading, spacing: 12) {
                    VStack(alignment: .leading, spacing: 5) {
                        Text("Chào mừng tới LifeAnalytics")
                            .font(.system(size: 16, weight: .semibold))
                            .foregroundColor(DeepWorkTheme.ink)
                        Text("Đăng nhập bằng Google để bắt đầu đo thời gian tập trung, bật Khiên Hyper Focus và đồng bộ dữ liệu riêng của bạn.")
                            .font(.system(size: 12))
                            .foregroundColor(DeepWorkTheme.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    Button(action: { vm.beginGoogleBrowserPairing(openBrowser: true) }) {
                        HStack(spacing: 8) {
                            Image(systemName: "person.badge.key.fill")
                            Text(vm.isPairingInProgress ? "Mở lại trang đăng nhập Google" : "Đăng nhập bằng Google")
                        }
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(.white)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 10)
                        .background(DeepWorkTheme.cobalt)
                        .cornerRadius(8)
                    }
                    .buttonStyle(.plain)

                    if vm.isPairingInProgress || !vm.pairingStatusText.isEmpty {
                        VStack(alignment: .leading, spacing: 8) {
                            HStack(spacing: 7) {
                                if vm.isPairingInProgress {
                                    Circle()
                                        .fill(DeepWorkTheme.cobalt)
                                        .frame(width: 7, height: 7)
                                }
                                Text(vm.pairingStatusText)
                                    .font(.system(size: 11.5, weight: .medium))
                                    .foregroundColor(DeepWorkTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            if !vm.activePairCode.isEmpty {
                                HStack {
                                    Text("Mã ghép nối:")
                                        .font(.system(size: 11))
                                        .foregroundColor(DeepWorkTheme.muted)
                                    Text(vm.formattedPairCode(vm.activePairCode))
                                        .font(.system(size: 12.5, weight: .bold).monospacedDigit())
                                        .foregroundColor(DeepWorkTheme.cobalt)
                                    Spacer()
                                    Button(copiedPairCode ? "Đã chép" : "Chép mã") {
                                        let pb = NSPasteboard.general
                                        pb.clearContents()
                                        pb.setString(vm.activePairCode, forType: .string)
                                        copiedPairCode = true
                                    }
                                    .font(.system(size: 11, weight: .medium))
                                    .buttonStyle(.plain)
                                    .foregroundColor(DeepWorkTheme.cobalt)
                                }
                            }
                        }
                        .padding(10)
                        .background(DeepWorkTheme.cobaltSoft)
                        .cornerRadius(8)
                    }

                    Button(action: {
                        showManualToken.toggle()
                        vm.onLayoutNeedsSync?()
                    }) {
                        Text(showManualToken ? "Ẩn nhập Device Token thủ công" : "Hoặc dán Device Token có sẵn (la_dev_...)")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundColor(DeepWorkTheme.muted)
                    }
                    .buttonStyle(.plain)

                    if showManualToken {
                        VStack(alignment: .leading, spacing: 6) {
                            SecureField("Dán Device Token (la_dev_...)", text: $tokenDraft)
                                .textFieldStyle(.roundedBorder)
                                .font(.system(size: 11))
                            if showAdvancedBackend {
                                TextField("Backend URL (mặc định: cloud)", text: $backendDraft)
                                    .textFieldStyle(.roundedBorder)
                                    .font(.system(size: 11))
                            }
                            HStack {
                                Button("Lưu & Kết nối") {
                                    let cleanBackend = backendDraft.trimmingCharacters(in: .whitespacesAndNewlines)
                                    let cleanToken = tokenDraft.trimmingCharacters(in: .whitespacesAndNewlines)
                                    if !cleanBackend.isEmpty {
                                        UserDefaults.standard.set(cleanBackend, forKey: "backendURL")
                                    }
                                    guard !cleanToken.isEmpty else { return }
                                    UserDefaults.standard.set(cleanToken, forKey: "deviceToken")
                                    UserDefaults.standard.set(cleanToken, forKey: "apiKey")
                                    vm.completeDeepLinkPairing()
                                }
                                .font(.system(size: 11, weight: .semibold))
                                Spacer()
                                Button(showAdvancedBackend ? "Ẩn máy chủ" : "Đổi máy chủ") {
                                    showAdvancedBackend.toggle()
                                    vm.onLayoutNeedsSync?()
                                }
                                .font(.system(size: 10.5))
                                .buttonStyle(.plain)
                                .foregroundColor(DeepWorkTheme.muted)
                            }
                        }
                        .padding(9)
                        .background(DeepWorkTheme.well)
                        .cornerRadius(8)
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 14)
                .background(DeepWorkTheme.surface)

                Rectangle()
                    .fill(DeepWorkTheme.line)
                    .frame(height: 1)

                HStack {
                    Button(action: {
                        if let url = URL(string: LifeConfig.dashboardURL) {
                            NSWorkspace.shared.open(url)
                        }
                    }) {
                        Text("Mở trang web")
                    }
                    .buttonStyle(.plain)
                    .foregroundColor(DeepWorkTheme.cobalt)
                    Spacer()
                    Button(action: { NSApplication.shared.terminate(nil) }) {
                        Text("Thoát")
                    }
                    .buttonStyle(.plain)
                    .foregroundColor(DeepWorkTheme.muted)
                }
                .font(.system(size: 11.5, weight: .medium))
                .padding(.horizontal, 16)
                .padding(.vertical, 9)
                .background(DeepWorkTheme.well)
            } else {

            if vm.authUnauthorized {
                HStack(spacing: 8) {
                    Text("Phiên đăng nhập đã hết hạn hoặc bị thu hồi.")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(DeepWorkTheme.ink)
                    Spacer()
                    Button("Đăng nhập lại") {
                        vm.beginGoogleBrowserPairing(openBrowser: true)
                    }
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundColor(.white)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(DeepWorkTheme.cobalt)
                    .cornerRadius(6)
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(DeepWorkTheme.amberSoft)

                Rectangle()
                    .fill(DeepWorkTheme.line)
                    .frame(height: 1)
            }

            // 2. Centerpiece: Live Chronometer & Circular Productivity Pulse Dial
            VStack(alignment: .leading, spacing: 13) {
                HStack(alignment: .center, spacing: 14) {
                    VStack(alignment: .leading, spacing: 4) {
                        let pal = vm.liveIsIdle
                            ? (bg: DeepWorkTheme.glacier, fg: DeepWorkTheme.ink)
                            : badgePalette(vm.liveLevel)
                        let badgeTitle = vm.liveIsIdle
                            ? "Đang nghỉ"
                            : vm.localizedCategory(vm.liveCategory)
                        Text(badgeTitle)
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundColor(pal.fg)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(pal.bg)
                            .cornerRadius(5)

                        Text(vm.formatHMS(vm.liveStreakSec))
                            .font(.system(size: 27, weight: .semibold).monospacedDigit())
                            .foregroundColor(DeepWorkTheme.ink)
                            .padding(.top, 1)

                        Text(primaryFocusTitle)
                            .font(.system(size: 13.5, weight: .semibold))
                            .foregroundColor(DeepWorkTheme.ink)
                            .lineLimit(1)
                            .truncationMode(.tail)

                        Text(secondaryFocusContext)
                            .font(.system(size: 11.5, weight: .regular))
                            .foregroundColor(DeepWorkTheme.muted)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    Spacer(minLength: 6)

                    ZStack {
                        Circle()
                            .stroke(DeepWorkTheme.glacier, lineWidth: 5.5)
                            .frame(width: 64, height: 64)
                        Circle()
                            .trim(from: 0, to: CGFloat(min(1.0, max(0.0, vm.pulseScore / 100.0))))
                            .stroke(
                                pulseRingColor,
                                style: StrokeStyle(lineWidth: 5.5, lineCap: .round)
                            )
                            .rotationEffect(.degrees(-90))
                            .frame(width: 64, height: 64)
                        VStack(spacing: 0) {
                            Text("\(Int(vm.pulseScore.rounded()))")
                                .font(.system(size: 17, weight: .semibold).monospacedDigit())
                                .foregroundColor(DeepWorkTheme.ink)
                            Text("/100")
                                .font(.system(size: 9.5, weight: .medium).monospacedDigit())
                                .foregroundColor(DeepWorkTheme.muted)
                        }
                    }
                }

                VStack(alignment: .leading, spacing: 6) {
                    HStack(alignment: .firstTextBaseline) {
                        Text("Tập trung sâu \(vm.formatMinutesSummary(vm.focusWorkSec)) / \(String(format: "%.1fh", vm.goalHours))")
                            .font(.system(size: 11.5, weight: .medium).monospacedDigit())
                            .foregroundColor(DeepWorkTheme.ink)
                        Spacer()
                        Text(vm.localizedPace(vm.goalPaceMessage))
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundColor(vm.paceColor)
                    }
                    SixteenBlocksGoalBar(focusWorkSec: vm.focusWorkSec, goalHours: vm.goalHours)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 14)
            .background(DeepWorkTheme.surface)

            Rectangle()
                .fill(DeepWorkTheme.line)
                .frame(height: 1)

            // 3. Hairline Daily Telemetry Ledger
            HStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("\(vm.focusSessionsCompleted)")
                        .font(.system(size: 15, weight: .semibold).monospacedDigit())
                        .foregroundColor(DeepWorkTheme.ink)
                    Text("Phiên hoàn tất")
                        .font(.system(size: 11, weight: .regular))
                        .foregroundColor(DeepWorkTheme.muted)
                }
                .frame(maxWidth: .infinity, alignment: .leading)

                Rectangle()
                    .fill(DeepWorkTheme.hairline)
                    .frame(width: 1, height: 28)
                    .padding(.horizontal, 10)

                VStack(alignment: .leading, spacing: 2) {
                    Text(String(format: "%.1f/h", vm.distractionShiftsPerHr))
                        .font(.system(size: 15, weight: .semibold).monospacedDigit())
                        .foregroundColor(DeepWorkTheme.ink)
                    Text("Rời mạch/giờ")
                        .font(.system(size: 11, weight: .regular))
                        .foregroundColor(DeepWorkTheme.muted)
                }
                .frame(maxWidth: .infinity, alignment: .leading)

                Rectangle()
                    .fill(DeepWorkTheme.hairline)
                    .frame(width: 1, height: 28)
                    .padding(.horizontal, 10)

                VStack(alignment: .leading, spacing: 2) {
                    Text(String(format: "%.1f/h", vm.commShiftsPerHr))
                        .font(.system(size: 15, weight: .semibold).monospacedDigit())
                        .foregroundColor(DeepWorkTheme.ink)
                    Text("Trò chuyện/giờ")
                        .font(.system(size: 11, weight: .regular))
                        .foregroundColor(DeepWorkTheme.muted)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(DeepWorkTheme.surface)

            Rectangle()
                .fill(DeepWorkTheme.line)
                .frame(height: 1)

            // 4. Editorial Studio Note (no decorative sparkles or nested card borders)
            VStack(alignment: .leading, spacing: 4) {
                HStack(alignment: .center) {
                    Text(vm.localizedAIProvider)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(DeepWorkTheme.muted)
                    Spacer()
                    Button(action: { vm.refreshAISuggestionNow() }) {
                        Text("Làm mới")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundColor(DeepWorkTheme.cobalt)
                    }
                    .buttonStyle(.plain)
                }
                Text(vm.aiHeadline)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundColor(DeepWorkTheme.ink)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
                Text(vm.aiSuggestion)
                    .font(.system(size: 11.5, weight: .regular))
                    .foregroundColor(DeepWorkTheme.muted)
                    .lineSpacing(1.5)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 11)
            .background(DeepWorkTheme.surface)

            Rectangle()
                .fill(DeepWorkTheme.line)
                .frame(height: 1)

            // 5. Smart Adaptive macOS Permissions Strip
            if vm.axTrusted && vm.automationGranted {
                HStack(spacing: 7) {
                    Circle()
                        .fill(DeepWorkTheme.mint)
                        .frame(width: 6, height: 6)
                    Text("Quyền cửa sổ và tab trình duyệt đã sẵn sàng")
                        .font(.system(size: 11, weight: .regular))
                        .foregroundColor(DeepWorkTheme.muted)
                    Spacer()
                    Button("Cài đặt") {
                        MacOSCollectorEngine.shared.openSystemSettingsPane("Privacy_Automation")
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(DeepWorkTheme.cobalt)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(DeepWorkTheme.surface)
            } else {
                VStack(alignment: .leading, spacing: 7) {
                    HStack(spacing: 12) {
                        HStack(spacing: 5) {
                            Circle()
                                .fill(vm.axTrusted ? DeepWorkTheme.mint : DeepWorkTheme.amber)
                                .frame(width: 6, height: 6)
                            Text(vm.axTrusted ? "Cửa sổ: Đã bật" : "Cửa sổ: Cần cấp quyền")
                                .font(.system(size: 11, weight: .medium))
                                .foregroundColor(DeepWorkTheme.ink)
                        }
                        Spacer()
                        HStack(spacing: 5) {
                            Circle()
                                .fill(vm.automationGranted ? DeepWorkTheme.mint : DeepWorkTheme.amber)
                                .frame(width: 6, height: 6)
                            Text(vm.automationGranted ? "Tab web: Đã bật" : "Tab web: Cần cấp quyền")
                                .font(.system(size: 11, weight: .medium))
                                .foregroundColor(DeepWorkTheme.ink)
                        }
                    }

                    HStack(spacing: 8) {
                        Button(action: { vm.requestPermissionsNow() }) {
                            Text("Cấp quyền tự động")
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundColor(DeepWorkTheme.ink)
                                .padding(.horizontal, 11)
                                .padding(.vertical, 5)
                                .background(DeepWorkTheme.surface)
                                .overlay(RoundedRectangle(cornerRadius: 6).stroke(DeepWorkTheme.line, lineWidth: 1))
                                .cornerRadius(6)
                        }
                        .buttonStyle(.plain)

                        Spacer()

                        Button("Accessibility") {
                            MacOSCollectorEngine.shared.openSystemSettingsPane("Privacy_Accessibility")
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(DeepWorkTheme.muted)

                        Text("/")
                            .font(.system(size: 11))
                            .foregroundColor(DeepWorkTheme.line)

                        Button("Automation") {
                            MacOSCollectorEngine.shared.openSystemSettingsPane("Privacy_Automation")
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(DeepWorkTheme.muted)
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .background(Color(red: 0.996, green: 0.988, blue: 0.961))
            }

            Rectangle()
                .fill(DeepWorkTheme.line)
                .frame(height: 1)

            // 6. Recessed Hyper Focus Control Dock
            VStack(alignment: .leading, spacing: 9) {
                HStack(alignment: .firstTextBaseline) {
                    Text("Khiên Hyper Focus")
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundColor(DeepWorkTheme.ink)
                    Spacer()
                    Text(
                        vm.blockedAttempts > 0
                            ? "Đã giữ nhịp \(vm.blockedAttempts) lần"
                            : "Tạm khóa MXH và trò chơi"
                    )
                    .font(.system(size: 11, weight: vm.blockedAttempts > 0 ? .semibold : .regular).monospacedDigit())
                    .foregroundColor(vm.blockedAttempts > 0 ? DeepWorkTheme.cobalt : DeepWorkTheme.muted)
                }

                DaylightSegmentedControl(
                    options: [
                        ("15 phút", 15),
                        ("30 phút", 30),
                        ("50 phút", 50),
                    ],
                    selection: $vm.selectedMinutes,
                    isDisabled: vm.focusTimeActive
                )

                DaylightSegmentedControl(
                    options: [
                        ("Chặn mạng xã hội", 1),
                        ("Chặn cả tin nhắn", 2),
                    ],
                    selection: $vm.selectedBlockLevel,
                    isDisabled: vm.focusTimeActive
                )

                Button(action: { vm.toggleFocusTime() }) {
                    Text(
                        vm.focusTimeActive
                            ? "Dừng Hyper Focus (\(vm.formatHMS(Double(vm.focusTimeRemainingSec))))"
                            : "Bật Hyper Focus \(vm.selectedMinutes) phút"
                    )
                    .font(.system(size: 12.5, weight: .semibold).monospacedDigit())
                    .foregroundColor(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 9)
                    .background(vm.focusTimeActive ? DeepWorkTheme.coral : DeepWorkTheme.cobalt)
                    .cornerRadius(8)
                }
                .buttonStyle(.plain)
            }
            .padding(.horizontal, 16)
            .padding(.top, 12)
            .padding(.bottom, 12)
            .background(DeepWorkTheme.well)

            Rectangle()
                .fill(DeepWorkTheme.line)
                .frame(height: 1)

            if showAccountConfig {
                VStack(alignment: .leading, spacing: 7) {
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(vm.accountEmail.isEmpty ? "Tài khoản đã kết nối" : vm.accountEmail)
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundColor(DeepWorkTheme.ink)
                                .lineLimit(1)
                            if !vm.accountName.isEmpty {
                                Text(vm.accountName)
                                    .font(.system(size: 10.5))
                                    .foregroundColor(DeepWorkTheme.muted)
                            }
                        }
                        Spacer()
                        Button("Đăng xuất") {
                            vm.signOutAndResetAccount()
                            showAccountConfig = false
                        }
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(DeepWorkTheme.coral)
                        .buttonStyle(.plain)
                    }

                    HStack(spacing: 8) {
                        Button("Kết nối Google / Đổi tài khoản") {
                            vm.beginGoogleBrowserPairing(openBrowser: true)
                        }
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(.white)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(DeepWorkTheme.cobalt)
                        .cornerRadius(6)
                        .buttonStyle(.plain)

                        Button(showAdvancedBackend ? "Ẩn nâng cao" : "Nâng cao") {
                            showAdvancedBackend.toggle()
                            vm.onLayoutNeedsSync?()
                        }
                        .font(.system(size: 11))
                        .foregroundColor(DeepWorkTheme.muted)
                        .buttonStyle(.plain)
                    }

                    if vm.isPairingInProgress && !vm.activePairCode.isEmpty {
                        Text("Đang chờ Google (mã \(vm.formattedPairCode(vm.activePairCode)))...")
                            .font(.system(size: 10.5, weight: .medium))
                            .foregroundColor(DeepWorkTheme.cobalt)
                    }

                    if showAdvancedBackend {
                        TextField("Backend URL (https://...)", text: $backendDraft)
                            .textFieldStyle(.roundedBorder)
                            .font(.system(size: 11))
                        SecureField("Device Token (la_dev_...)", text: $tokenDraft)
                            .textFieldStyle(.roundedBorder)
                            .font(.system(size: 11))
                        HStack {
                            Button("Lưu & Kết nối") {
                                let cleanBackend = backendDraft.trimmingCharacters(in: .whitespacesAndNewlines)
                                let cleanToken = tokenDraft.trimmingCharacters(in: .whitespacesAndNewlines)
                                if !cleanBackend.isEmpty {
                                    UserDefaults.standard.set(cleanBackend, forKey: "backendURL")
                                }
                                UserDefaults.standard.set(cleanToken, forKey: "deviceToken")
                                UserDefaults.standard.set(cleanToken, forKey: "apiKey")
                                saveNotice = "Đã lưu cấu hình."
                                vm.tickHeartbeat()
                            }
                            .font(.system(size: 11, weight: .semibold))
                            if !saveNotice.isEmpty {
                                Text(saveNotice)
                                    .font(.system(size: 10.5))
                                    .foregroundColor(DeepWorkTheme.mint)
                            }
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 9)
                .background(DeepWorkTheme.surface)

                Rectangle()
                    .fill(DeepWorkTheme.line)
                    .frame(height: 1)
            }

            // 7. Quiet Utility Footer
            HStack {
                Button(action: { vm.togglePause15Min() }) {
                    Text(vm.isPaused ? "Tiếp tục ghi" : "Tạm dừng 15p")
                }
                .buttonStyle(.plain)
                .foregroundColor(DeepWorkTheme.muted)

                Spacer()

                Button(action: {
                    showAccountConfig.toggle()
                    vm.onLayoutNeedsSync?()
                }) {
                    Text("Tài khoản")
                }
                .buttonStyle(.plain)
                .foregroundColor(DeepWorkTheme.muted)

                Spacer()

                Button(action: {
                    if let url = URL(string: LifeConfig.dashboardURL) {
                        NSWorkspace.shared.open(url)
                    }
                }) {
                    Text("Bảng điều khiển")
                }
                .buttonStyle(.plain)
                .foregroundColor(DeepWorkTheme.cobalt)

                Spacer()

                Button(action: {
                    NSApplication.shared.terminate(nil)
                }) {
                    Text("Thoát")
                }
                .buttonStyle(.plain)
                .foregroundColor(DeepWorkTheme.muted)
            }
            .font(.system(size: 11.5, weight: .medium))
            .padding(.horizontal, 16)
            .padding(.vertical, 9)
            .background(DeepWorkTheme.well)
            }
        }
        .frame(width: 388)
        .background(DeepWorkTheme.surface)
        .preferredColorScheme(.light)
    }
}

// =============================================================================
// NSApplicationDelegate Managing Menu Bar, 2.0s Heartbeat & 0.6s Hyper-Focus Guard
// =============================================================================

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private let popover = NSPopover()
    private let viewModel = AgentViewModel()
    private var hostingController: NSHostingController<PopoverDashboardView>!
    private var heartbeatTimer: Timer?
    private var guardTimer: Timer?

    private func applyStatusBarAppearance(symbolName: String, text: String) {
        guard let button = statusItem.button else { return }
        if let img = NSImage(systemSymbolName: symbolName, accessibilityDescription: "LifeAnalytics") {
            img.isTemplate = true
            button.image = img
            button.imagePosition = .imageLeading
        }
        button.font = NSFont.monospacedDigitSystemFont(ofSize: 12.5, weight: .medium)
        button.title = text
    }

    private func measureAndApplyPopoverSize() {
        guard let hc = hostingController else { return }
        hc.view.layoutSubtreeIfNeeded()
        let fitted = hc.view.fittingSize
        if fitted.width > 0 && fitted.height > 0 {
            let target = NSSize(width: 388, height: ceil(fitted.height))
            if popover.contentSize != target {
                popover.contentSize = target
            }
        }
    }

    private func syncPopoverContentSize() {
        measureAndApplyPopoverSize()
        DispatchQueue.main.async { [weak self] in
            self?.measureAndApplyPopoverSize()
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        applyStatusBarAppearance(symbolName: "circle.circle", text: " LifeAnalytics")
        statusItem.button?.action = #selector(togglePopover(_:))
        statusItem.button?.target = self

        let hc = NSHostingController(rootView: PopoverDashboardView(vm: viewModel))
        if #available(macOS 13.0, *) {
            hc.sizingOptions = [.preferredContentSize]
        }
        hostingController = hc
        popover.appearance = NSAppearance(named: .aqua)
        popover.behavior = .transient
        popover.contentViewController = hc
        syncPopoverContentSize()

        viewModel.onStatusBarUpdate = { [weak self] symbolName, text in
            guard let self = self else { return }
            self.applyStatusBarAppearance(symbolName: symbolName, text: text)
            if self.popover.isShown {
                self.syncPopoverContentSize()
            }
        }
        viewModel.onLayoutNeedsSync = { [weak self] in
            guard let self = self, self.popover.isShown else { return }
            self.syncPopoverContentSize()
        }

        viewModel.tickHeartbeat()
        let interval: TimeInterval = LifeConfig.backendURL.hasPrefix("https://") ? 5.0 : 2.0
        heartbeatTimer = Timer.scheduledTimer(withTimeInterval: interval, repeats: true) { [weak self] _ in
            self?.viewModel.tickHeartbeat()
        }
        guardTimer = Timer.scheduledTimer(withTimeInterval: 0.6, repeats: true) { [weak self] _ in
            self?.viewModel.tickFastHyperFocusGuard()
        }

        if !LifeConfig.isPaired {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { [weak self] in
                guard let self = self, !LifeConfig.isPaired else { return }
                if let button = self.statusItem?.button, !self.popover.isShown {
                    self.syncPopoverContentSize()
                    self.popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
                    NSApplication.shared.activate(ignoringOtherApps: true)
                }
                self.viewModel.beginGoogleBrowserPairing(openBrowser: true)
            }
        }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        for url in urls {
            guard url.scheme?.lowercased() == "lifeanalytics",
                  let comps = URLComponents(url: url, resolvingAgainstBaseURL: false) else { continue }
            let q = comps.queryItems ?? []
            if let b = q.first(where: { $0.name == "backend" })?.value, !b.isEmpty {
                UserDefaults.standard.set(b, forKey: "backendURL")
            }
            if let d = q.first(where: { $0.name == "dashboard" })?.value, !d.isEmpty {
                UserDefaults.standard.set(d, forKey: "dashboardURL")
            }
            if let tok = q.first(where: { $0.name == "token" })?.value, !tok.isEmpty {
                UserDefaults.standard.set(tok, forKey: "deviceToken")
                UserDefaults.standard.set(tok, forKey: "apiKey")
                let em = q.first(where: { $0.name == "email" })?.value ?? ""
                let nm = q.first(where: { $0.name == "name" })?.value ?? ""
                viewModel.completeDeepLinkPairing(emailHint: em, nameHint: nm)
            } else {
                viewModel.tickHeartbeat()
            }
        }
        if let button = statusItem?.button, !popover.isShown {
            syncPopoverContentSize()
            popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            NSApplication.shared.activate(ignoringOtherApps: true)
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        heartbeatTimer?.invalidate()
        guardTimer?.invalidate()
    }

    @objc private func togglePopover(_ sender: AnyObject?) {
        guard let button = statusItem.button else { return }
        if popover.isShown {
            popover.performClose(sender)
        } else {
            syncPopoverContentSize()
            popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            NSApplication.shared.activate(ignoringOtherApps: true)
        }
    }
}

// =============================================================================
// Entrypoint (`--headless-once`, `--render-ui-preview <dir>`, OR Menu Bar GUI App)
// =============================================================================

func renderSwiftUIViewToPNG<V: View>(_ rootView: V, size: NSSize, outputURL: URL) throws {
    let hosting = NSHostingView(rootView: rootView.environment(\.colorScheme, .light))
    hosting.appearance = NSAppearance(named: .aqua)
    if size.height <= 0 {
        hosting.frame = NSRect(origin: .zero, size: NSSize(width: size.width, height: 10))
        hosting.layoutSubtreeIfNeeded()
        let fitted = hosting.fittingSize
        hosting.frame = NSRect(
            origin: .zero,
            size: NSSize(width: size.width, height: max(320, ceil(fitted.height)))
        )
    } else {
        hosting.frame = NSRect(origin: .zero, size: size)
    }
    hosting.layoutSubtreeIfNeeded()
    guard let rep = hosting.bitmapImageRepForCachingDisplay(in: hosting.bounds) else {
        throw NSError(domain: "LifeAnalyticsPreview", code: 1)
    }
    hosting.cacheDisplay(in: hosting.bounds, to: rep)
    guard let pngData = rep.representation(using: .png, properties: [:]) else {
        throw NSError(domain: "LifeAnalyticsPreview", code: 2)
    }
    try pngData.write(to: outputURL)
}

if let idx = CommandLine.arguments.firstIndex(of: "--render-ui-preview"),
   idx + 1 < CommandLine.arguments.count {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    app.appearance = NSAppearance(named: .aqua)
    let outDir = URL(fileURLWithPath: CommandLine.arguments[idx + 1], isDirectory: true)
    try? FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)

    let snap = MacOSCollectorEngine.shared.captureSnapshot(enrichBrowser: false)
    let previewVM = AgentViewModel()
    previewVM.isAuthenticated = true
    previewVM.axTrusted = snap.ax_trusted
    previewVM.automationStatus = snap.automation_status
    previewVM.applyLocalObservationFallback(snap)
    previewVM.syncPreviewFromBackendIfOnline()

    try? renderSwiftUIViewToPNG(
        PopoverDashboardView(vm: previewVM),
        size: NSSize(width: 388, height: 0),
        outputURL: outDir.appendingPathComponent("08_macos_popover.png")
    )

    let ungrantedVM = AgentViewModel()
    ungrantedVM.isAuthenticated = true
    ungrantedVM.backendOnline = true
    ungrantedVM.axTrusted = false
    ungrantedVM.automationStatus = "needs_consent"
    ungrantedVM.liveApp = "Visual Studio Code"
    ungrantedVM.liveDomain = "github.com"
    ungrantedVM.liveCategory = "Coding"
    ungrantedVM.liveLevel = 2
    ungrantedVM.liveStreakSec = 1485
    ungrantedVM.pulseScore = 88
    ungrantedVM.focusWorkSec = 6300
    ungrantedVM.goalPaceMessage = "On pace"
    ungrantedVM.focusSessionsCompleted = 3
    ungrantedVM.distractionShiftsPerHr = 0.8
    ungrantedVM.commShiftsPerHr = 1.2
    ungrantedVM.focusTimeActive = true
    ungrantedVM.focusTimeRemainingSec = 1640
    ungrantedVM.activeBlockLevel = 2
    ungrantedVM.selectedBlockLevel = 2
    ungrantedVM.selectedMinutes = 50
    ungrantedVM.blockedAttempts = 4
    ungrantedVM.aiProvider = "openai:gpt-4o-mini"
    ungrantedVM.aiHeadline = "Đang giữ mạch lập trình sâu trên github.com"
    ungrantedVM.aiSuggestion = "Bạn đã hoàn thành 1h 45m làm việc sâu hôm nay với chỉ số nhịp 88/100. Duy trì chu kỳ hiện tại thêm 20 phút trước khi nghỉ mắt."

    try? renderSwiftUIViewToPNG(
        PopoverDashboardView(vm: ungrantedVM),
        size: NSSize(width: 388, height: 0),
        outputURL: outDir.appendingPathComponent("10_macos_popover_permissions_needed.png")
    )

    try? renderSwiftUIViewToPNG(
        HyperFocusShieldOverlayView(
            vm: ungrantedVM,
            blockedTarget: "facebook.com",
            onReturnToWork: {},
            onEmergencyStop: {}
        ),
        size: NSSize(width: 1280, height: 800),
        outputURL: outDir.appendingPathComponent("09_macos_shield.png")
    )

    try? renderSwiftUIViewToPNG(
        HyperFocusShieldOverlayView(
            vm: ungrantedVM,
            blockedTarget: "facebook.com",
            onReturnToWork: {},
            onEmergencyStop: {}
        ),
        size: NSSize(width: 560, height: 390),
        outputURL: outDir.appendingPathComponent("12_macos_shield_compact_560x390.png")
    )

    let extremeVM = AgentViewModel()
    extremeVM.isAuthenticated = true
    extremeVM.backendOnline = true
    extremeVM.axTrusted = true
    extremeVM.automationStatus = "granted"
    extremeVM.liveIsIdle = true
    extremeVM.liveApp = "Google Chrome Canary Developer Edition - Very Long Window Name Exceeding Two Hundred Characters To Probe Layout Stability And Tail Truncation Without Clipping"
    extremeVM.liveDomain = "sub.deeply-nested.enterprise-documentation-portal-with-very-long-hostname.example.org"
    extremeVM.liveCategory = "Entertainment"
    extremeVM.liveLevel = -2
    extremeVM.liveStreakSec = 0
    extremeVM.pulseScore = 42
    extremeVM.focusWorkSec = 14400
    extremeVM.goalPaceMessage = "Goal met!"
    extremeVM.aiHeadline = "Tiêu đề ghi chú cực dài vượt quá hai dòng nhằm kiểm tra giới hạn hiển thị và tự động giãn chiều cao của NSPopover trên macOS"
    extremeVM.aiSuggestion = "Nội dung hướng dẫn chi tiết dài hơn ba dòng văn bản liên tục để xác nhận khung bố cục 388pt luôn cắt đuôi mượt mà, giữ nguyên đường kẻ phân tách 1pt và không bao giờ tràn ra ngoài mép cửa sổ."

    try? renderSwiftUIViewToPNG(
        PopoverDashboardView(vm: extremeVM),
        size: NSSize(width: 388, height: 0),
        outputURL: outDir.appendingPathComponent("11_macos_popover_extreme_edge.png")
    )
    exit(0)
}

if CommandLine.arguments.contains("--verify-shield-self-test") {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    app.appearance = NSAppearance(named: .aqua)

    func fail(_ msg: String) -> Never {
        FileHandle.standardError.write(Data("SHIELD_SELF_TEST_FAILED: \(msg)\n".utf8))
        exit(1)
    }

    func makeSnap(
        app: String,
        bundleID: String,
        domain: String,
        title: String,
        url: String = "",
        category: String = ""
    ) -> NativeObservation {
        NativeObservation(
            source: "macos_native_app",
            app_name: app,
            app_category: category,
            bundle_id: bundleID,
            pid: 999,
            domain: domain,
            window_title: title,
            url: url,
            idle_seconds: 0,
            is_audible: false,
            ax_trusted: true,
            automation_status: "granted",
            supported_browsers_count: BrowserRegistry.allSupportedBundleIDs.count,
            timestamp: "2026-12-06T12:00:00Z"
        )
    }

    for fbDomain in ["facebook.com", "web.facebook.com", "m.facebook.com"] {
        let s = makeSnap(app: "Google Chrome", bundleID: "com.google.Chrome", domain: fbDomain, title: "Facebook", url: "https://\(fbDomain)/")
        guard HyperFocusRules.matchBlockedTarget(snap: s, blockLevel: 1, extraDomains: [], extraApps: [], dynamicTargets: []) == fbDomain else {
            fail("Expected \(fbDomain) to be blocked")
        }
        guard HyperFocusRules.isSnoozed(snap: s, matchedTarget: fbDomain, activeKeys: ["facebook.com"]),
              !HyperFocusRules.isSnoozed(snap: s, matchedTarget: fbDomain, activeKeys: ["tiktok.com", "book.com"]),
              !HyperFocusRules.isSnoozed(snap: s, matchedTarget: fbDomain, activeKeys: []) else {
            fail("Expected only a facebook.com pass to open \(fbDomain)")
        }
    }

    let chessSnap = makeSnap(app: "Chess", bundleID: "com.apple.Chess", domain: "", title: "Chess", category: "public.app-category.games")
    guard HyperFocusRules.matchBlockedTarget(snap: chessSnap, blockLevel: 1, extraDomains: [], extraApps: [], dynamicTargets: []) == "Chess" else {
        fail("Expected Chess native app to be blocked")
    }

    let googleSearchSnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "google.com",
        title: "facebook - Google Search",
        url: "https://www.google.com/search?q=facebook"
    )
    if let hit = HyperFocusRules.matchBlockedTarget(snap: googleSearchSnap, blockLevel: 1, extraDomains: [], extraApps: [], dynamicTargets: ["google.com"]) {
        fail("Expected google.com search for facebook not to be blocked, got \(hit)")
    }

    let cloudShieldSnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "deep-work-time.streamlit.app",
        title: "Đã giữ mạch làm việc sâu trước facebook.com",
        url: "https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=facebook.com"
    )
    if let hit = HyperFocusRules.matchBlockedTarget(snap: cloudShieldSnap, blockLevel: 1, extraDomains: [], extraApps: [], dynamicTargets: []) {
        fail("Expected deep-work-time shield not to be blocked, got \(hit)")
    }

    let redirectedQuerySnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "custom.example.com",
        title: "Redirected",
        url: "https://custom.example.com/?focustime_blocked=1&domain=facebook.com"
    )
    if let hit = HyperFocusRules.matchBlockedTarget(snap: redirectedQuerySnap, blockLevel: 1, extraDomains: [], extraApps: [], dynamicTargets: []) {
        fail("Expected focustime_blocked=1 URL not to be blocked, got \(hit)")
    }

    let axShield = MacOSCollectorEngine.shared.inferBrowserContextFromAXTitle("Đã giữ nhịp làm việc sâu trước facebook.com - Google Chrome")
    if axShield.inferredDomain.contains("facebook") {
        fail("Expected AX fallback for shield title not to infer facebook, got \(axShield.inferredDomain)")
    }
    let axDeepWork = MacOSCollectorEngine.shared.inferBrowserContextFromAXTitle("deep-work-time · Hyper Focus - Google Chrome")
    if axDeepWork.inferredDomain.contains("facebook") {
        fail("Expected AX fallback for deep-work-time title not to infer facebook, got \(axDeepWork.inferredDomain)")
    }
    let axGoogle = MacOSCollectorEngine.shared.inferBrowserContextFromAXTitle("facebook - Google Search - Google Chrome")
    if axGoogle.inferredDomain != "google.com" {
        fail("Expected AX fallback for Google search to infer google.com, got \(axGoogle.inferredDomain)")
    }

    let escaped = MacOSCollectorEngine.shared.appleScriptEscaped(#"https://example.com/?q="a"\b"#)
    if escaped != #"https://example.com/?q=\"a\"\\b"# {
        fail("Unexpected AppleScript escape output: \(escaped)")
    }

    // Native YouTube Per-Link Study vs. Gaming Self-Tests
    let ytHomeSnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "youtube.com",
        title: "YouTube",
        url: "https://www.youtube.com/"
    )
    if let hit = HyperFocusRules.matchBlockedTarget(
        snap: ytHomeSnap,
        blockLevel: 2,
        extraDomains: ["youtube.com"],
        extraApps: [],
        dynamicTargets: ["youtube.com"]
    ) {
        fail("Expected YouTube Home not to be blocked, got \(hit)")
    }

    let ytDiscreteMathSnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "youtube.com",
        title: "Làm Sao Dùng Vi Phân Toàn Phần Tính Ma Trận Jacobian? - YouTube",
        url: "https://www.youtube.com/watch?v=STUDY123456"
    )
    if let hit = HyperFocusRules.matchBlockedTarget(
        snap: ytDiscreteMathSnap,
        blockLevel: 2,
        extraDomains: ["youtube.com"],
        extraApps: [],
        dynamicTargets: ["youtube.com", "yt:v:game9998887"]
    ) {
        fail("Expected Jacobian Math YouTube study video not to be blocked, got \(hit)")
    }

    let ytFaptvComedySnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "youtube.com",
        title: "Huỳnh Phương và đồng bọn FAPTV quậy tung sân khấu Thách Thức Danh Hài | SML - YouTube",
        url: "https://www.youtube.com/watch?v=aXUi4NgAEDw"
    )
    let comedyHit = HyperFocusRules.matchBlockedTarget(
        snap: ytFaptvComedySnap,
        blockLevel: 1,
        extraDomains: [],
        extraApps: [],
        dynamicTargets: []
    )
    if comedyHit != "youtube.com/watch?v=aXUi4NgAEDw" {
        fail("Expected FAPTV Thách Thức Danh Hài YouTube link to be blocked, got \(String(describing: comedyHit))")
    }

    let genreEntVerdict = HyperFocusRules.evaluateYouTubeLink(
        url: "https://www.youtube.com/watch?v=OBSCURE_SHOW",
        domain: "youtube.com",
        windowTitle: "Tập 18 Full HD | SML - YouTube",
        genre: "Entertainment"
    )
    if genreEntVerdict != .blockDistraction("youtube.com/watch?v=OBSCURE_SHOW") {
        fail("Expected YouTube Genre=Entertainment video without study signals to be blocked")
    }

    let ytValorantSnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "youtube.com",
        title: "Valorant Highlight Leo Rank Thách Đấu - YouTube",
        url: "https://www.youtube.com/watch?v=GAME9998887"
    )
    let valHit = HyperFocusRules.matchBlockedTarget(
        snap: ytValorantSnap,
        blockLevel: 1,
        extraDomains: [],
        extraApps: [],
        dynamicTargets: []
    )
    if valHit != "youtube.com/watch?v=GAME9998887" {
        fail("Expected Valorant YouTube link to be blocked per-video, got \(String(describing: valHit))")
    }

    let ytShortsSnap = makeSnap(
        app: "Google Chrome",
        bundleID: "com.google.Chrome",
        domain: "youtube.com",
        title: "Clip vui - YouTube",
        url: "https://www.youtube.com/shorts/SHORT123456"
    )
    if HyperFocusRules.matchBlockedTarget(snap: ytShortsSnap, blockLevel: 1, extraDomains: [], extraApps: [], dynamicTargets: []) != "youtube.com/shorts" {
        fail("Expected YouTube Shorts to be blocked")
    }
    guard HyperFocusRules.isSnoozed(snap: ytShortsSnap, matchedTarget: "youtube.com/shorts", activeKeys: ["youtube.com/shorts"]),
          HyperFocusRules.isSnoozed(snap: ytShortsSnap, matchedTarget: "youtube.com/shorts", activeKeys: ["yt:v:short123456"]),
          !HyperFocusRules.isSnoozed(snap: ytShortsSnap, matchedTarget: "youtube.com/shorts", activeKeys: ["yt:v:other123456"]) else {
        fail("Expected YouTube passes to open only the target they were granted for")
    }

    let vm = AgentViewModel()
    vm.focusTimeActive = true
    vm.focusTimeRemainingSec = 1500
    vm.blockedAttempts = 2
    var escapeInvoked = false
    let win = HyperFocusShieldController.shared.buildShieldWindowForTesting(
        blockedTarget: "facebook.com",
        vm: vm,
        onReturnToWork: { escapeInvoked = true },
        onEmergencyStop: {}
    )

    guard win.canBecomeKey else { fail("ShieldPanelWindow.canBecomeKey must be true") }
    guard win.canBecomeMain else { fail("ShieldPanelWindow.canBecomeMain must be true") }
    guard win.level == .floating && win.level.rawValue < 100 else {
        fail("ShieldPanelWindow.level must be .floating, got \(win.level.rawValue)")
    }
    let expectedBehavior: NSWindow.CollectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
    guard win.collectionBehavior == expectedBehavior else {
        fail("ShieldPanelWindow.collectionBehavior must be [.moveToActiveSpace, .fullScreenAuxiliary], got \(win.collectionBehavior.rawValue)")
    }
    guard Int(win.frame.size.width) == 560 && Int(win.frame.size.height) == 390 else {
        fail("Expected ShieldPanelWindow size 560x390, got \(win.frame.size)")
    }

    guard LifeConfig.defaultDashboardURL == "https://deep-work-time.streamlit.app",
          LifeConfig.defaultSafeReturnURL == "https://www.google.com" else {
        fail("Unexpected default cloud shield or safe return URL")
    }

    if let escEvent = NSEvent.keyEvent(
        with: .keyDown,
        location: .zero,
        modifierFlags: [],
        timestamp: 0,
        windowNumber: win.windowNumber,
        context: nil,
        characters: "\u{1b}",
        charactersIgnoringModifiers: "\u{1b}",
        isARepeat: false,
        keyCode: 53
    ) {
        win.keyDown(with: escEvent)
    }
    guard escapeInvoked else { fail("Expected Esc keyDown on ShieldPanelWindow to trigger onEscapeOrClose") }

    guard let contentView = win.contentView else { fail("ShieldPanelWindow.contentView missing") }
    contentView.layoutSubtreeIfNeeded()
    guard let rep = contentView.bitmapImageRepForCachingDisplay(in: contentView.bounds) else {
        fail("Failed to allocate bitmapImageRepForCachingDisplay")
    }
    contentView.cacheDisplay(in: contentView.bounds, to: rep)

    let pw = rep.pixelsWide
    let ph = rep.pixelsHigh
    guard pw >= 560 && ph >= 390 else {
        fail("Expected rendered bitmap >= 560x390, got \(pw)x\(ph)")
    }

    var nonBackgroundPixels = 0
    var cobaltBottomPixels = 0
    let bottomRegionStartY = Int(Double(ph) * 0.65)
    let bottomRegionEndY = Int(Double(ph) * 0.96)
    for y in 0..<ph {
        for x in 0..<pw {
            guard let c = rep.colorAt(x: x, y: y)?.usingColorSpace(.sRGB) else { continue }
            let r = c.redComponent
            let g = c.greenComponent
            let b = c.blueComponent
            if r < 0.90 || g < 0.90 || b < 0.90 {
                nonBackgroundPixels += 1
            }
            if y >= bottomRegionStartY && y <= bottomRegionEndY && b > 0.70 && (b - r) > 0.35 {
                cobaltBottomPixels += 1
            }
        }
    }
    guard nonBackgroundPixels > 2000 else {
        fail("Rendered ShieldPanelWindow looks blank white (nonBackgroundPixels=\(nonBackgroundPixels))")
    }
    guard cobaltBottomPixels > 300 else {
        fail("Primary cobalt 'Quay về' button missing/clipped in bottom region (cobaltBottomPixels=\(cobaltBottomPixels))")
    }

    let summary: [String: Any] = [
        "status": "ok",
        "window_width": Int(win.frame.size.width),
        "window_height": Int(win.frame.size.height),
        "level": win.level.rawValue,
        "can_become_key": win.canBecomeKey,
        "can_become_main": win.canBecomeMain,
        "non_background_pixels": nonBackgroundPixels,
        "cobalt_bottom_pixels": cobaltBottomPixels,
    ]
    if let data = try? JSONSerialization.data(withJSONObject: summary),
       let text = String(data: data, encoding: .utf8) {
        print(text)
    }
    exit(0)
}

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
