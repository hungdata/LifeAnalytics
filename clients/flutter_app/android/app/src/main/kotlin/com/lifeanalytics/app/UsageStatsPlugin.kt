package com.lifeanalytics.app

import android.app.Activity
import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.provider.Settings
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.embedding.engine.plugins.activity.ActivityAware
import io.flutter.embedding.engine.plugins.activity.ActivityPluginBinding
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.common.MethodChannel.MethodCallHandler
import io.flutter.plugin.common.MethodChannel.Result
import java.util.TimeZone
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import kotlin.math.max
import kotlin.math.min

/**
 * Production Flutter MethodChannel plugin bridging Android's [UsageStatsManager].
 *
 * Why `queryEvents` instead of `queryUsageStats`?
 * `UsageStatsManager.queryUsageStats(INTERVAL_DAILY, ...)` returns OS-bucketed aggregates
 * prone to UTC/local bucket rollover drift and strips individual session start/end boundaries.
 * LifeAnalytics requires exact `[startTimeMs, endTimeMs]` foreground intervals to perform
 * cross-device Sweep-Line Interval Merging with Desktop ActivityWatch events and compute
 * Deep Focus Session Continuity.
 */
class UsageStatsPlugin : FlutterPlugin, MethodCallHandler, ActivityAware {

    companion object {
        const val CHANNEL_NAME = "com.lifeanalytics.app/usage_stats"

        /** Intra-app activity transition gap threshold (ms) to coalesce ActivityA -> ActivityB handoffs. */
        private const val INTRA_APP_COALESCE_GAP_MS = 750L

        /** Minimum foreground duration (ms) to discard transient splash/trampoline activities. */
        private const val MIN_VALID_SESSION_DURATION_MS = 1_000L

        /** System UI / overlay packages ignored during user screen-time tracking. */
        private val IGNORED_SYSTEM_PACKAGES = setOf(
            "android",
            "com.android.systemui",
            "com.google.android.permissioncontroller",
            "com.android.permissioncontroller"
        )

        /**
         * Convenience helper when registering directly inside `MainActivity.configureFlutterEngine`.
         */
        @JvmStatic
        fun registerWith(flutterEngine: FlutterEngine, context: Context) {
            val plugin = UsageStatsPlugin()
            plugin.applicationContext = context.applicationContext
            if (context is Activity) {
                plugin.activity = context
            }
            val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL_NAME)
            plugin.channel = channel
            channel.setMethodCallHandler(plugin)
        }
    }

    private var channel: MethodChannel? = null
    private var applicationContext: Context? = null
    private var activity: Activity? = null
    private val mainHandler = Handler(Looper.getMainLooper())
    private val backgroundExecutor: ExecutorService = Executors.newSingleThreadExecutor()

    override fun onAttachedToEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        applicationContext = binding.applicationContext
        channel = MethodChannel(binding.binaryMessenger, CHANNEL_NAME).also {
            it.setMethodCallHandler(this)
        }
    }

    override fun onDetachedFromEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        channel?.setMethodCallHandler(null)
        channel = null
        applicationContext = null
    }

    override fun onAttachedToActivity(binding: ActivityPluginBinding) {
        activity = binding.activity
    }

    override fun onDetachedFromActivityForConfigChanges() {
        activity = null
    }

    override fun onReattachedToActivityForConfigChanges(binding: ActivityPluginBinding) {
        activity = binding.activity
    }

    override fun onDetachedFromActivity() {
        activity = null
    }

    override fun onMethodCall(call: MethodCall, result: Result) {
        val ctx = applicationContext
        if (ctx == null) {
            result.error("NO_CONTEXT", "Android application context is not attached.", null)
            return
        }

        when (call.method) {
            "hasUsagePermission" -> {
                result.success(hasUsageStatsPermission(ctx))
            }

            "openUsageAccessSettings" -> {
                val opened = launchUsageAccessSettings(ctx)
                result.success(opened)
            }

            "queryUsageEvents" -> {
                val startTimeMs = call.argument<Number>("startTimeMs")?.toLong()
                val endTimeMs = call.argument<Number>("endTimeMs")?.toLong()
                val includeOngoing = call.argument<Boolean>("includeOngoing") ?: false

                if (startTimeMs == null || endTimeMs == null || endTimeMs <= startTimeMs) {
                    result.error(
                        "INVALID_ARGUMENTS",
                        "startTimeMs and endTimeMs must be valid epoch milliseconds with endTimeMs > startTimeMs.",
                        null
                    )
                    return
                }

                if (!hasUsageStatsPermission(ctx)) {
                    result.error(
                        "PERMISSION_DENIED",
                        "PACKAGE_USAGE_STATS permission has not been granted in Android Settings.",
                        null
                    )
                    return
                }

                backgroundExecutor.execute {
                    try {
                        val intervals = reconstructForegroundIntervals(
                            context = ctx,
                            startTimeMs = startTimeMs,
                            endTimeMs = endTimeMs,
                            includeOngoing = includeOngoing
                        )
                        mainHandler.post { result.success(intervals) }
                    } catch (e: Exception) {
                        mainHandler.post {
                            result.error(
                                "QUERY_FAILED",
                                "Failed to reconstruct UsageEvents: ${e.message}",
                                null
                            )
                        }
                    }
                }
            }

            "getInstalledLaunchableApps" -> {
                backgroundExecutor.execute {
                    try {
                        val apps = listLaunchableApps(ctx)
                        mainHandler.post { result.success(apps) }
                    } catch (e: Exception) {
                        mainHandler.post {
                            result.error(
                                "PACKAGE_QUERY_FAILED",
                                "Failed to inspect launchable packages: ${e.message}",
                                null
                            )
                        }
                    }
                }
            }

            else -> result.notImplemented()
        }
    }

    /**
     * Checks `AppOpsManager.OPSTR_GET_USAGE_STATS` mode for the current UID & package.
     * Note: `PACKAGE_USAGE_STATS` is a special AppOps permission granted via Settings,
     * not a standard runtime permission dialog.
     */
    private fun hasUsageStatsPermission(context: Context): Boolean {
        val appOps = context.getSystemService(Context.APP_OPS_SERVICE) as? AppOpsManager
            ?: return false

        val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            appOps.unsafeCheckOpNoThrow(
                AppOpsManager.OPSTR_GET_USAGE_STATS,
                Process.myUid(),
                context.packageName
            )
        } else {
            @Suppress("DEPRECATION")
            appOps.checkOpNoThrow(
                AppOpsManager.OPSTR_GET_USAGE_STATS,
                Process.myUid(),
                context.packageName
            )
        }

        return if (mode == AppOpsManager.MODE_DEFAULT) {
            context.checkCallingOrSelfPermission(android.Manifest.permission.PACKAGE_USAGE_STATS) ==
                PackageManager.PERMISSION_GRANTED
        } else {
            mode == AppOpsManager.MODE_ALLOWED
        }
    }

    /**
     * Navigates the user directly to Android's "Usage data access" settings screen.
     * Attempts deep-linking to this app's package entry on Android 10+ first, falling
     * back cleanly to the top-level Usage Access list on OEM ROMs that reject package URIs.
     */
    private fun launchUsageAccessSettings(context: Context): Boolean {
        val hostContext: Context = activity ?: context
        val baseFlags = if (activity == null) Intent.FLAG_ACTIVITY_NEW_TASK else 0

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val directIntent = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).apply {
                data = Uri.parse("package:${context.packageName}")
                addFlags(baseFlags)
            }
            try {
                hostContext.startActivity(directIntent)
                return true
            } catch (_: Exception) {
                // Fallback for OEM ROMs (MIUI/ColorOS/OneUI variants) without per-package deep-link
            }
        }

        return try {
            val fallbackIntent = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).apply {
                addFlags(baseFlags)
            }
            hostContext.startActivity(fallbackIntent)
            true
        } catch (_: Exception) {
            false
        }
    }

    private data class RawInterval(
        val packageName: String,
        var startMs: Long,
        var endMs: Long,
        var isOngoing: Boolean,
        val clampedStart: Boolean
    )

    private data class AppMetadata(
        val appLabel: String,
        val osCategory: String,
        val isLauncher: Boolean
    )

    /**
     * Reconstructs exact foreground intervals from Android's raw [UsageEvents] stream.
     *
     * Handles critical OS edge cases:
     * 1. ActivityA -> ActivityB transitions inside the same package (keeps session continuous).
     * 2. Screen-off (`SCREEN_NON_INTERACTIVE`), Lockscreen (`KEYGUARD_SHOWN`), and
     *    Device power-off (`DEVICE_SHUTDOWN`) forcefully close open foreground sessions.
     * 3. Sessions spanning across `startTimeMs` (`ACTIVITY_PAUSED` seen first) are safely clamped.
     * 4. Currently open sessions at `endTimeMs` are optionally emitted with `isOngoing = true`
     *    for live Today UI without polluting finalized sync batches.
     */
    private fun reconstructForegroundIntervals(
        context: Context,
        startTimeMs: Long,
        endTimeMs: Long,
        includeOngoing: Boolean
    ): List<Map<String, Any?>> {
        val usageStatsManager =
            context.getSystemService(Context.USAGE_STATS_SERVICE) as? UsageStatsManager
                ?: return emptyList()

        val clampedEndMs = min(endTimeMs, System.currentTimeMillis())
        if (clampedEndMs <= startTimeMs) return emptyList()

        val usageEvents: UsageEvents = usageStatsManager.queryEvents(startTimeMs, clampedEndMs)
            ?: return emptyList()

        val metadataCache = HashMap<String, AppMetadata>()
        val defaultLauncherPackages = resolveLauncherPackages(context.packageManager)

        val reconstructed = ArrayList<RawInterval>()
        var activePackage: String? = null
        var activeClass: String? = null
        var activeStartMs: Long = 0L
        var activeClampedStart = false
        var screenInteractive = true

        val event = UsageEvents.Event()
        while (usageEvents.hasNextEvent()) {
            usageEvents.getNextEvent(event)
            val ts = event.timeStamp
            if (ts < startTimeMs || ts > clampedEndMs) continue

            val eventType = event.eventType
            val pkg = event.packageName
            val cls = event.className

            when {
                isScreenInteractiveEvent(eventType) -> {
                    screenInteractive = true
                }

                isSessionInterruptingSystemEvent(eventType) -> {
                    if (eventType == EVENT_SCREEN_NON_INTERACTIVE) {
                        screenInteractive = false
                    }
                    val currentPkg = activePackage
                    if (currentPkg != null && ts > activeStartMs) {
                        reconstructed.add(
                            RawInterval(
                                packageName = currentPkg,
                                startMs = activeStartMs,
                                endMs = ts,
                                isOngoing = false,
                                clampedStart = activeClampedStart
                            )
                        )
                    }
                    activePackage = null
                    activeClass = null
                    activeStartMs = 0L
                    activeClampedStart = false
                }

                isForegroundEntryEvent(eventType) && !pkg.isNullOrBlank() -> {
                    screenInteractive = true
                    if (activePackage == null) {
                        activePackage = pkg
                        activeClass = cls
                        activeStartMs = ts
                        activeClampedStart = false
                    } else if (activePackage == pkg) {
                        // Intra-app Activity transition: keep activeStartMs, update activeClass
                        activeClass = cls
                    } else {
                        // New package entered foreground before previous package emitted PAUSED
                        val prevPkg = activePackage!!
                        if (ts > activeStartMs) {
                            reconstructed.add(
                                RawInterval(
                                    packageName = prevPkg,
                                    startMs = activeStartMs,
                                    endMs = ts,
                                    isOngoing = false,
                                    clampedStart = activeClampedStart
                                )
                            )
                        }
                        activePackage = pkg
                        activeClass = cls
                        activeStartMs = ts
                        activeClampedStart = false
                    }
                }

                isForegroundExitEvent(eventType) && !pkg.isNullOrBlank() -> {
                    if (activePackage == pkg) {
                        // Only close if the pausing class matches current foreground class (or class unknown)
                        val isMatchingActivity =
                            activeClass == null || cls == null || activeClass == cls
                        if (isMatchingActivity) {
                            if (ts > activeStartMs) {
                                reconstructed.add(
                                    RawInterval(
                                        packageName = pkg,
                                        startMs = activeStartMs,
                                        endMs = ts,
                                        isOngoing = false,
                                        clampedStart = activeClampedStart
                                    )
                                )
                            }
                            activePackage = null
                            activeClass = null
                            activeStartMs = 0L
                            activeClampedStart = false
                        }
                    } else if (activePackage == null && reconstructed.isEmpty() && screenInteractive && ts > startTimeMs) {
                        // App was already in foreground prior to startTimeMs and paused inside window
                        reconstructed.add(
                            RawInterval(
                                packageName = pkg,
                                startMs = startTimeMs,
                                endMs = ts,
                                isOngoing = false,
                                clampedStart = true
                            )
                        )
                    }
                }
            }
        }

        // Handle currently active foreground session at query boundary
        val trailingPkg = activePackage
        if (includeOngoing && trailingPkg != null && screenInteractive && clampedEndMs > activeStartMs) {
            reconstructed.add(
                RawInterval(
                    packageName = trailingPkg,
                    startMs = activeStartMs,
                    endMs = clampedEndMs,
                    isOngoing = true,
                    clampedStart = activeClampedStart
                )
            )
        }

        // Coalesce back-to-back intervals of the same package separated by <= 750ms
        val coalesced = ArrayList<RawInterval>()
        for (interval in reconstructed) {
            if (IGNORED_SYSTEM_PACKAGES.contains(interval.packageName)) continue
            val meta = resolveAppMetadata(
                context.packageManager,
                interval.packageName,
                defaultLauncherPackages,
                metadataCache
            )
            if (meta.isLauncher) continue

            val previous = coalesced.lastOrNull()
            if (
                previous != null &&
                previous.packageName == interval.packageName &&
                !previous.isOngoing &&
                interval.startMs - previous.endMs <= INTRA_APP_COALESCE_GAP_MS
            ) {
                previous.endMs = max(previous.endMs, interval.endMs)
                previous.isOngoing = interval.isOngoing
            } else {
                coalesced.add(interval)
            }
        }

        val timezoneId = TimeZone.getDefault().id
        val output = ArrayList<Map<String, Any?>>(coalesced.size)
        for (item in coalesced) {
            val durationMs = item.endMs - item.startMs
            if (durationMs < MIN_VALID_SESSION_DURATION_MS) continue

            val meta = metadataCache[item.packageName] ?: resolveAppMetadata(
                context.packageManager,
                item.packageName,
                defaultLauncherPackages,
                metadataCache
            )

            output.add(
                mapOf(
                    "packageName" to item.packageName,
                    "appLabel" to meta.appLabel,
                    "osCategory" to meta.osCategory,
                    "startTimeMs" to item.startMs,
                    "endTimeMs" to item.endMs,
                    "durationSec" to (durationMs / 1000L).toInt(),
                    "isOngoing" to item.isOngoing,
                    "clampedStart" to item.clampedStart,
                    "timezone" to timezoneId
                )
            )
        }

        return output
    }

    private fun isForegroundEntryEvent(eventType: Int): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            eventType == UsageEvents.Event.ACTIVITY_RESUMED
        } else {
            @Suppress("DEPRECATION")
            eventType == UsageEvents.Event.MOVE_TO_FOREGROUND
        }
    }

    private fun isForegroundExitEvent(eventType: Int): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            eventType == UsageEvents.Event.ACTIVITY_PAUSED
        } else {
            @Suppress("DEPRECATION")
            eventType == UsageEvents.Event.MOVE_TO_BACKGROUND
        }
    }

    private fun isScreenInteractiveEvent(eventType: Int): Boolean {
        return eventType == EVENT_SCREEN_INTERACTIVE || eventType == EVENT_KEYGUARD_HIDDEN
    }

    private fun isSessionInterruptingSystemEvent(eventType: Int): Boolean {
        return eventType == EVENT_SCREEN_NON_INTERACTIVE ||
            eventType == EVENT_KEYGUARD_SHOWN ||
            eventType == EVENT_DEVICE_SHUTDOWN
    }

    private fun resolveLauncherPackages(pm: PackageManager): Set<String> {
        val intent = Intent(Intent.ACTION_MAIN).apply {
            addCategory(Intent.CATEGORY_HOME)
        }
        val resolveInfos = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.queryIntentActivities(intent, PackageManager.ResolveInfoFlags.of(0L))
        } else {
            @Suppress("DEPRECATION")
            pm.queryIntentActivities(intent, 0)
        }
        return resolveInfos.mapNotNull { it.activityInfo?.packageName }.toSet()
    }

    private fun resolveAppMetadata(
        pm: PackageManager,
        packageName: String,
        launcherPackages: Set<String>,
        cache: MutableMap<String, AppMetadata>
    ): AppMetadata {
        cache[packageName]?.let { return it }

        val isLauncher = launcherPackages.contains(packageName)
        var label = packageName
        var category = "UNDEFINED"

        try {
            val appInfo: ApplicationInfo = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                pm.getApplicationInfo(packageName, PackageManager.ApplicationInfoFlags.of(0L))
            } else {
                @Suppress("DEPRECATION")
                pm.getApplicationInfo(packageName, 0)
            }
            label = pm.getApplicationLabel(appInfo)?.toString()?.takeIf { it.isNotBlank() }
                ?: packageName

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                category = mapAndroidCategory(appInfo.category)
            }
        } catch (_: PackageManager.NameNotFoundException) {
            // Uninstalled app or work-profile package not visible to current user
        }

        return AppMetadata(
            appLabel = label,
            osCategory = category,
            isLauncher = isLauncher
        ).also { cache[packageName] = it }
    }

    private fun mapAndroidCategory(categoryId: Int): String {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return "UNDEFINED"
        return when (categoryId) {
            ApplicationInfo.CATEGORY_GAME -> "GAME"
            ApplicationInfo.CATEGORY_AUDIO -> "AUDIO"
            ApplicationInfo.CATEGORY_VIDEO -> "VIDEO"
            ApplicationInfo.CATEGORY_IMAGE -> "IMAGE"
            ApplicationInfo.CATEGORY_SOCIAL -> "SOCIAL"
            ApplicationInfo.CATEGORY_NEWS -> "NEWS"
            ApplicationInfo.CATEGORY_MAPS -> "MAPS"
            ApplicationInfo.CATEGORY_PRODUCTIVITY -> "PRODUCTIVITY"
            else -> "UNDEFINED"
        }
    }

    private fun listLaunchableApps(context: Context): List<Map<String, String>> {
        val pm = context.packageManager
        val launcherPackages = resolveLauncherPackages(pm)
        val mainIntent = Intent(Intent.ACTION_MAIN, null).apply {
            addCategory(Intent.CATEGORY_LAUNCHER)
        }
        val activities = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.queryIntentActivities(mainIntent, PackageManager.ResolveInfoFlags.of(0L))
        } else {
            @Suppress("DEPRECATION")
            pm.queryIntentActivities(mainIntent, 0)
        }

        val seen = HashSet<String>()
        val result = ArrayList<Map<String, String>>()
        for (info in activities) {
            val pkg = info.activityInfo?.packageName ?: continue
            if (pkg == context.packageName || launcherPackages.contains(pkg) || !seen.add(pkg)) {
                continue
            }
            val label = info.loadLabel(pm)?.toString()?.takeIf { it.isNotBlank() } ?: pkg
            result.add(
                mapOf(
                    "packageName" to pkg,
                    "appLabel" to label
                )
            )
        }
        result.sortBy { it["appLabel"]?.lowercase() ?: "" }
        return result
    }

    // UsageEvents.Event system event constants (available on Android API 29+, safe int values below)
    private val EVENT_SCREEN_INTERACTIVE = 15
    private val EVENT_SCREEN_NON_INTERACTIVE = 16
    private val EVENT_KEYGUARD_SHOWN = 17
    private val EVENT_KEYGUARD_HIDDEN = 18
    private val EVENT_DEVICE_SHUTDOWN = 26
}
