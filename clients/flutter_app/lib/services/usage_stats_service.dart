import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Normalized foreground usage interval reconstructed from Android UsageEvents.
class MobileUsageInterval {
  final String idempotencyKey;
  final String deviceId;
  final String packageName;
  final String appLabel;
  final String osCategory;
  final DateTime startTimeUtc;
  final DateTime endTimeUtc;
  final int durationSec;
  final bool isOngoing;
  final bool clampedStart;
  final String timezone;

  const MobileUsageInterval({
    required this.idempotencyKey,
    required this.deviceId,
    required this.packageName,
    required this.appLabel,
    required this.osCategory,
    required this.startTimeUtc,
    required this.endTimeUtc,
    required this.durationSec,
    required this.isOngoing,
    required this.clampedStart,
    required this.timezone,
  });

  /// Converts this interval into the exact `RawEventItem` JSON contract expected
  /// inside `BatchEventIngestRequest.events` by FastAPI `POST /api/v1/events/ingest`
  /// (`ConfigDict(extra="forbid")` in `backend/app/schemas.py`).
  Map<String, dynamic> toIngestPayload() {
    return <String, dynamic>{
      'idempotency_key': idempotencyKey,
      'source': 'android_usagestats',
      'start_time': startTimeUtc.toIso8601String(),
      'end_time': endTimeUtc.toIso8601String(),
      'duration_sec': durationSec,
      'app_name': appLabel,
      'window_title': appLabel,
      'url': null,
      'is_afk': false,
      'payload_metadata': <String, dynamic>{
        'package_name': packageName,
        'os_category': osCategory,
        'timezone': timezone,
        'clamped_start': clampedStart,
        'collector': 'life_analytics_flutter_v1',
      },
    };
  }

  Map<String, dynamic> toSqliteMap() {
    return <String, dynamic>{
      'idempotency_key': idempotencyKey,
      'device_id': deviceId,
      'source': 'android_usagestats',
      'package_name': packageName,
      'app_label': appLabel,
      'os_category': osCategory,
      'start_time_utc': startTimeUtc.toIso8601String(),
      'end_time_utc': endTimeUtc.toIso8601String(),
      'duration_sec': durationSec,
      'clamped_start': clampedStart ? 1 : 0,
      'timezone': timezone,
    };
  }

  factory MobileUsageInterval.fromSqliteMap(Map<String, Object?> row) {
    return MobileUsageInterval(
      idempotencyKey: row['idempotency_key'] as String,
      deviceId: row['device_id'] as String,
      packageName: row['package_name'] as String,
      appLabel: row['app_label'] as String,
      osCategory: (row['os_category'] as String?) ?? 'UNDEFINED',
      startTimeUtc: DateTime.parse(row['start_time_utc'] as String).toUtc(),
      endTimeUtc: DateTime.parse(row['end_time_utc'] as String).toUtc(),
      durationSec: (row['duration_sec'] as num).toInt(),
      isOngoing: false,
      clampedStart: ((row['clamped_start'] as num?)?.toInt() ?? 0) == 1,
      timezone: (row['timezone'] as String?) ?? 'Asia/Ho_Chi_Minh',
    );
  }
}

/// Aggregated per-app usage metrics for Today's Real App Usage summary screen.
class AppUsageSummary {
  final String packageName;
  final String appLabel;
  final String osCategory;
  final int totalDurationSec;
  final int sessionCount;
  final bool hasOngoingSession;

  const AppUsageSummary({
    required this.packageName,
    required this.appLabel,
    required this.osCategory,
    required this.totalDurationSec,
    required this.sessionCount,
    required this.hasOngoingSession,
  });
}

/// Metadata for an installed launchable Android app used in the App Exclusion UI.
class InstalledAppInfo {
  final String packageName;
  final String appLabel;

  const InstalledAppInfo({
    required this.packageName,
    required this.appLabel,
  });
}

/// Wraps the native Kotlin `UsageStatsPlugin` MethodChannel and enforces
/// local-first privacy filtering before data reaches SQLite or network sync.
class UsageStatsService {
  static const MethodChannel _channel = MethodChannel(
    'com.lifeanalytics.app/usage_stats',
  );

  static const String prefConsentAccepted = 'la_privacy_consent_accepted_v1';
  static const String prefDeviceId = 'la_installation_device_id_v1';
  static const String prefUserExcludedPackages = 'la_user_excluded_packages_v1';
  static const String prefPauseUntilEpochMs = 'la_pause_tracking_until_ms_v1';
  static const String prefEnforceSensitiveBlacklist =
      'la_enforce_sensitive_blacklist_v1';

