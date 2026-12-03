import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import 'package:life_analytics_mobile/services/offline_sync_queue.dart';
import 'package:life_analytics_mobile/services/usage_stats_service.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await OfflineSyncQueue.initializeBackgroundWorker();
  runApp(const LifeAnalyticsMobileApp());
}

class LifeAnalyticsMobileApp extends StatelessWidget {
  const LifeAnalyticsMobileApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'LifeAnalytics Mobile',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF0F766E),
          brightness: Brightness.light,
        ),
      ),
      home: const MobileCollectorShell(),
    );
  }
}

class MobileCollectorShell extends StatefulWidget {
  const MobileCollectorShell({super.key});

  @override
  State<MobileCollectorShell> createState() => _MobileCollectorShellState();
}

class _MobileCollectorShellState extends State<MobileCollectorShell>
    with WidgetsBindingObserver {
  late final UsageStatsService _usageService;
  late final OfflineSyncQueue _syncQueue;
  final TextEditingController _backendUrlController = TextEditingController();
  final TextEditingController _customPackageController =
      TextEditingController();

  bool _isLoading = true;
  bool _isSyncing = false;
  bool _consentAccepted = false;
  bool _hasUsagePermission = false;
  bool _sensitiveBlacklistEnabled = true;
  DateTime? _pausedUntil;

  int _selectedTabIndex = 0;
  List<AppUsageSummary> _todaySummaries = const <AppUsageSummary>[];
  int _todayTotalSec = 0;
  int _todaySessionCount = 0;

  Set<String> _userExcludedPackages = const <String>{};
  List<InstalledAppInfo> _installedApps = const <InstalledAppInfo>[];
  SyncQueueStatus? _queueStatus;
  String? _transientBannerMessage;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _usageService = UsageStatsService();
    _syncQueue = OfflineSyncQueue(usageStatsService: _usageService);
    _refreshAllState();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _backendUrlController.dispose();
    _customPackageController.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _refreshAllState();
    }
  }

  Future<void> _refreshAllState() async {
    setState(() {
      _isLoading = true;
    });

    final consented = await _usageService.hasAcceptedPrivacyConsent();
    final hasPerm = consented ? await _usageService.hasUsagePermission() : false;
    final pausedUntil = await _usageService.getPausedUntil();
    final sensitiveGuard = await _usageService.isSensitiveBlacklistEnabled();
    final userExcluded = await _usageService.getUserExcludedPackages();

    List<AppUsageSummary> summaries = const <AppUsageSummary>[];
    int totalSec = 0;
    int sessionCount = 0;
    List<InstalledAppInfo> installed = _installedApps;

    if (consented && hasPerm) {
      await _syncQueue.collectIncrementalToLocalQueue();

      final now = DateTime.now();
      final startOfDayLocal = DateTime(now.year, now.month, now.day);

      // Combine persisted local SQLite events with live UsageStats query
      final stored = await _syncQueue.queryLocalStoredIntervals(
        startUtc: startOfDayLocal.toUtc(),
        endUtc: now.toUtc(),
      );
      final live = await _usageService.queryUsageIntervals(
        startTime: startOfDayLocal,
        endTime: now,
        includeOngoing: true,
      );

      final mergedByKey = <String, MobileUsageInterval>{};
      for (final item in stored) {
        if (!UsageStatsService.shouldExcludePackage(
          packageName: item.packageName,
          userExcludedPackages: userExcluded,
          enforceSensitiveBlacklist: sensitiveGuard,
        )) {
          mergedByKey[item.idempotencyKey] = item;
        }
      }
      for (final item in live) {
        mergedByKey[item.idempotencyKey] = item;
      }

      final allTodayIntervals = mergedByKey.values.toList();
      summaries = UsageStatsService.summarizeByApp(allTodayIntervals);
      for (final s in summaries) {
        totalSec += s.totalDurationSec;
        sessionCount += s.sessionCount;
      }

      if (installed.isEmpty) {
        installed = await _usageService.getInstalledLaunchableApps();
      }
    }

    final queueStatus = await _syncQueue.getQueueStatus();
    if (_backendUrlController.text.isEmpty) {
      _backendUrlController.text = queueStatus.backendBaseUrl;
    }

    if (!mounted) return;
    setState(() {
      _consentAccepted = consented;
      _hasUsagePermission = hasPerm;
      _pausedUntil = pausedUntil;
      _sensitiveBlacklistEnabled = sensitiveGuard;
      _userExcludedPackages = userExcluded;
      _installedApps = installed;
      _todaySummaries = summaries;
      _todayTotalSec = totalSec;
      _todaySessionCount = sessionCount;
      _queueStatus = queueStatus;
      _isLoading = false;
    });
  }

  Future<void> _acceptPrivacyDisclosure() async {
    await _usageService.setPrivacyConsentAccepted(true);
    await _refreshAllState();
  }

  Future<void> _triggerManualCollectAndSync() async {
    setState(() {
      _isSyncing = true;
      _transientBannerMessage = null;
    });

    final collected = await _syncQueue.collectIncrementalToLocalQueue();
    final syncResult = await _syncQueue.flushPendingBatches();
    await _refreshAllState();

    if (!mounted) return;
    String message;
    if (syncResult.skippedBecauseOptOut) {
      message =
          'Collected $collected finalized interval(s) locally. Cloud Sync is OFF (Local-Only Mode).';
    } else if (syncResult.errorMessage != null) {
      message = syncResult.errorMessage!;
    } else {
      message =
          'Synced ${syncResult.uploadedCount} event(s) (${syncResult.duplicateCount} deduplicated).';
    }

    setState(() {
      _isSyncing = false;
      _transientBannerMessage = message;
    });
  }

  Future<void> _confirmAndEraseLocalData() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Erase All Local Usage Data?'),
        content: const Text(
          'This immediately removes all buffered mobile usage intervals stored '
          'in the on-device SQLite queue. This action cannot be undone.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(ctx).colorScheme.error,
            ),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Erase Local Data'),
          ),
        ],
      ),
    );

    if (confirmed == true) {
      final deletedRows = await _syncQueue.eraseAllLocalData();
      await _refreshAllState();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Erased $deletedRows local SQLite usage record(s).'),
        ),
      );
    }
  }

  static String _formatDuration(int totalSeconds) {
    if (totalSeconds <= 0) return '0m';
    final hours = totalSeconds ~/ 3600;
    final minutes = (totalSeconds % 3600) ~/ 60;
    final seconds = totalSeconds % 60;
    if (hours > 0) {
      return '${hours}h ${minutes.toString().padLeft(2, '0')}m';
    }
    if (minutes > 0) {
      return '${minutes}m ${seconds.toString().padLeft(2, '0')}s';
    }
    return '${seconds}s';
  }

  @override
  Widget build(BuildContext context) {
    if (!_consentAccepted && !_isLoading) {
      return _buildPrivacyConsentOnboarding(context);
    }

    return Scaffold(
      appBar: AppBar(
        title: const Text('LifeAnalytics Collector'),
        actions: <Widget>[
          IconButton(
            tooltip: 'Refresh real usage stats',
            onPressed: _isLoading ? null : _refreshAllState,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: _isLoading
          ? const Center(child: CircularProgressIndicator())
          : IndexedStack(
              index: _selectedTabIndex,
              children: <Widget>[
                _buildTodayUsageTab(context),
                _buildPrivacyExclusionsTab(context),
                _buildSyncQueueTab(context),
              ],
            ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _selectedTabIndex,
        onDestinationSelected: (idx) => setState(() => _selectedTabIndex = idx),
        destinations: const <NavigationDestination>[
          NavigationDestination(
            icon: Icon(Icons.insights_outlined),
            selectedIcon: Icon(Icons.insights),
            label: 'Today Usage',
          ),
          NavigationDestination(
            icon: Icon(Icons.shield_outlined),
            selectedIcon: Icon(Icons.shield),
            label: 'Privacy Filter',
          ),
          NavigationDestination(
            icon: Icon(Icons.sync_outlined),
            selectedIcon: Icon(Icons.sync),
            label: 'Offline Sync',
          ),
        ],
      ),
    );
  }

  /// Prominent In-App Disclosure compliant with Google Play `PACKAGE_USAGE_STATS` policy.
  Widget _buildPrivacyConsentOnboarding(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Icon(
                Icons.verified_user_outlined,
                size: 48,
                color: theme.colorScheme.primary,
              ),
              const SizedBox(height: 16),
              Text(
                'Privacy-First Usage Disclosure',
                style: theme.textTheme.headlineSmall?.copyWith(
                  fontWeight: FontWeight.bold,
                ),
              ),
              const SizedBox(height: 12),
              Text(
                'LifeAnalytics helps you understand your real study, focus, and '
                'multitasking habits through personal telemetry under your control.',
                style: theme.textTheme.bodyMedium,
              ),
              const SizedBox(height: 20),
              Expanded(
                child: ListView(
                  children: const <Widget>[
                    _DisclosureTile(
                      icon: Icons.check_circle_outline,
                      title: 'What Android Usage Access Reads',
                      subtitle:
                          'Foreground app package name, app display label, and '
                          'exact session start/end timestamps via UsageStatsManager.',
                    ),
                    _DisclosureTile(
                      icon: Icons.block_outlined,
                      title: 'What LifeAnalytics NEVER Collects',
                      subtitle:
                          'Zero keystrokes, zero screenshots, zero notification/chat '
                          'messages, and zero in-app text or browser URLs.',
                    ),
                    _DisclosureTile(
                      icon: Icons.account_balance_outlined,
                      title: 'On-Device Banking & Password Shield',
                      subtitle:
                          'Banking apps, digital wallets, password managers, and '
                          '2FA authenticators are automatically dropped in RAM '
                          'before touching local SQLite.',
                    ),
                    _DisclosureTile(
                      icon: Icons.storage_outlined,
                      title: 'Local-First Storage by Default',
                      subtitle:
                          'All usage intervals stay locally on your phone unless '
                          'you explicitly opt in to sync with your LifeAnalytics server.',
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                width: double.infinity,
                child: FilledButton.icon(
                  onPressed: _acceptPrivacyDisclosure,
                  icon: const Icon(Icons.arrow_forward),
                  label: const Text('I Understand & Enable Local Collector'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildTodayUsageTab(BuildContext context) {
    final theme = Theme.of(context);
    final dateHeader = DateFormat('EEEE, dd/MM/yyyy').format(DateTime.now());
    final isAndroidHost =
        !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Text(
          dateHeader,
          style: theme.textTheme.labelLarge?.copyWith(
            color: theme.colorScheme.primary,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          "Today's Real App Usage",
          style: theme.textTheme.headlineSmall?.copyWith(
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 12),
        if (_pausedUntil != null)
          Card(
            color: theme.colorScheme.tertiaryContainer,
            child: ListTile(
              leading: const Icon(Icons.pause_circle_filled),
              title: const Text('Tracking is Paused'),
              subtitle: Text(
                'Paused until ${DateFormat('HH:mm').format(_pausedUntil!)}',
              ),
              trailing: TextButton(
                onPressed: () async {
                  await _usageService.resumeTracking();
                  await _refreshAllState();
                },
                child: const Text('Resume'),
              ),
            ),
          ),
        if (!_hasUsagePermission)
          Card(
            color: theme.colorScheme.errorContainer,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Icon(
                        Icons.lock_person_outlined,
                        color: theme.colorScheme.onErrorContainer,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          isAndroidHost
                              ? 'Android Usage Access Required'
                              : 'Android Device Required for UsageStatsManager',
                          style: theme.textTheme.titleMedium?.copyWith(
                            color: theme.colorScheme.onErrorContainer,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    isAndroidHost
                        ? 'Grant PACKAGE_USAGE_STATS in Android Settings -> Usage data access '
                            'so LifeAnalytics can reconstruct real foreground intervals. '
                            'No synthetic or mock data is ever displayed.'
                        : 'You are viewing the Flutter shell outside an Android runtime. '
                            'Run on a real Android device or emulator to query UsageStatsManager.',
                    style: TextStyle(color: theme.colorScheme.onErrorContainer),
                  ),
                  if (isAndroidHost) ...<Widget>[
                    const SizedBox(height: 12),
                    FilledButton.icon(
                      onPressed: () => _usageService.openUsageAccessSettings(),
                      icon: const Icon(Icons.settings_outlined),
                      label: const Text('Open Android Usage Access Settings'),
                    ),
                  ],
                ],
              ),
            ),
          ),
        if (_hasUsagePermission) ...<Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: _MetricCard(
                  label: 'Active Screen Time',
                  value: _formatDuration(_todayTotalSec),
                  icon: Icons.schedule,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _MetricCard(
                  label: 'Foreground Sessions',
                  value: '$_todaySessionCount',
                  icon: Icons.touch_app_outlined,
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          if (_todaySummaries.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(24),
                child: Column(
                  children: <Widget>[
                    Icon(Icons.hourglass_empty, size: 40),
                    SizedBox(height: 12),
                    Text(
                      'No foreground app intervals recorded yet today.',
                      textAlign: TextAlign.center,
                      style: TextStyle(fontWeight: FontWeight.w600),
                    ),
                    SizedBox(height: 6),
                    Text(
                      'Use your phone normally and pull to refresh. Excluded '
                      'banking/password apps are automatically omitted.',
                      textAlign: TextAlign.center,
                    ),
                  ],
                ),
              ),
            )
          else
            ..._todaySummaries.map((app) {
              final share = _todayTotalSec > 0
                  ? (app.totalDurationSec / _todayTotalSec).clamp(0.0, 1.0)
                  : 0.0;
              return Card(
                margin: const EdgeInsets.only(bottom: 10),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Text(
                              app.appLabel,
                              style: theme.textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                          Text(
                            _formatDuration(app.totalDurationSec),
                            style: theme.textTheme.titleSmall?.copyWith(
                              fontWeight: FontWeight.bold,
                              color: theme.colorScheme.primary,
                            ),
                          ),
                          IconButton(
                            tooltip: 'Exclude this app from tracking',
                            icon: const Icon(Icons.visibility_off_outlined),
                            onPressed: () async {
                              await _usageService.toggleUserExcludedPackage(
                                app.packageName,
                                true,
                              );
                              await _refreshAllState();
                            },
                          ),
                        ],
                      ),
                      Text(
                        '${app.packageName} • ${app.osCategory} • ${app.sessionCount} session(s)'
                        '${app.hasOngoingSession ? " • ACTIVE" : ""}',
                        style: theme.textTheme.bodySmall,
                      ),
                      const SizedBox(height: 8),
                      LinearProgressIndicator(value: share),
                    ],
                  ),
                ),
              );
            }),
        ],
      ],
    );
  }

  Widget _buildPrivacyExclusionsTab(BuildContext context) {
    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Text(
          'On-Device Privacy Shield',
          style: theme.textTheme.headlineSmall?.copyWith(
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: <Widget>[
            OutlinedButton.icon(
              onPressed: () async {
                await _usageService.pauseTrackingFor(const Duration(hours: 1));
                await _refreshAllState();
              },
              icon: const Icon(Icons.snooze),
              label: const Text('Pause 1 Hour'),
            ),
            OutlinedButton.icon(
              onPressed: () async {
                final now = DateTime.now();
                final tomorrow = DateTime(now.year, now.month, now.day + 1);
                await _usageService.pauseTrackingFor(tomorrow.difference(now));
                await _refreshAllState();
              },
              icon: const Icon(Icons.nightlight_outlined),
              label: const Text('Pause Rest of Today'),
            ),
            if (_pausedUntil != null)
              FilledButton.tonalIcon(
                onPressed: () async {
                  await _usageService.resumeTracking();
                  await _refreshAllState();
                },
                icon: const Icon(Icons.play_arrow),
                label: const Text('Resume Now'),
              ),
          ],
        ),
        const SizedBox(height: 12),
        Card(
          child: SwitchListTile(
            value: _sensitiveBlacklistEnabled,
            onChanged: (enabled) async {
              await _usageService.setSensitiveBlacklistEnabled(enabled);
              await _refreshAllState();
            },
            title: const Text('Auto-Exclude Banking, Wallets & Password Vaults'),
            subtitle: Text(
              'Drops ${UsageStatsService.defaultSensitivePackages.length}+ banking, '
              'e-wallet (MoMo/ZaloPay/VNPay), Bitwarden, 1Password, and 2FA apps '
              'in RAM before local SQLite storage.',
            ),
          ),
        ),
        const SizedBox(height: 16),
        Text(
          'Custom Excluded Android Packages',
          style: theme.textTheme.titleMedium?.copyWith(
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: <Widget>[
            Expanded(
              child: TextField(
                controller: _customPackageController,
                decoration: const InputDecoration(
                  border: OutlineInputBorder(),
                  labelText: 'Package name (e.g. org.telegram.messenger)',
                  isDense: true,
                ),
              ),
            ),
            const SizedBox(width: 8),
            FilledButton(
              onPressed: () async {
                final pkg = _customPackageController.text.trim();
                if (pkg.isEmpty) return;
                _customPackageController.clear();
                await _usageService.toggleUserExcludedPackage(pkg, true);
                await _refreshAllState();
              },
              child: const Text('Exclude'),
            ),
          ],
        ),
        const SizedBox(height: 12),
        if (_userExcludedPackages.isNotEmpty)
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: _userExcludedPackages
                .map(
                  (pkg) => InputChip(
                    label: Text(pkg),
                    onDeleted: () async {
                      await _usageService.toggleUserExcludedPackage(pkg, false);
                      await _refreshAllState();
                    },
                  ),
                )
                .toList(),
          ),
        if (_installedApps.isNotEmpty) ...<Widget>[
          const SizedBox(height: 16),
          Text(
            'Installed Apps (${_installedApps.length})',
            style: theme.textTheme.titleSmall,
          ),
          const SizedBox(height: 6),
          ..._installedApps.take(40).map((app) {
            final excluded = _userExcludedPackages.contains(app.packageName);
            return SwitchListTile(
              dense: true,
              title: Text(app.appLabel),
              subtitle: Text(app.packageName),
              value: excluded,
              onChanged: (val) async {
                await _usageService.toggleUserExcludedPackage(
                  app.packageName,
                  val,
                );
                await _refreshAllState();
              },
            );
          }),
        ],
        const Divider(height: 32),
        OutlinedButton.icon(
          style: OutlinedButton.styleFrom(
            foregroundColor: theme.colorScheme.error,
          ),
          onPressed: _confirmAndEraseLocalData,
          icon: const Icon(Icons.delete_forever_outlined),
          label: const Text('Erase All Local SQLite Usage Data'),
        ),
      ],
    );
  }

  Widget _buildSyncQueueTab(BuildContext context) {
    final theme = Theme.of(context);
    final status = _queueStatus;
    final fmt = DateFormat('HH:mm:ss dd/MM/yyyy');

    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Text(
          'Offline-First Queue & Sync',
          style: theme.textTheme.headlineSmall?.copyWith(
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 8),
        Card(
          child: SwitchListTile(
            value: status?.cloudSyncEnabled ?? false,
            onChanged: (enabled) async {
              await _syncQueue.setCloudSyncEnabled(enabled);
              await _refreshAllState();
            },
            title: const Text('Opt-In Sync to LifeAnalytics Server'),
            subtitle: const Text(
              'When OFF, data never leaves this device. When ON, batches sync '
              'with exponential backoff to POST /api/v1/events/ingest.',
            ),
          ),
        ),
        const SizedBox(height: 12),
        Row(
          children: <Widget>[
            Expanded(
              child: _MetricCard(
                label: 'Pending Queue',
                value: '${status?.pendingCount ?? 0}',
                icon: Icons.outbox_outlined,
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: _MetricCard(
                label: 'Synced',
                value: '${status?.syncedCount ?? 0}',
                icon: Icons.cloud_done_outlined,
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: _MetricCard(
                label: 'Rejected',
                value: '${status?.failedCount ?? 0}',
                icon: Icons.error_outline,
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'Last Local Collection: ${status?.lastCollectedAt != null ? fmt.format(status!.lastCollectedAt!) : "Not yet run"}',
                ),
                const SizedBox(height: 4),
                Text(
                  'Last Server Sync: ${status?.lastSyncedAt != null ? fmt.format(status!.lastSyncedAt!) : "Never synced"}',
                ),
                const SizedBox(height: 4),
                const Text(
                  'Background Schedule: Android WorkManager periodic (30 min, battery-not-low)',
                ),
                if (status?.lastSyncError != null) ...<Widget>[
                  const SizedBox(height: 8),
                  Text(
                    status!.lastSyncError!,
                    style: TextStyle(color: theme.colorScheme.error),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _backendUrlController,
          decoration: InputDecoration(
            border: const OutlineInputBorder(),
            labelText: 'FastAPI Backend Base URL',
            helperText: 'Android Emulator localhost bridge: http://10.0.2.2:8000',
            suffixIcon: IconButton(
              tooltip: 'Save Backend URL',
              icon: const Icon(Icons.save_outlined),
              onPressed: () async {
                await _syncQueue.setBackendBaseUrl(_backendUrlController.text);
                await _refreshAllState();
                if (!context.mounted) return;
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Saved Backend Base URL.')),
                );
              },
            ),
          ),
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: _isSyncing ? null : _triggerManualCollectAndSync,
          icon: _isSyncing
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Icon(Icons.sync),
          label: Text(
            _isSyncing ? 'Collecting & Syncing...' : 'Collect & Sync Now',
          ),
        ),
        if (_transientBannerMessage != null) ...<Widget>[
          const SizedBox(height: 12),
          Card(
            color: theme.colorScheme.secondaryContainer,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(_transientBannerMessage!),
            ),
          ),
        ],
      ],
    );
  }
}

class _DisclosureTile extends StatelessWidget {
  final IconData icon;
  final String title;
  final String subtitle;

  const _DisclosureTile({
    required this.icon,
    required this.title,
    required this.subtitle,
  });

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(icon, color: Theme.of(context).colorScheme.primary),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  title,
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 2),
                Text(subtitle),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _MetricCard extends StatelessWidget {
  final String label;
  final String value;
  final IconData icon;

  const _MetricCard({
    required this.label,
    required this.value,
    required this.icon,
  });

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Icon(icon, size: 20, color: theme.colorScheme.primary),
            const SizedBox(height: 8),
            Text(
              value,
              style: theme.textTheme.titleLarge?.copyWith(
                fontWeight: FontWeight.bold,
              ),
            ),
            const SizedBox(height: 2),
            Text(label, style: theme.textTheme.bodySmall),
          ],
        ),
      ),
    );
  }
}
