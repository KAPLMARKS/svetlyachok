library;

import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../domain/models/zone.dart';
import '../view_models/walk_view_model.dart';

class WalkPerimeterScreen extends ConsumerStatefulWidget {
  const WalkPerimeterScreen({required this.zone, super.key});

  final Zone zone;

  @override
  ConsumerState<WalkPerimeterScreen> createState() =>
      _WalkPerimeterScreenState();
}

class _WalkPerimeterScreenState extends ConsumerState<WalkPerimeterScreen> {
  double _stepLengthM = 0.7;

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(walkProvider(widget.zone.id));
    final vm = ref.read(walkProvider(widget.zone.id).notifier);

    ref.listen<WalkScreenState>(walkProvider(widget.zone.id), (prev, next) {
      if (next.lastErrorMessage != null &&
          next.lastErrorMessage != prev?.lastErrorMessage) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(next.lastErrorMessage!)),
        );
      } else if (next.successCount > (prev?.successCount ?? 0)) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            duration: const Duration(milliseconds: 1500),
            content: Text(
              'Точка #${next.successCount} сохранена '
              '(${next.position.xMeters.toStringAsFixed(1)}, '
              '${next.position.yMeters.toStringAsFixed(1)}) м',
            ),
          ),
        );
      } else if (next.phase == WalkPhase.finished &&
          prev?.phase != WalkPhase.finished) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Проход завершён')),
        );
      }
    });

    return Scaffold(
      appBar: AppBar(title: Text('Периметр: ${widget.zone.name}')),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: state.phase == WalkPhase.idle
              ? _IdleView(
                  zone: widget.zone,
                  stepLengthM: _stepLengthM,
                  onStepLengthChanged: (v) => setState(() => _stepLengthM = v),
                  isBusy: state.isBusy,
                  onStart: () => vm.start(stepLengthM: _stepLengthM),
                )
              : state.phase == WalkPhase.finished
                  ? _FinishedView(
                      successCount: state.successCount,
                      onClose: () => Navigator.of(context).pop(),
                    )
                  : _ActiveView(
                      state: state,
                      onCapture: vm.capturePoint,
                      onFinish: vm.finish,
                    ),
        ),
      ),
    );
  }
}

class _IdleView extends StatelessWidget {
  const _IdleView({
    required this.zone,
    required this.stepLengthM,
    required this.onStepLengthChanged,
    required this.isBusy,
    required this.onStart,
  });
  final Zone zone;
  final double stepLengthM;
  final ValueChanged<double> onStepLengthChanged;
  final bool isBusy;
  final VoidCallback onStart;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      children: <Widget>[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text('Зона: ${zone.name}', style: theme.textTheme.titleLarge),
                const SizedBox(height: 8),
                Text(
                  'PDR-калибровка — ходишь по периметру, телефон считает шаги '
                  'и направление от компаса. На каждом углу нажимаешь '
                  '«Снять точку».',
                  style: theme.textTheme.bodyMedium,
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  'Длина шага: ${stepLengthM.toStringAsFixed(2)} м',
                  style: theme.textTheme.titleMedium,
                ),
                Slider(
                  min: 0.4,
                  max: 1.0,
                  divisions: 12,
                  value: stepLengthM,
                  label: '${stepLengthM.toStringAsFixed(2)} м',
                  onChanged: onStepLengthChanged,
                ),
                Text(
                  'Реалистично 0.5-0.8 м. Можно скорректировать после '
                  'первого замера.',
                  style: theme.textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ),
        const Spacer(),
        FilledButton.icon(
          onPressed: isBusy ? null : onStart,
          icon: isBusy
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2.5),
                )
              : const Icon(Icons.directions_walk),
          label: Text(isBusy ? 'Запускаю…' : 'Старт прохода'),
          style: FilledButton.styleFrom(
            minimumSize: const Size.fromHeight(56),
          ),
        ),
      ],
    );
  }
}

class _ActiveView extends StatelessWidget {
  const _ActiveView({
    required this.state,
    required this.onCapture,
    required this.onFinish,
  });
  final WalkScreenState state;
  final Future<void> Function() onCapture;
  final Future<void> Function() onFinish;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final pos = state.position;
    return Column(
      children: <Widget>[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: <Widget>[
                _CompassRose(headingDegrees: pos.headingDegrees),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        'Heading: ${pos.headingDegrees.toStringAsFixed(0)}°',
                        style: theme.textTheme.titleMedium,
                      ),
                      Text(
                        'Шагов: ${pos.stepsTaken}',
                        style: theme.textTheme.bodyMedium,
                      ),
                      Text(
                        'x = ${pos.xMeters.toStringAsFixed(2)} м · '
                        'y = ${pos.yMeters.toStringAsFixed(2)} м',
                        style: theme.textTheme.bodyMedium,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    'Снято точек: ${state.successCount}',
                    style: theme.textTheme.titleMedium,
                  ),
                ),
                Text(
                  '${state.successCount}',
                  style: theme.textTheme.headlineMedium,
                ),
              ],
            ),
          ),
        ),
        const Spacer(),
        FilledButton.icon(
          onPressed: state.isBusy ? null : onCapture,
          icon: state.isBusy
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2.5),
                )
              : const Icon(Icons.add_location_alt),
          label: Text(state.isBusy ? 'Сканирую…' : 'Снять точку периметра'),
          style: FilledButton.styleFrom(
            minimumSize: const Size.fromHeight(56),
          ),
        ),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          onPressed: state.isBusy ? null : onFinish,
          icon: const Icon(Icons.check_circle_outline),
          label: const Text('Завершить проход'),
          style: OutlinedButton.styleFrom(
            minimumSize: const Size.fromHeight(48),
          ),
        ),
      ],
    );
  }
}

class _FinishedView extends StatelessWidget {
  const _FinishedView({required this.successCount, required this.onClose});
  final int successCount;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: <Widget>[
          Icon(
            Icons.check_circle,
            size: 64,
            color: theme.colorScheme.primary,
          ),
          const SizedBox(height: 16),
          Text(
            'Проход завершён',
            style: theme.textTheme.titleLarge,
          ),
          const SizedBox(height: 8),
          Text('Снято точек: $successCount'),
          const SizedBox(height: 32),
          FilledButton(
            onPressed: onClose,
            child: const Text('К списку зон'),
          ),
        ],
      ),
    );
  }
}

/// Простая стрелка-компас, повёрнутая в направлении heading.
class _CompassRose extends StatelessWidget {
  const _CompassRose({required this.headingDegrees});
  final double headingDegrees;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return SizedBox(
      width: 64,
      height: 64,
      child: Stack(
        alignment: Alignment.center,
        children: <Widget>[
          Container(
            width: 64,
            height: 64,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              border: Border.all(color: theme.dividerColor),
            ),
          ),
          Transform.rotate(
            angle: headingDegrees * math.pi / 180.0,
            child: Icon(
              Icons.navigation,
              color: theme.colorScheme.primary,
              size: 36,
            ),
          ),
          Positioned(
            top: 2,
            child: Text(
              'N',
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.bold,
                color: theme.colorScheme.outline,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