  /// Built-in privacy blacklist: banking, e-wallets, password managers, and
  /// 2FA authenticators are dropped locally in RAM before persistence.
  static const Set<String> defaultSensitivePackages = <String>{
    // Vietnamese & regional banking / digital wallets
    'com.VCB',
    'vn.com.techcombank.bb.app',
    'com.mbmobile',
    'com.vnpay.bidv',
    'com.vietinbank.ipay',
    'com.tpb.mb.gprsandroid',
    'vn.acabank.acbone',
    'com.sacombank.ewallet',
    'com.vn.momo',
    'vn.zalopay.app',
    'com.vnpay.wallet',
    // Password vaults & authenticators
    'com.x8bit.bitwarden',
    'com.agilebits.onepassword',
    'com.lastpass.lpandroid',
    'keepass2android.keepass2android',
    'com.dashlane',
    'com.google.android.apps.authenticator2',
    'com.azure.authenticator',
    'com.duosecurity.duomobile',
    'org.thoughtcrime.securesms',
  };

  static const List<String> _sensitiveKeywords = <String>[
    '.bank',
    'banking',
    'ewallet',
    'authenticator',
    'keychain',
    'password',
    'passkey',
    'crypto.wallet',
    'metamask',
    'trustwallet',
  ];

  final MethodChannel _methodChannel;

  UsageStatsService({MethodChannel? channel})
      : _methodChannel = channel ?? _channel;

