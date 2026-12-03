import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite/sqflite.dart';
import 'package:workmanager/workmanager.dart';

import 'package:life_analytics_mobile/services/usage_stats_service.dart';

/// Top-level background entrypoint invoked by Android WorkManager (every 15-60m).
@pragma('vm:entry-point')
void lifeAnalyticsBackgroundDispatcher() {
  Workmanager().executeTask((taskName, inputData) async {
    WidgetsFlutterBinding.ensureInitialized();
    final usageService = UsageStatsService();
    final syncQueue = OfflineSyncQueue(usageStatsService: usageService);
    try {
      await syncQueue.collectIncrementalToLocalQueue();
      final syncOptIn = await syncQueue.isCloudSyncEnabled();
      if (syncOptIn) {
        await syncQueue.flushPendingBatches();
      }
      return true;
    } catch (_) {
      // Returning false instructs Android WorkManager to apply backoff retry.
      return false;
    }
  });
}

/// Snapshot of local SQLite queue health displayed on the mobile dashboard.
class SyncQueueStatus {
  final int pendingCount;
  final int syncedCount;
  final int failedCount;
  final DateTime? lastCollectedAt;
  final DateTime? lastSyncedAt;
  final String? lastSyncError;
  final bool cloudSyncEnabled;
  final String backendBaseUrl;

  const SyncQueueStatus({
    required this.pendingCount,
    required this.syncedCount,
    required this.failedCount,
    required this.lastCollectedAt,
    required this.lastSyncedAt,
    required this.lastSyncError,
    required this.cloudSyncEnabled,
    required this.backendBaseUrl,
  });
}

/// Result summary of a single sync cycle.
class SyncExecutionResult {
  final bool skippedBecauseOptOut;
  final int uploadedCount;
  final int duplicateCount;
  final int remainingPendingCount;
  final String? errorMessage;

  const SyncExecutionResult({
    required this.skippedBecauseOptOut,
    required this.uploadedCount,
    required this.duplicateCount,
    required this.remainingPendingCount,
    this.errorMessage,
  });
}

/// Local-first SQLite event buffer and exponential-backoff batch uploader
/// targeting FastAPI `POST /api/v1/events/ingest`.
class OfflineSyncQueue {
  static const String workManagerUniqueName =
      'com.lifeanalytics.periodic_usage_collector';
  static const String workManagerTaskName = 'collect_and_sync_usage_events';

  static const String prefCloudSyncOptIn = 'la_cloud_sync_opt_in_v1';
  static const String prefBackendBaseUrl = 'la_backend_base_url_v1';
  static const String prefUserIdUuid = 'la_user_uuid_v1';
  static const String prefDeviceAuthToken = 'la_device_bearer_token_v1';
  static const String prefLastCollectedEndMs = 'la_last_collected_end_ms_v1';
  static const String prefLastSyncedAtMs = 'la_last_synced_at_ms_v1';
  static const String prefLastSyncError = 'la_last_sync_error_v1';

  static const String defaultBackendBaseUrl = 'http://10.0.2.2:8000';
  static const int maxBatchSize = 200;
  static const int overlapSafetyBufferMs = 120 * 1000; // 2-minute overlap guard

  final UsageStatsService _usageStatsService;
  final http.Client _httpClient;
  Database? _db;

  OfflineSyncQueue({
    required UsageStatsService usageStatsService,
    http.Client? httpClient,
  })  : _usageStatsService = usageStatsService,
        _httpClient = httpClient ?? http.Client();

