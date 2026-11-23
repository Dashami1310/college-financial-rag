import 'package:flutter/material.dart';

import 'api_client.dart';

const _budgetGreen = Color(0xFF0F766E);
const _budgetMuted = Color(0xFF71817F);

String _budgetMoney(dynamic value) {
  final number = value is num ? value : num.tryParse('$value') ?? 0;
  return '₹${number.toStringAsFixed(0).replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+(?!\d))'), (m) => '${m[1]},')}';
}

double _budgetNumber(dynamic value) =>
    value is num ? value.toDouble() : double.tryParse('$value') ?? 0;

List<Map<String, dynamic>> _budgetMaps(dynamic value) {
  if (value is! List) return [];
  return value
      .whereType<Map>()
      .map((item) => Map<String, dynamic>.from(item))
      .toList();
}

class SectionCard extends StatelessWidget {
  const SectionCard({
    required this.title,
    required this.child,
    this.trailing,
    super.key,
  });

  final String title;
  final Widget child;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      title,
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w800,
                        color: Color(0xFF182A29),
                      ),
                    ),
                  ),
                  if (trailing != null) trailing!,
                ],
              ),
              const SizedBox(height: 10),
              child,
            ],
          ),
        ),
      );
}

class AnnualBudgetScreen extends StatefulWidget {
  const AnnualBudgetScreen({required this.user, super.key});

  final Map<String, dynamic> user;

  @override
  State<AnnualBudgetScreen> createState() => _AnnualBudgetScreenState();
}

class _AnnualBudgetScreenState extends State<AnnualBudgetScreen> {
  final _createTotal = TextEditingController();
  final _revisedTotal = TextEditingController();
  final _totalReason = TextEditingController();
  final _department = TextEditingController();
  final _departmentAmount = TextEditingController();
  final _departmentReason = TextEditingController();
  final _priorityDepartment = TextEditingController();
  final _priority = TextEditingController(text: '1');
  final _requestAmount = TextEditingController();
  final _requestReason = TextEditingController();

  List<Map<String, dynamic>> _budgets = [];
  List<Map<String, dynamic>> _history = [];
  Map<String, dynamic>? _budget;
  int? _budgetId;
  String? _financialYear;
  bool _loading = true;
  bool _busy = false;
  String? _error;
  String? _notice;

  bool get _isAdmin => widget.user['role'] == 'admin';
  bool get _isHod => widget.user['role'] == 'hod';

  @override
  void initState() {
    super.initState();
    final now = DateTime.now();
    final currentStart = now.month < 4 ? now.year - 1 : now.year;
    final nextStart = currentStart + 1;
    _financialYear = '$nextStart-${nextStart + 1}';
    _loadBudgets();
  }

  @override
  void dispose() {
    _createTotal.dispose();
    _revisedTotal.dispose();
    _totalReason.dispose();
    _department.dispose();
    _departmentAmount.dispose();
    _departmentReason.dispose();
    _priorityDepartment.dispose();
    _priority.dispose();
    _requestAmount.dispose();
    _requestReason.dispose();
    super.dispose();
  }