  /// Checks whether the user has accepted the Prominent In-App Privacy Disclosure.
  Future<bool> hasAcceptedPrivacyConsent() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(prefConsentAccepted) ?? false;
  }

  Future<void> setPrivacyConsentAccepted(bool accepted) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(prefConsentAccepted, accepted);
  }

  /// Generates or retrieves a random RFC-4122 UUID v4 installation identifier
  /// (never hardware IMEI/MAC, compatible with FastAPI `device_id: UUID`).
  Future<String> getOrCreateDeviceId() async {
    final prefs = await SharedPreferences.getInstance();
    final existing = prefs.getString(prefDeviceId);
    if (existing != null && existing.length == 36 && existing.contains('-')) {
      return existing;
    }
    final generated = generateRandomUuidV4();
    await prefs.setString(prefDeviceId, generated);
    return generated;
  }

  /// Generates a cryptographically random UUID v4 string (`xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx`).
  static String generateRandomUuidV4() {
    final rng = math.Random.secure();
    final bytes = List<int>.generate(16, (_) => rng.nextInt(256));
    bytes[6] = (bytes[6] & 0x0f) | 0x40; // version 4
    bytes[8] = (bytes[8] & 0x3f) | 0x80; // RFC-4122 variant
    String hexSlice(int start, int end) => bytes
        .sublist(start, end)
        .map((b) => b.toRadixString(16).padLeft(2, '0'))
        .join();
    return '${hexSlice(0, 4)}-${hexSlice(4, 6)}-${hexSlice(6, 8)}-${hexSlice(8, 10)}-${hexSlice(10, 16)}';
  }

  /// Calls Android `AppOpsManager` via MethodChannel to check `OPSTR_GET_USAGE_STATS`.
  /// Returns `false` cleanly on non-Android platforms or when permission is denied.
  Future<bool> hasUsagePermission() async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      return false;
    }
    try {
      final granted = await _methodChannel.invokeMethod<bool>(
        'hasUsagePermission',
      );
      return granted ?? false;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }

  /// Opens Android's system "Usage data access" screen for LifeAnalytics.
  Future<bool> openUsageAccessSettings() async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      return false;
    }
    try {
      final opened = await _methodChannel.invokeMethod<bool>(
        'openUsageAccessSettings',
      );
      return opened ?? false;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }

  /// Returns whether tracking is currently paused by the user.
  Future<DateTime?> getPausedUntil() async {
    final prefs = await SharedPreferences.getInstance();
    final ms = prefs.getInt(prefPauseUntilEpochMs);
    if (ms == null) return null;
    final pausedUntil = DateTime.fromMillisecondsSinceEpoch(ms);
    if (pausedUntil.isBefore(DateTime.now())) {
      await prefs.remove(prefPauseUntilEpochMs);
      return null;
    }
    return pausedUntil;
  }

  Future<void> pauseTrackingFor(Duration duration) async {
    final prefs = await SharedPreferences.getInstance();
    final until = DateTime.now().add(duration).millisecondsSinceEpoch;
    await prefs.setInt(prefPauseUntilEpochMs, until);
  }

  Future<void> resumeTracking() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(prefPauseUntilEpochMs);
  }

  Future<bool> isSensitiveBlacklistEnabled() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(prefEnforceSensitiveBlacklist) ?? true;
  }

  Future<void> setSensitiveBlacklistEnabled(bool enabled) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(prefEnforceSensitiveBlacklist, enabled);
  }

  Future<Set<String>> getUserExcludedPackages() async {
    final prefs = await SharedPreferences.getInstance();
    final list = prefs.getStringList(prefUserExcludedPackages) ?? const <String>[];
    return list.toSet();
  }

  Future<void> toggleUserExcludedPackage(String packageName, bool exclude) async {
    final prefs = await SharedPreferences.getInstance();
    final current = (prefs.getStringList(prefUserExcludedPackages) ?? <String>[])
        .toSet();
    if (exclude) {
      current.add(packageName.trim());
    } else {
      current.remove(packageName.trim());
    }
    final sorted = current.toList()..sort();
    await prefs.setStringList(prefUserExcludedPackages, sorted);
  }

  /// Evaluates whether a package must be dropped on-device before persistence.
  static bool shouldExcludePackage({
    required String packageName,
    required Set<String> userExcludedPackages,
    required bool enforceSensitiveBlacklist,
  }) {
    final normalized = packageName.trim();
    if (normalized.isEmpty) return true;
    if (userExcludedPackages.contains(normalized)) return true;

    if (enforceSensitiveBlacklist) {
      if (defaultSensitivePackages.contains(normalized)) return true;
      final lower = normalized.toLowerCase();
      for (final keyword in _sensitiveKeywords) {
        if (lower.contains(keyword)) {
          return true;
        }
      }
    }
    return false;
  }

  /// Computes a deterministic 128-bit collision-resistant idempotency key
  /// from `(deviceId, packageName, startMs, endMs)` without external native deps.
  ///
  /// Guarantees that repeated incremental polls over overlapping windows yield
  /// the exact same `idempotency_key` for deduplication in SQLite & PostgreSQL.
  static String generateIdempotencyKey({
    required String deviceId,
    required String packageName,
    required int startTimeMs,
    required int endTimeMs,
  }) {
    final canonical = '$deviceId|$packageName|$startTimeMs|$endTimeMs';
    final bytes = utf8.encode(canonical);

    int laneA = 0x6c696665416e616c; // "lifeAnal" seed
    int laneB = 0x7974696373563130; // "yticsV10" seed
    const int mask64 = 0x7FFFFFFFFFFFFFFF;

    for (int i = 0; i < bytes.length; i++) {
      final b = bytes[i];
      laneA = ((laneA ^ b) * 0x100000001b3) & mask64;
      laneA = (((laneA << 13) | (laneA >> 50)) ^ (i * 0x9e3779b9)) & mask64;

      laneB = ((laneB + b + i) * 0x9ddfea08eb382d69) & mask64;
      laneB = (((laneB << 17) | (laneB >> 46)) ^ laneA) & mask64;
    }

    // Final avalanche mixing
    laneA = ((laneA ^ (laneA >> 31) ^ laneB) * 0xff51afd7ed558ccd) & mask64;
    laneB = ((laneB ^ (laneB >> 29) ^ laneA) * 0xc4ceb9fe1a85ec53) & mask64;

    final hexA = laneA.toRadixString(16).padLeft(16, '0');
    final hexB = laneB.toRadixString(16).padLeft(16, '0');
    return 'la_mob_${hexA}_$hexB';
  }

  /// Queries real foreground usage intervals from Android `UsageStatsManager`,
  /// dropping paused windows and privacy-blacklisted packages locally in memory.
  Future<List<MobileUsageInterval>> queryUsageIntervals({
    required DateTime startTime,
    required DateTime endTime,
    bool includeOngoing = false,
  }) async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      return const <MobileUsageInterval>[];
    }

    final consented = await hasAcceptedPrivacyConsent();
    if (!consented) {
      return const <MobileUsageInterval>[];
    }

    final pausedUntil = await getPausedUntil();
    if (pausedUntil != null && pausedUntil.isAfter(DateTime.now())) {
      return const <MobileUsageInterval>[];
    }

    final hasPerm = await hasUsagePermission();
    if (!hasPerm) {
      return const <MobileUsageInterval>[];
    }

    final deviceId = await getOrCreateDeviceId();
    final userExcluded = await getUserExcludedPackages();
    final enforceSensitive = await isSensitiveBlacklistEnabled();

    List<dynamic>? rawList;
    try {
      rawList = await _methodChannel.invokeMethod<List<dynamic>>(
        'queryUsageEvents',
        <String, dynamic>{
          'startTimeMs': startTime.millisecondsSinceEpoch,
          'endTimeMs': endTime.millisecondsSinceEpoch,
          'includeOngoing': includeOngoing,
        },
      );
    } on PlatformException {
      return const <MobileUsageInterval>[];
    } on MissingPluginException {
      return const <MobileUsageInterval>[];
    }

    if (rawList == null || rawList.isEmpty) {
      return const <MobileUsageInterval>[];
    }

    final filtered = <MobileUsageInterval>[];
    for (final rawItem in rawList) {
      if (rawItem is! Map) continue;
      final map = Map<String, dynamic>.from(rawItem);

      final pkg = (map['packageName'] as String?)?.trim() ?? '';
      if (shouldExcludePackage(
        packageName: pkg,
        userExcludedPackages: userExcluded,
        enforceSensitiveBlacklist: enforceSensitive,
      )) {
        continue;
      }

      final startMs = (map['startTimeMs'] as num?)?.toInt() ?? 0;
      final endMs = (map['endTimeMs'] as num?)?.toInt() ?? 0;
      final durationSec = (map['durationSec'] as num?)?.toInt() ??
          ((endMs - startMs) ~/ 1000);

      if (startMs <= 0 || endMs <= startMs || durationSec <= 0) {
        continue;
      }

      final isOngoing = (map['isOngoing'] as bool?) ?? false;
      final clampedStart = (map['clampedStart'] as bool?) ?? false;
      final appLabel = (map['appLabel'] as String?)?.trim().isNotEmpty == true
          ? (map['appLabel'] as String).trim()
          : pkg;
      final osCategory = (map['osCategory'] as String?) ?? 'UNDEFINED';
      final timezone = (map['timezone'] as String?) ?? 'Asia/Ho_Chi_Minh';

      final idempotencyKey = generateIdempotencyKey(
        deviceId: deviceId,
        packageName: pkg,
        startTimeMs: startMs,
        endTimeMs: endMs,
      );

      filtered.add(
        MobileUsageInterval(
          idempotencyKey: idempotencyKey,
          deviceId: deviceId,
          packageName: pkg,
          appLabel: appLabel,
          osCategory: osCategory,
          startTimeUtc:
              DateTime.fromMillisecondsSinceEpoch(startMs, isUtc: true),
          endTimeUtc: DateTime.fromMillisecondsSinceEpoch(endMs, isUtc: true),
          durationSec: durationSec,
          isOngoing: isOngoing,
          clampedStart: clampedStart,
          timezone: timezone,
        ),
      );
    }

    return filtered;
  }

  /// Aggregates intervals into per-app summaries sorted by descending foreground time.
  static List<AppUsageSummary> summarizeByApp(
    List<MobileUsageInterval> intervals,
  ) {
    final grouped = <String, _MutableAppBucket>{};
    for (final item in intervals) {
      final bucket = grouped.putIfAbsent(
        item.packageName,
        () => _MutableAppBucket(
          packageName: item.packageName,
          appLabel: item.appLabel,
          osCategory: item.osCategory,
        ),
      );
      bucket.totalDurationSec += item.durationSec;
      bucket.sessionCount += 1;
      if (item.isOngoing) {
        bucket.hasOngoingSession = true;
      }
    }

    final summaries = grouped.values
        .map(
          (b) => AppUsageSummary(
            packageName: b.packageName,
            appLabel: b.appLabel,
            osCategory: b.osCategory,
            totalDurationSec: b.totalDurationSec,
            sessionCount: b.sessionCount,
            hasOngoingSession: b.hasOngoingSession,
          ),
        )
        .toList();

    summaries.sort((a, b) => b.totalDurationSec.compareTo(a.totalDurationSec));
    return summaries;
  }

  /// Queries launchable user apps on Android so users can customize exclusions.
  Future<List<InstalledAppInfo>> getInstalledLaunchableApps() async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      return const <InstalledAppInfo>[];
    }
    try {
      final raw = await _methodChannel.invokeMethod<List<dynamic>>(
        'getInstalledLaunchableApps',
      );
      if (raw == null) return const <InstalledAppInfo>[];
      return raw
          .whereType<Map>()
          .map((item) {
            final map = Map<String, dynamic>.from(item);
            return InstalledAppInfo(
              packageName: (map['packageName'] as String?) ?? '',
              appLabel: (map['appLabel'] as String?) ?? '',
            );
          })
          .where((app) => app.packageName.isNotEmpty)
          .toList();
    } on PlatformException {
      return const <InstalledAppInfo>[];
    } on MissingPluginException {
      return const <InstalledAppInfo>[];
    }
  }
}

class _MutableAppBucket {
  final String packageName;
  final String appLabel;
  final String osCategory;
  int totalDurationSec = 0;
  int sessionCount = 0;
  bool hasOngoingSession = false;

  _MutableAppBucket({
    required this.packageName,
    required this.appLabel,
    required this.osCategory,
  });
}
