library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:package_info_plus/package_info_plus.dart';

import '../../../core/env.dart';
import '../../../core/logging.dart';
import '../../auth/providers.dart';
import '../../scanning/view_models/sync_status_view_model.dart';

class SettingsScreen extends ConsumerStatefulWidget {
  const SettingsScreen({super.key});

  @override
  ConsumerState<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends ConsumerState<SettingsScreen> {
  PackageInfo? _info;

  @override
  void initState() {
    super.initState();
    PackageInfo.fromPlatform().then((info) {
      if (mounted) setState(() => _info = info);
    });
  }

  @override
  Widget build(BuildContext context) {
    final user = ref.watch(currentUserProvider).value;
    final sync = ref.watch(syncStatusViewModelProvider);
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Настройки')),
      body: SafeArea(
        child: ListView(
          children: <Widget>[
            if (user != null)
              ListTile(
                leading: const Icon(Icons.person_outline),
                title: Text(user.fullName),
                subtitle: Text(user.email),
                trailing: Text(
                  user.isAdmin ? 'admin' : 'employee',
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: theme.colorScheme.primary,
                  ),
                ),
              ),
            const Divider(),
            ListTile(
              leading: const Icon(Icons.cloud_sync_outlined),
              title: const Text('Синхронизация'),
              subtitle: Text(
                'В очереди: ${sync.pendingCount}\n'
                'Статус: ${sync.isOnline ? "онлайн" : "офлайн"}'
                '${sync.lastSyncAt != null ? "\nПоследняя: ${sync.lastSyncAt}" : ""}',
              ),
              isThreeLine: true,
              // ВАЖНО: trailing у ListTile должен иметь фиксированный размер.
              // FilledButton (intrinsic-width Material-кнопка) внутри trailing
              // ломал лэйаут и приводил к пустому экрану настроек, поэтому
              // используем IconButton фиксированного размера.
              trailing: sync.isSyncing
                  ? const SizedBox(
                      width: 24,
                      height: 24,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : IconButton(
                      icon: const Icon(Icons.sync),
                      tooltip: 'Синхронизировать сейчас',
                      onPressed: () {
                        AppLogger.instance.i(
                          '[settings.syncNow] manual triggered',
                        );
                        ref
                            .read(syncStatusViewModelProvider.notifier)
                            .syncNow();
                      },
                    ),
            ),
            const Divider(),
            const ListTile(
              leading: Icon(Icons.dns_outlined),
              title: Text('Backend URL'),
              subtitle: Text(Env.backendUrl),
            ),
            ListTile(
              leading: const Icon(Icons.info_outline),
              title: const Text('Версия'),
              subtitle: Text(
                _info == null
                    ? '...'
                    : '${_info!.version}+${_info!.buildNumber}',
              ),
            ),
            const Divider(),
            ListTile(
              leading: Icon(
                Icons.logout,
                color: theme.colorScheme.error,
              ),
              title: Text(
                'Выйти',
                style: TextStyle(color: theme.colorScheme.error),
              ),
              onTap: () async {
                AppLogger.instance.i('[settings.logout] confirmed');
                await ref.read(currentUserProvider.notifier).logout();
              },
            ),
          ],
        ),
      ),
    );
  }
}