  Future<void> _loadBudgets() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      _budgets = _budgetMaps(await ApiClient.instance.getList('/budget'));
      if (_budgetId == null ||
          !_budgets.any((item) => item['id'] == _budgetId)) {
        _budgetId = _budgets.isEmpty ? null : _budgets.first['id'] as int;
      }
      await _loadSelectedBudget();
    } catch (error) {
      _error = ApiClient.errorMessage(error);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _loadSelectedBudget() async {
    final id = _budgetId;
    if (id == null) {
      _budget = null;
      _history = [];
      return;
    }
    _budget = await ApiClient.instance.getMap('/budget/$id');
    _history =
        _budgetMaps(await ApiClient.instance.getList('/budget/$id/history'));
    _revisedTotal.text = '${_budget?['total_budget'] ?? ''}';
  }

  Future<void> _refreshSelected() async {
    final id = _budgetId;
    if (id == null) return;
    await _loadSelectedBudget();
    _budgets = _budgetMaps(await ApiClient.instance.getList('/budget'));
  }

  Future<void> _perform(
    Future<Object?> Function() action,
    String successMessage,
  ) async {
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      await action();
      await _refreshSelected();
      _notice = successMessage;
    } catch (error) {
      _error = ApiClient.errorMessage(error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _createBudget() async {
    final total = double.tryParse(_createTotal.text);
    if (total == null || !total.isFinite || total <= 0) {
      setState(() => _error = 'Enter a total budget greater than zero.');
      return;
    }
    final year = _financialYear!;
    if (_budgets.any((item) => item['financial_year'] == year)) {
      setState(() => _error = 'A budget for FY $year already exists.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final created = await ApiClient.instance.postMap(
        '/budget',
        data: {'financial_year': year, 'total_budget': total},
      );
      _budgetId = created['id'] as int?;
      _createTotal.clear();
      await _refreshSelected();
      _notice = 'Draft budget for FY $year created.';
    } catch (error) {
      _error = ApiClient.errorMessage(error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _saveTotal() async {
    final budget = _budget;
    if (budget == null) return;
    final total = double.tryParse(_revisedTotal.text);
    if (total == null || !total.isFinite || total <= 0) {
      setState(() => _error = 'Enter a total budget greater than zero.');
      return;
    }
    final reason = _totalReason.text.trim();
    if (budget['status'] == 'Approved' && reason.length < 3) {
      setState(
          () => _error = 'A reason is required to revise an approved budget.');
      return;
    }
    await _perform(
      () => ApiClient.instance.putMap(
        '/budget/${budget['id']}',
        data: {
          'total_budget': total,
          if (reason.isNotEmpty) 'reason': reason,
        },
      ),
      'Institutional budget total updated.',
    );
    _totalReason.clear();
  }

  Future<void> _editAllocation(Map<String, dynamic> row) async {
    final budget = _budget;
    if (budget == null) return;
    final amount = TextEditingController(
      text: '${row['approved_budget'] ?? row['ai_recommended_budget'] ?? 0}',
    );
    final priority = TextEditingController(text: '${row['priority'] ?? 1}');
    final reason = TextEditingController();
    final values = await showDialog<List<String>>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Edit ${row['department']} allocation'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: amount,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'Allocation (₹)'),
              ),
              TextField(
                controller: priority,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'Priority weight'),
              ),
              TextField(
                controller: reason,
                decoration: const InputDecoration(labelText: 'Reason'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(
              context,
              [amount.text, priority.text, reason.text],
            ),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    amount.dispose();
    priority.dispose();
    reason.dispose();
    if (values == null) return;
    final revised = double.tryParse(values[0]);
    final weight = double.tryParse(values[1]);
    if (revised == null ||
        !revised.isFinite ||
        revised < 0 ||
        weight == null ||
        !weight.isFinite ||
        weight <= 0 ||
        values[2].trim().length < 3) {
      setState(() =>
          _error = 'Enter a valid amount, positive priority, and reason.');
      return;
    }
    await _perform(
      () => ApiClient.instance.putMap(
        '/budget/${budget['id']}/allocations/${row['id']}',
        data: {
          'approved_budget': revised,
          'priority': weight,
          'reason': values[2].trim(),
        },
      ),
      '${row['department']} allocation saved.',
    );
  }

  Future<void> _addDepartment() async {
    final budget = _budget;
    final department = _department.text.trim();
    final amount = double.tryParse(_departmentAmount.text);
    final reason = _departmentReason.text.trim();
    if (budget == null ||
        department.isEmpty ||
        amount == null ||
        !amount.isFinite ||
        amount < 0 ||
        reason.length < 3) {
      setState(() => _error = 'Enter a department, valid amount, and reason.');
      return;
    }
    await _perform(
      () => ApiClient.instance.postMap(
        '/budget/${budget['id']}/allocations',
        data: {
          'department': department,
          'approved_budget': amount,
          'reason': reason,
          'priority': 1,
        },
      ),
      '$department added to the budget.',
    );
    _department.clear();
    _departmentAmount.clear();
    _departmentReason.clear();
  }

  Future<void> _savePriority() async {
    final budget = _budget;
    final department = _priorityDepartment.text.trim();
    final priority = double.tryParse(_priority.text);
    if (budget == null ||
        department.isEmpty ||
        priority == null ||
        !priority.isFinite ||
        priority <= 0) {
      setState(
          () => _error = 'Enter a department and positive priority weight.');
      return;
    }
    await _perform(
      () => ApiClient.instance.postMap(
        '/budget/${budget['id']}/priorities',
        data: {'department': department, 'priority': priority},
      ),
      'Priority for $department saved.',
    );
    _priorityDepartment.clear();
    _priority.text = '1';
  }

  Future<void> _submitRequirement() async {
    final budget = _budget;
    final amount = double.tryParse(_requestAmount.text);
    final reason = _requestReason.text.trim();
    if (budget == null ||
        amount == null ||
        !amount.isFinite ||
        amount < 0 ||
        reason.length < 3) {
      setState(
          () => _error = 'Enter a valid requested amount and justification.');
      return;
    }
    await _perform(
      () => ApiClient.instance.postMap(
        '/budget/${budget['id']}/requirements',
        data: {
          if (_isAdmin)
            'department': _priorityDepartment.text.trim().isNotEmpty
                ? _priorityDepartment.text.trim()
                : widget.user['department'],
          'requested_budget': amount,
          'reason': reason,
        },
      ),
      'Department budget requirement submitted for review.',
    );
    _requestAmount.clear();
    _requestReason.clear();
  }

  Widget _field(
    TextEditingController controller,
    String label, {
    TextInputType? keyboardType,
  }) =>
      TextField(
        controller: controller,
        keyboardType: keyboardType,
        decoration: InputDecoration(labelText: label),
      );

  Widget _summary(String label, String value, {bool warning = false}) => Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label, style: const TextStyle(color: _budgetMuted)),
              const SizedBox(height: 8),
              Text(
                value,
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w700,
                  color: warning ? Colors.deepOrange : _budgetGreen,
                ),
              ),
            ],
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final budget = _budget;
    final allocations = _budgetMaps(budget?['allocations']);
    final total = budget == null ? 0.0 : _budgetNumber(budget['total_budget']);
    final allocated = allocations.fold<double>(
      0,
      (sum, row) => sum + _budgetNumber(row['approved_budget']),
    );
    final remaining = total - allocated;
    final hasManualEdits =
        _history.any((row) => row['revision_type'] == 'allocation');
    final existingYears =
        _budgets.map((item) => '${item['financial_year']}').toSet();
    final thisYear = DateTime.now().year;
    final yearOptions = List.generate(7, (index) {
      final start = thisYear - 1 + index;
      return '$start-${start + 1}';
    });

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 24),
        Text(
          'Annual budget allocation & management',
          style: Theme.of(context)
              .textTheme
              .titleLarge
              ?.copyWith(fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 6),
        const Text(
          'Review recommendations, allocations, requirements, and approval history.',
          style: TextStyle(color: _budgetMuted),
        ),
        if (_error != null) ...[
          const SizedBox(height: 10),
          Card(
            color: const Color(0xFFFFF3F0),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(_error!, style: const TextStyle(color: Colors.red)),
            ),
          ),
        ],
        if (_notice != null) ...[
          const SizedBox(height: 10),
          Card(
            color: const Color(0xFFE6F4F1),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child:
                  Text(_notice!, style: const TextStyle(color: _budgetGreen)),
            ),
          ),
        ],
        if (_isAdmin)
          SectionCard(
            title: 'Create annual budget',
            child: Column(
              children: [
                DropdownButtonFormField<String>(
                  initialValue: _financialYear,
                  decoration:
                      const InputDecoration(labelText: 'Financial year'),
                  items: yearOptions
                      .map(
                        (year) => DropdownMenuItem(
                          value: year,
                          child: Text(
                            '$year${existingYears.contains(year) ? ' · exists' : ''}',
                          ),
                        ),
                      )
                      .toList(),
                  onChanged: _busy
                      ? null
                      : (value) => setState(() => _financialYear = value),
                ),
                const SizedBox(height: 10),
                _field(
                  _createTotal,
                  'Total institutional budget (₹)',
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                ),
                const SizedBox(height: 10),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _busy || existingYears.contains(_financialYear)
                        ? null
                        : _createBudget,
                    child: const Text('Create budget'),
                  ),
                ),
              ],
            ),
          ),
        SectionCard(
          title: 'Saved annual budgets',
          trailing: IconButton(
            onPressed: _busy || _loading ? null : _loadBudgets,
            icon: const Icon(Icons.refresh),
          ),
          child: _loading
              ? const LinearProgressIndicator()
              : _budgets.isEmpty
                  ? const Text(
                      'No annual budgets are available yet.',
                      style: TextStyle(color: _budgetMuted),
                    )
                  : DropdownButtonFormField<int>(
                      initialValue: _budgetId,
                      decoration:
                          const InputDecoration(labelText: 'Financial year'),
                      items: _budgets
                          .map(
                            (item) => DropdownMenuItem<int>(
                              value: item['id'] as int,
                              child: Text(
                                'FY ${item['financial_year']} · ${item['status']}',
                              ),
                            ),
                          )
                          .toList(),
                      onChanged: _busy
                          ? null
                          : (value) async {
                              setState(() {
                                _budgetId = value;
                                _loading = true;
                              });
                              try {
                                await _loadSelectedBudget();
                                _error = null;
                              } catch (error) {
                                _error = ApiClient.errorMessage(error);
                              } finally {
                                if (mounted) {
                                  setState(() => _loading = false);
                                }
                              }
                            },
                    ),
        ),
        if (budget != null) ...[
          if (_isAdmin)
            SectionCard(
              title: 'Institutional total',
              child: Column(
                children: [
                  _field(
                    _revisedTotal,
                    'Total budget (₹)',
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                  ),
                  const SizedBox(height: 8),
                  _field(
                    _totalReason,
                    budget['status'] == 'Approved'
                        ? 'Reason (required for approved budgets)'
                        : 'Reason (optional)',
                  ),
                  const SizedBox(height: 8),
                  Align(
                    alignment: Alignment.centerRight,
                    child: OutlinedButton(
                      onPressed: _busy ? null : _saveTotal,
                      child: const Text('Save total'),
                    ),
                  ),
                ],
              ),
            ),
          SectionCard(
            title: 'FY ${budget['financial_year']} · ${budget['status']}',
            child: Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                if (!_isHod)
                  _summary('Total annual budget', _budgetMoney(total)),
                _summary(
                  _isHod ? 'Department allocation' : 'AI recommended',
                  _budgetMoney(
                    _isHod
                        ? budget['approved_total'] ??
                            budget['recommended_total']
                        : budget['recommended_total'],
                  ),
                ),
                if (!_isHod) ...[
                  _summary('Allocated', _budgetMoney(allocated)),
                  _summary(
                    'Remaining',
                    _budgetMoney(remaining),
                    warning: remaining < 0,
                  ),
                ],
              ],
            ),
          ),
          if (budget['warnings'] is List &&
              (budget['warnings'] as List).isNotEmpty)
            SectionCard(
              title: 'Data gaps to review',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: (budget['warnings'] as List)
                    .map((warning) => Padding(
                          padding: const EdgeInsets.only(bottom: 6),
                          child: Text('$warning'),
                        ))
                    .toList(),
              ),
            ),
          if (_isAdmin)
            SectionCard(
              title: 'Budget actions',
              child: Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  if (budget['status'] != 'Approved' && !hasManualEdits)
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => _perform(
                                () => ApiClient.instance.postMap(
                                  '/budget/${budget['id']}/generate-allocation',
                                ),
                                'Recommendations generated from historical spending and forecasts.',
                              ),
                      child: const Text('Generate recommendations'),
                    ),
                  if (budget['status'] != 'Approved')
                    FilledButton(
                      onPressed: _busy || allocations.isEmpty || allocated <= 0
                          ? null
                          : () => _perform(
                                () => ApiClient.instance.postMap(
                                  '/budget/${budget['id']}/approve',
                                ),
                                'FY ${budget['financial_year']} budget approved.',
                              ),
                      child: const Text('Approve budget'),
                    ),
                ],
              ),
            ),
          if (allocations.isNotEmpty)
            SectionCard(
              title: 'Department-wise allocations',
              child: Column(
                children: allocations.map((row) {
                  final approved =
                      row['approved_budget'] ?? row['ai_recommended_budget'];
                  final canEdit = _isAdmin &&
                      (budget['status'] == 'AI Recommended' ||
                          budget['status'] == 'Approved');
                  return Column(
                    children: [
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text('${row['department']}'),
                        subtitle: Text(
                          'Historical ${_budgetMoney(row['historical_expenditure'])}'
                          ' · Forecast ${row['forecasted_expenditure'] == null ? '—' : _budgetMoney(row['forecasted_expenditure'])}'
                          ' · Requested ${row['requested_budget'] == null ? '—' : _budgetMoney(row['requested_budget'])}'
                          '\nAI ${_budgetMoney(row['ai_recommended_budget'])}'
                          ' · Actual ${_budgetMoney(row['actual_expenditure'])}'
                          '${row['budget_utilization_pct'] == null ? '' : ' · ${_budgetNumber(row['budget_utilization_pct']).toStringAsFixed(1)}% used'}',
                        ),
                        isThreeLine: true,
                        trailing: canEdit
                            ? IconButton(
                                tooltip: 'Edit allocation',
                                onPressed:
                                    _busy ? null : () => _editAllocation(row),
                                icon: const Icon(Icons.edit_outlined),
                              )
                            : Text(_budgetMoney(approved)),
                      ),
                      if (row['missing_information'] != null)
                        Align(
                          alignment: Alignment.centerLeft,
                          child: Text(
                            '${row['missing_information']}',
                            style: const TextStyle(
                              color: Colors.deepOrange,
                              fontSize: 12,
                            ),
                          ),
                        ),
                      const Divider(),
                    ],
                  );
                }).toList(),
              ),
            ),
          if (_isAdmin)
            SectionCard(
              title: 'Department priorities',
              child: Column(
                children: [
                  _field(_priorityDepartment, 'Department'),
                  const SizedBox(height: 8),
                  _field(
                    _priority,
                    'Priority weight',
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Align(
                    alignment: Alignment.centerRight,
                    child: OutlinedButton(
                      onPressed: _busy || budget['status'] == 'Approved'
                          ? null
                          : _savePriority,
                      child: const Text('Save priority'),
                    ),
                  ),
                ],
              ),
            ),
          if (_isAdmin &&
              (budget['status'] == 'AI Recommended' ||
                  budget['status'] == 'Approved'))
            SectionCard(
              title: 'Add a department',
              child: Column(
                children: [
                  _field(_department, 'Department name'),
                  const SizedBox(height: 8),
                  _field(
                    _departmentAmount,
                    'Initial allocation (₹)',
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                  ),
                  const SizedBox(height: 8),
                  _field(_departmentReason, 'Reason for allocation'),
                  const SizedBox(height: 8),
                  Align(
                    alignment: Alignment.centerRight,
                    child: OutlinedButton(
                      onPressed: _busy ? null : _addDepartment,
                      child: const Text('Add department'),
                    ),
                  ),
                ],
              ),
            ),
          if (_isHod)
            SectionCard(
              title: 'Submit department budget requirement',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Your request is routed for administrator review and does not change the approved allocation.'
                    '${widget.user['department'] == null ? '' : ' Department: ${widget.user['department']}'}',
                    style: const TextStyle(color: _budgetMuted),
                  ),
                  const SizedBox(height: 8),
                  _field(
                    _requestAmount,
                    'Requested amount (₹)',
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                  ),
                  const SizedBox(height: 8),
                  _field(_requestReason, 'Requirement and justification'),
                  const SizedBox(height: 8),
                  Align(
                    alignment: Alignment.centerRight,
                    child: OutlinedButton(
                      onPressed: _busy ? null : _submitRequirement,
                      child: const Text('Submit request'),
                    ),
                  ),
                ],
              ),
            ),
          if (_history.isNotEmpty)
            SectionCard(
              title: 'Allocation history',
              child: Column(
                children: _history.map((row) {
                  final previous = row['previous_amount'];
                  return ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      '${row['department'] ?? row['revision_type'] ?? 'Change'}',
                    ),
                    subtitle: Text(
                      '${row['changed_by_name'] ?? 'User ${row['changed_by']}'} · '
                      '${row['reason']}\n'
                      '${row['changed_at'] ?? ''}',
                    ),
                    isThreeLine: true,
                    trailing: Text(
                      '${previous == null ? '—' : _budgetMoney(previous)} → '
                      '${_budgetMoney(row['revised_amount'])}',
                      textAlign: TextAlign.end,
                    ),
                  );
                }).toList(),
              ),
            ),
        ],
      ],
    );
  }
}