  /// Initializes Android WorkManager periodic job (battery-safe 30-minute window).
  static Future<void> initializeBackgroundWorker() async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      return;
    }
    await Workmanager().initialize(lifeAnalyticsBackgroundDispatcher);
    await Workmanager().registerPeriodicTask(
      workManagerUniqueName,
      workManagerTaskName,
      frequency: const Duration(minutes: 30),
      existingWorkPolicy: ExistingWorkPolicy.keep,
      constraints: Constraints(
        networkType: NetworkType.not_required,
        requiresBatteryNotLow: true,
      ),
      backoffPolicy: BackoffPolicy.exponential,
      backoffPolicyDelay: const Duration(minutes: 5),
    );
  }

  Future<Database> _getDatabase() async {
    if (_db != null && _db!.isOpen) {
      return _db!;
    }
    final dir = await getApplicationDocumentsDirectory();
    final dbPath = '${dir.path}/life_analytics_offline_queue.db';
    _db = await openDatabase(
      dbPath,
      version: 1,
      onCreate: (Database db, int version) async {
        await db.execute('''
          CREATE TABLE usage_event_queue (
            idempotency_key TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            source TEXT NOT NULL,
            package_name TEXT NOT NULL,
            app_label TEXT NOT NULL,
            os_category TEXT NOT NULL,
            start_time_utc TEXT NOT NULL,
            end_time_utc TEXT NOT NULL,
            duration_sec INTEGER NOT NULL CHECK (duration_sec >= 0),
            clamped_start INTEGER NOT NULL DEFAULT 0,
            timezone TEXT NOT NULL,
            sync_status TEXT NOT NULL DEFAULT 'pending',
            retry_count INTEGER NOT NULL DEFAULT 0,
            next_retry_at_ms INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            created_at_ms INTEGER NOT NULL,
            synced_at_ms INTEGER
          )
        ''');
        await db.execute('''
          CREATE INDEX idx_queue_status_retry
          ON usage_event_queue (sync_status, next_retry_at_ms)
        ''');
        await db.execute('''
          CREATE INDEX idx_queue_start_time
          ON usage_event_queue (start_time_utc DESC)
        ''');
      },
    );
    return _db!;
  }

  Future<bool> isCloudSyncEnabled() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(prefCloudSyncOptIn) ?? false;
  }

  Future<void> setCloudSyncEnabled(bool enabled) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(prefCloudSyncOptIn, enabled);
  }

  Future<String> getBackendBaseUrl() async {
    final prefs = await SharedPreferences.getInstance();
    final configured = prefs.getString(prefBackendBaseUrl)?.trim();
    if (configured == null || configured.isEmpty) {
      return defaultBackendBaseUrl;
    }
    return configured.endsWith('/')
        ? configured.substring(0, configured.length - 1)
        : configured;
  }

  Future<void> setBackendBaseUrl(String url) async {
    final prefs = await SharedPreferences.getInstance();
    final normalized = url.trim().endsWith('/')
        ? url.trim().substring(0, url.trim().length - 1)
        : url.trim();
    await prefs.setString(prefBackendBaseUrl, normalized);
  }

  /// Retrieves or creates a local user UUID v4 (or links to authenticated account UUID).
  Future<String> getOrCreateUserUuid() async {
    final prefs = await SharedPreferences.getInstance();
    final existing = prefs.getString(prefUserIdUuid);
    if (existing != null && existing.length == 36 && existing.contains('-')) {
      return existing;
    }
    final generated = UsageStatsService.generateRandomUuidV4();
    await prefs.setString(prefUserIdUuid, generated);
    return generated;
  }

  Future<void> setUserUuid(String userUuid) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(prefUserIdUuid, userUuid.trim());
  }

  /// Collects finalized foreground intervals since the last cursor into local SQLite.
  /// Ongoing intervals (`isOngoing == true`) are excluded until the user exits the app.
  Future<int> collectIncrementalToLocalQueue() async {
    final prefs = await SharedPreferences.getInstance();
    final now = DateTime.now();
    final startOfToday = DateTime(now.year, now.month, now.day);

    final lastEndMs = prefs.getInt(prefLastCollectedEndMs);
    final queryStart = lastEndMs != null
        ? DateTime.fromMillisecondsSinceEpoch(
            math.max(
              lastEndMs - overlapSafetyBufferMs,
              now.subtract(const Duration(days: 7)).millisecondsSinceEpoch,
            ),
          )
        : startOfToday;

    if (!now.isAfter(queryStart)) {
      return 0;
    }

    final intervals = await _usageStatsService.queryUsageIntervals(
      startTime: queryStart,
      endTime: now,
      includeOngoing: false,
    );

    final finalized = intervals.where((e) => !e.isOngoing).toList();
    if (finalized.isEmpty) {
      await prefs.setInt(prefLastCollectedEndMs, now.millisecondsSinceEpoch);
      return 0;
    }

    final db = await _getDatabase();
    final nowMs = now.millisecondsSinceEpoch;
    int insertedCount = 0;

    await db.transaction((txn) async {
      for (final item in finalized) {
        final row = item.toSqliteMap()
          ..addAll(<String, Object?>{
            'sync_status': 'pending',
            'retry_count': 0,
            'next_retry_at_ms': 0,
            'created_at_ms': nowMs,
          });
        final rowId = await txn.insert(
          'usage_event_queue',
          row,
          conflictAlgorithm: ConflictAlgorithm.ignore,
        );
        if (rowId != 0) {
          insertedCount += 1;
        }
      }
    });

    int latestFinalizedEndMs = lastEndMs ?? queryStart.millisecondsSinceEpoch;
    for (final item in finalized) {
      final endMs = item.endTimeUtc.millisecondsSinceEpoch;
      if (endMs > latestFinalizedEndMs) {
        latestFinalizedEndMs = endMs;
      }
    }
    await prefs.setInt(prefLastCollectedEndMs, latestFinalizedEndMs);
    return insertedCount;
  }

  /// Reads stored local intervals within `[startUtc, endUtc]` so Today's summary works
  /// reliably even across phone reboots or OS UsageEvents rolling window eviction.
  Future<List<MobileUsageInterval>> queryLocalStoredIntervals({
    required DateTime startUtc,
    required DateTime endUtc,
  }) async {
    if (kIsWeb) return const <MobileUsageInterval>[];
    final db = await _getDatabase();
    final rows = await db.query(
      'usage_event_queue',
      where: 'end_time_utc > ? AND start_time_utc < ?',
      whereArgs: <Object?>[
        startUtc.toUtc().toIso8601String(),
        endUtc.toUtc().toIso8601String(),
      ],
      orderBy: 'start_time_utc ASC',
    );
    return rows.map(MobileUsageInterval.fromSqliteMap).toList();
  }

  /// Computes Exponential Backoff with Full Jitter in milliseconds.
  static int computeBackoffDelayMs(int retryCount, {math.Random? random}) {
    final rng = random ?? math.Random();
    final cappedExponent = math.min(math.max(retryCount, 0), 6);
    final baseDelayMs = 30 * 1000 * (1 << cappedExponent); // 30s .. 1920s
    final jitterFactor = 0.5 + (rng.nextDouble() * 0.5);
    return (baseDelayMs * jitterFactor).round();
  }

  /// Flushes eligible `pending` batches to FastAPI `/api/v1/events/ingest`
  /// ONLY if the user has explicitly enabled Cloud Sync.
  Future<SyncExecutionResult> flushPendingBatches() async {
    final optIn = await isCloudSyncEnabled();
    final db = await _getDatabase();

    if (!optIn) {
      final pending = Sqflite.firstIntValue(
            await db.rawQuery(
              "SELECT COUNT(*) FROM usage_event_queue WHERE sync_status = 'pending'",
            ),
          ) ??
          0;
      return SyncExecutionResult(
        skippedBecauseOptOut: true,
        uploadedCount: 0,
        duplicateCount: 0,
        remainingPendingCount: pending,
      );
    }

    final prefs = await SharedPreferences.getInstance();
    final baseUrl = await getBackendBaseUrl();
    final userUuid = await getOrCreateUserUuid();
    final deviceUuid = await _usageStatsService.getOrCreateDeviceId();
    final excludedApps =
        (await _usageStatsService.getUserExcludedPackages()).toList()..sort();
    final bearerToken = prefs.getString(prefDeviceAuthToken);

    int totalUploaded = 0;
    int totalDuplicates = 0;
    String? fatalError;

    while (true) {
      final nowMs = DateTime.now().millisecondsSinceEpoch;
      final rows = await db.query(
        'usage_event_queue',
        where: "sync_status = 'pending' AND next_retry_at_ms <= ?",
        whereArgs: <Object?>[nowMs],
        orderBy: 'start_time_utc ASC',
        limit: maxBatchSize,
      );

      if (rows.isEmpty) {
        break;
      }

      final intervals = rows.map(MobileUsageInterval.fromSqliteMap).toList();
      final keys = intervals.map((e) => e.idempotencyKey).toList();

      final requestBody = <String, dynamic>{
        'user_id': userUuid,
        'device_id': deviceUuid,
        'platform': 'android',
        'excluded_apps': excludedApps,
        'events': intervals.map((e) => e.toIngestPayload()).toList(),
      };

      final headers = <String, String>{
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        if (bearerToken != null && bearerToken.isNotEmpty)
          'Authorization': 'Bearer $bearerToken',
      };

      try {
        final uri = Uri.parse('$baseUrl/api/v1/events/ingest');
        final response = await _httpClient
            .post(
              uri,
              headers: headers,
              body: jsonEncode(requestBody),
            )
            .timeout(const Duration(seconds: 15));

        if (response.statusCode >= 200 && response.statusCode < 300) {
          int batchInserted = intervals.length;
          int batchDuplicates = 0;
          try {
            final decoded = jsonDecode(response.body);
            if (decoded is Map<String, dynamic>) {
              batchInserted =
                  (decoded['inserted_count'] as num?)?.toInt() ?? batchInserted;
              batchDuplicates =
                  (decoded['duplicate_count'] as num?)?.toInt() ?? 0;
            }
          } catch (_) {
            // Keep default batch counts if body lacks optional counters
          }

          await _markBatchSynced(db, keys, nowMs);
          totalUploaded += batchInserted;
          totalDuplicates += batchDuplicates;
          await prefs.setInt(prefLastSyncedAtMs, nowMs);
          await prefs.remove(prefLastSyncError);
        } else if (response.statusCode == 400 || response.statusCode == 422) {
          fatalError =
              'Schema rejected (${response.statusCode}): ${response.body}';
          await _markBatchPermanentFailure(db, keys, fatalError);
          await prefs.setString(prefLastSyncError, fatalError);
          break;
        } else {
          fatalError =
              'Server returned HTTP ${response.statusCode}; scheduled exponential backoff.';
          await _scheduleBatchRetry(db, rows, fatalError);
          await prefs.setString(prefLastSyncError, fatalError);
          break;
        }
      } catch (err) {
        fatalError = 'Network/timeout during sync: $err';
        await _scheduleBatchRetry(db, rows, fatalError);
        await prefs.setString(prefLastSyncError, fatalError);
        break;
      }
    }

    final remainingPending = Sqflite.firstIntValue(
          await db.rawQuery(
            "SELECT COUNT(*) FROM usage_event_queue WHERE sync_status = 'pending'",
          ),
        ) ??
        0;

    return SyncExecutionResult(
      skippedBecauseOptOut: false,
      uploadedCount: totalUploaded,
      duplicateCount: totalDuplicates,
      remainingPendingCount: remainingPending,
      errorMessage: fatalError,
    );
  }

  Future<void> _markBatchSynced(
    Database db,
    List<String> keys,
    int syncedAtMs,
  ) async {
    final batch = db.batch();
    for (final key in keys) {
      batch.update(
        'usage_event_queue',
        <String, Object?>{
          'sync_status': 'synced',
          'synced_at_ms': syncedAtMs,
          'last_error': null,
        },
        where: 'idempotency_key = ?',
        whereArgs: <Object?>[key],
      );
    }
    await batch.commit(noResult: true);
  }

  Future<void> _markBatchPermanentFailure(
    Database db,
    List<String> keys,
    String reason,
  ) async {
    final batch = db.batch();
    for (final key in keys) {
      batch.update(
        'usage_event_queue',
        <String, Object?>{
          'sync_status': 'failed_permanent',
          'last_error': reason,
        },
        where: 'idempotency_key = ?',
        whereArgs: <Object?>[key],
      );
    }
    await batch.commit(noResult: true);
  }

  Future<void> _scheduleBatchRetry(
    Database db,
    List<Map<String, Object?>> rows,
    String errorReason,
  ) async {
    final nowMs = DateTime.now().millisecondsSinceEpoch;
    final batch = db.batch();
    for (final row in rows) {
      final key = row['idempotency_key'] as String;
      final prevRetries = (row['retry_count'] as num?)?.toInt() ?? 0;
      final nextRetry = nowMs + computeBackoffDelayMs(prevRetries);
      batch.update(
        'usage_event_queue',
        <String, Object?>{
          'retry_count': prevRetries + 1,
          'next_retry_at_ms': nextRetry,
          'last_error': errorReason,
        },
        where: 'idempotency_key = ?',
        whereArgs: <Object?>[key],
      );
    }
    await batch.commit(noResult: true);
  }

  /// Inspects SQLite counts and preferences for the Mobile Sync Status panel.
  Future<SyncQueueStatus> getQueueStatus() async {
    final prefs = await SharedPreferences.getInstance();
    final cloudOptIn = prefs.getBool(prefCloudSyncOptIn) ?? false;
    final backendUrl = await getBackendBaseUrl();
    final lastCollectedMs = prefs.getInt(prefLastCollectedEndMs);
    final lastSyncedMs = prefs.getInt(prefLastSyncedAtMs);
    final lastErr = prefs.getString(prefLastSyncError);

    if (kIsWeb) {
      return SyncQueueStatus(
        pendingCount: 0,
        syncedCount: 0,
        failedCount: 0,
        lastCollectedAt: null,
        lastSyncedAt: null,
        lastSyncError: lastErr,
        cloudSyncEnabled: cloudOptIn,
        backendBaseUrl: backendUrl,
      );
    }

    final db = await _getDatabase();
    final grouped = await db.rawQuery('''
      SELECT sync_status, COUNT(*) AS cnt
      FROM usage_event_queue
      GROUP BY sync_status
    ''');

    int pending = 0;
    int synced = 0;
    int failed = 0;
    for (final row in grouped) {
      final status = row['sync_status'] as String?;
      final count = (row['cnt'] as num?)?.toInt() ?? 0;
      if (status == 'pending') pending = count;
      if (status == 'synced') synced = count;
      if (status == 'failed_permanent') failed = count;
    }

    return SyncQueueStatus(
      pendingCount: pending,
      syncedCount: synced,
      failedCount: failed,
      lastCollectedAt: lastCollectedMs != null
          ? DateTime.fromMillisecondsSinceEpoch(lastCollectedMs)
          : null,
      lastSyncedAt: lastSyncedMs != null
          ? DateTime.fromMillisecondsSinceEpoch(lastSyncedMs)
          : null,
      lastSyncError: lastErr,
      cloudSyncEnabled: cloudOptIn,
      backendBaseUrl: backendUrl,
    );
  }

  /// Right-to-Erasure: purges all locally buffered SQLite usage records & sync cursors.
  Future<int> eraseAllLocalData() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(prefLastCollectedEndMs);
    await prefs.remove(prefLastSyncedAtMs);
    await prefs.remove(prefLastSyncError);

    if (kIsWeb) return 0;
    final db = await _getDatabase();
    return db.delete('usage_event_queue');
  }
}
