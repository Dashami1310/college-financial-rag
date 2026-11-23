import React, { useEffect, useMemo, useState } from 'react'
import { ANNUAL_BUDGET_UPDATED_EVENT, budgetApi } from '../api/endpoints'
import { apiErrorMessage } from '../api/client'
import { DeptBarChart } from './Charts'
import { formatINR } from './UI'
import { useAuth } from '../context/AuthContext'
import type { AnnualBudget, AnnualBudgetSummary, BudgetRevision, DepartmentAllocation } from '../types'

interface BudgetManagementProps {
  departments: string[]
}

interface EditValues {
  amount: string
  reason: string
  priority: string
}

function currentFinancialYearStart() {
  const now = new Date()
  return now.getMonth() < 3 ? now.getFullYear() - 1 : now.getFullYear()
}

function statusStyle(status: string) {
  if (status === 'Approved') return 'bg-ledger-500/15 text-ledger-300'
  if (status === 'Under Review') return 'bg-risk-mid/15 text-risk-mid'
  if (status === 'AI Recommended') return 'bg-sky-400/10 text-sky-300'
  return 'bg-ink-600/60 text-parchment/60'
}

export default function BudgetManagement({ departments }: BudgetManagementProps) {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const isHod = user?.role === 'hod'
  const [budgets, setBudgets] = useState<AnnualBudgetSummary[]>([])
  const [budgetId, setBudgetId] = useState<number | null>(null)
  const [budget, setBudget] = useState<AnnualBudget | null>(null)
  const [history, setHistory] = useState<BudgetRevision[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [financialYear, setFinancialYear] = useState(() => {
    const start = currentFinancialYearStart() + 1
    return `${start}-${start + 1}`
  })
  const [totalBudgetInput, setTotalBudgetInput] = useState('')
  const [revisedTotalInput, setRevisedTotalInput] = useState('')
  const [totalRevisionReason, setTotalRevisionReason] = useState('')
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editValues, setEditValues] = useState<EditValues>({ amount: '', reason: '', priority: '1' })
  const [newDepartment, setNewDepartment] = useState('')
  const [newDepartmentAmount, setNewDepartmentAmount] = useState('')
  const [newDepartmentReason, setNewDepartmentReason] = useState('')
  const [priorityDepartment, setPriorityDepartment] = useState('')
  const [priorityValue, setPriorityValue] = useState('1')
  const [requirement, setRequirement] = useState('')
  const [requirementReason, setRequirementReason] = useState('')

  const yearOptions = useMemo(() => {
    const start = currentFinancialYearStart()
    const years = new Set(budgets.map((item) => item.financial_year))
    for (let offset = -1; offset <= 5; offset += 1) {
      const year = start + offset
      years.add(`${year}-${year + 1}`)
    }
    return [...years].sort()
  }, [budgets])

  useEffect(() => {
    budgetApi.list()
      .then(({ data }) => {
        setBudgets(data)
        if (data.length) setBudgetId(data[0].id)
      })
      .catch((err) => setError(apiErrorMessage(err)))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    if (budgetId === null) {
      setBudget(null)
      setHistory([])
      return
    }
    setLoading(true)
    Promise.all([budgetApi.get(budgetId), budgetApi.history(budgetId)])
      .then(([budgetResult, historyResult]) => {
        setBudget(budgetResult.data)
        setHistory(historyResult.data)
        setRevisedTotalInput(String(budgetResult.data.total_budget ?? ''))
      })
      .catch((err) => setError(apiErrorMessage(err)))
      .finally(() => setLoading(false))
  }, [budgetId])

  async function refreshSelected() {
    if (budgetId === null) return
    const budgetResult = await budgetApi.get(budgetId)
    setBudget(budgetResult.data)
    const [historyResult, listResult] = await Promise.all([
      budgetApi.history(budgetId),
      budgetApi.list(),
    ])
    setHistory(historyResult.data)
    setBudgets(listResult.data)
  }

  async function perform(action: () => Promise<unknown>, successMessage: string): Promise<boolean> {
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await action()
      window.dispatchEvent(new Event(ANNUAL_BUDGET_UPDATED_EVENT))
      await refreshSelected()
      setNotice(successMessage)
      return true
    } catch (err) {
      setError(apiErrorMessage(err))
      return false
    } finally {
      setBusy(false)
    }
  }

  async function createBudget(event: React.FormEvent) {
    event.preventDefault()
    if (!totalBudgetInput || Number(totalBudgetInput) <= 0) {
      setError('Enter an annual budget greater than zero.')
      return
    }
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const { data } = await budgetApi.create({
        financial_year: financialYear,
        total_budget: Number(totalBudgetInput),
      })
      window.dispatchEvent(new Event(ANNUAL_BUDGET_UPDATED_EVENT))
      const list = await budgetApi.list()
      setBudgets(list.data)
      setBudgetId(data.id)
      setTotalBudgetInput('')
      setNotice(`Draft budget for FY ${financialYear} created.`)
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  function beginEdit(row: DepartmentAllocation) {
    setEditingId(row.id)
    setEditValues({
      amount: String(row.approved_budget ?? row.ai_recommended_budget),
      reason: '',
      priority: String(row.priority),
    })
  }

  async function saveAllocation(row: DepartmentAllocation) {
    const amount = Number(editValues.amount)
    if (!Number.isFinite(amount) || amount < 0) {
      setError('Allocation must be a non-negative amount.')
      return
    }
    if (editValues.reason.trim().length < 3) {
      setError('Enter a reason for changing this allocation.')
      return
    }
    const currentTotal = budget?.allocations.reduce(
      (sum, allocation) => sum + (allocation.approved_budget ?? 0), 0,
    ) ?? 0
    const revisedTotal = currentTotal - (row.approved_budget ?? 0) + amount
    if (budget?.total_budget !== null && budget?.total_budget !== undefined && revisedTotal > budget.total_budget) {
      setError(`Allocations would exceed the available budget by ${formatINR(revisedTotal - budget.total_budget)}.`)
      return
    }
    const saved = await perform(
      () => budgetApi.updateAllocation(budget!.id, row.id, {
        approved_budget: amount,
        reason: editValues.reason.trim(),
        priority: Number(editValues.priority),
      }),
      `${row.department} allocation saved.`,
    )
    if (saved) setEditingId(null)
  }

  async function addAllocation(event: React.FormEvent) {
    event.preventDefault()
    if (!budget || !newDepartment.trim() || newDepartmentReason.trim().length < 3) {
      setError('Enter a department, allocation reason, and amount.')
      return
    }
    const amount = Number(newDepartmentAmount)
    if (!Number.isFinite(amount) || amount < 0) {
      setError('Allocation must be a non-negative amount.')
      return
    }
    const currentTotal = budget.allocations.reduce(
      (sum, allocation) => sum + (allocation.approved_budget ?? 0), 0,
    )
    if (budget.total_budget !== null && currentTotal + amount > budget.total_budget) {
      setError(`Allocations would exceed the available budget by ${formatINR(currentTotal + amount - budget.total_budget)}.`)
      return
    }
    await perform(
      () => budgetApi.addAllocation(budget.id, {
        department: newDepartment.trim(),
        approved_budget: amount,
        reason: newDepartmentReason.trim(),
        priority: 1,
      }),
      `${newDepartment.trim()} added to the budget.`,
    )
    setNewDepartment('')
    setNewDepartmentAmount('')
    setNewDepartmentReason('')
  }

  async function submitRequirement(event: React.FormEvent) {
    event.preventDefault()
    if (!budget || !requirement || requirementReason.trim().length < 3) {
      setError('Enter the requested amount and a reason.')
      return
    }
    const amount = Number(requirement)
    if (!Number.isFinite(amount) || amount < 0) {
      setError('Requested budget must be a non-negative amount.')
      return
    }
    await perform(
      () => budgetApi.submitRequirement(budget.id, {
        requested_budget: amount,
        reason: requirementReason.trim(),
      }),
      'Department budget requirement submitted for review.',
    )
    setRequirement('')
    setRequirementReason('')
  }

  async function savePriority(event: React.FormEvent) {
    event.preventDefault()
    if (!budget || !priorityDepartment.trim()) {
      setError('Enter the department whose allocation priority should change.')
      return
    }
    const priority = Number(priorityValue)
    if (!Number.isFinite(priority) || priority <= 0) {
      setError('Priority must be greater than zero.')
      return
    }
    await perform(
      () => budgetApi.setPriority(budget.id, {
        department: priorityDepartment.trim(),
        priority,
      }),
      `Priority for ${priorityDepartment.trim()} saved.`,
    )
    setPriorityDepartment('')
    setPriorityValue('1')
  }

  async function updateTotalBudget(event: React.FormEvent) {
    event.preventDefault()
    if (!budget) return
    const revised = Number(revisedTotalInput)
    if (!Number.isFinite(revised) || revised <= 0) {
      setError('Total institutional budget must be greater than zero.')
      return
    }
    if (revised < allocatedTotal) {
      setError(`Total budget cannot be below current allocations; reduce allocations by ${formatINR(allocatedTotal - revised)} first.`)
      return
    }
    if (budget.status === 'Approved' && totalRevisionReason.trim().length < 3) {
      setError('Enter a reason for revising the approved institutional budget.')
      return
    }
    await perform(
      () => budgetApi.update(budget.id, {
        total_budget: revised,
        reason: totalRevisionReason.trim() || undefined,
      }),
      'Institutional budget total updated.',
    )
    setTotalRevisionReason('')
  }

  const existingYears = new Set(budgets.map((item) => item.financial_year))
  const editedAmount = editingId === null ? null : Number(editValues.amount)
  const allocatedTotal = budget?.allocations.reduce((sum, row) => {
    const amount = editingId === row.id && Number.isFinite(editedAmount)
      ? editedAmount as number
      : row.approved_budget ?? 0
    return sum + amount
  }, 0) ?? 0
  const remaining = budget?.total_budget === null || budget?.total_budget === undefined
    ? null
    : budget.total_budget - allocatedTotal
  const hasManualEdits = history.some((row) => row.revision_type === 'allocation')

  return (
    <section className="mt-10 space-y-5">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-ledger-400">Financial Planning</p>
        <h2 className="mt-1 text-xl font-semibold text-parchment">Annual Budget Allocation &amp; Management</h2>
        <p className="mt-1 text-sm text-parchment/50">
          Review historical expenditure and forecasts, set departmental allocations, and track approval revisions.
        </p>
      </div>

      {error && <p role="alert" className="rounded-lg border border-risk-high/40 bg-risk-high/10 p-3 text-sm text-risk-high">{error}</p>}
      {notice && <p role="status" className="rounded-lg border border-ledger-500/30 bg-ledger-500/10 p-3 text-sm text-ledger-300">{notice}</p>}

      {isAdmin && (
        <form onSubmit={createBudget} className="panel grid gap-4 p-4 md:grid-cols-[1fr_1fr_auto] md:items-end">
          <label className="flex flex-col gap-1.5 text-xs font-medium text-parchment/50">
            Financial year
            <select className="input-field" value={financialYear} onChange={(event) => setFinancialYear(event.target.value)}>
              {yearOptions.map((year) => <option key={year} value={year}>{year}{existingYears.has(year) ? ' · exists' : ''}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-xs font-medium text-parchment/50">
            Total institutional budget (₹)
            <input
              className="input-field"
              type="number"
              min="0.01"
              step="0.01"
              required
              value={totalBudgetInput}
              onChange={(event) => setTotalBudgetInput(event.target.value)}
              placeholder="10000000"
            />
          </label>
          <button
            className="btn-primary disabled:cursor-not-allowed disabled:opacity-50"
            type="submit"
            disabled={busy || existingYears.has(financialYear)}
          >
            Create annual budget
          </button>
        </form>
      )}

      {isAdmin && budget && (
        <form onSubmit={updateTotalBudget} className="panel grid gap-3 p-4 md:grid-cols-[1fr_2fr_auto] md:items-end">
          <label className="flex flex-col gap-1.5 text-xs font-medium text-parchment/50">
            Update total budget (₹)
            <input
              className="input-field"
              type="number"
              min="0.01"
              step="0.01"
              value={revisedTotalInput}
              onChange={(event) => setRevisedTotalInput(event.target.value)}
              aria-label="Revised annual budget total"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-xs font-medium text-parchment/50">
            Reason {budget.status === 'Approved' ? '(required for approved budgets)' : '(optional)'}
            <input
              className="input-field"
              value={totalRevisionReason}
              onChange={(event) => setTotalRevisionReason(event.target.value)}
              placeholder="Explain the institutional budget change"
            />
          </label>
          <button className="btn-secondary" type="submit" disabled={busy}>Save total</button>
        </form>
      )}

      <div className="panel flex flex-wrap items-end gap-4 p-4">
        <label className="flex min-w-56 flex-col gap-1.5 text-xs font-medium text-parchment/50">
          Saved annual budgets
          <select
            className="input-field"
            value={budgetId ?? ''}
            onChange={(event) => setBudgetId(event.target.value ? Number(event.target.value) : null)}
          >
            <option value="">Select a financial year</option>
            {budgets.map((item) => (
              <option key={item.id} value={item.id}>
                FY {item.financial_year} · {item.status}
              </option>
            ))}
          </select>
        </label>
        {budget && (
          <span className={`badge ${statusStyle(budget.status)}`}>
            {budget.status}
          </span>
        )}
        {isAdmin && budget && budget.status !== 'Approved' && !hasManualEdits && (
          <button
            className="btn-secondary"
            type="button"
            disabled={busy}
            onClick={() => perform(
              () => budgetApi.generate(budget.id),
              'Recommendations generated from historical spending and forecasts.',
            )}
          >
            Generate recommendations
          </button>
        )}
        {isAdmin && budget && budget.status !== 'Approved' && (
          <button
            className="btn-primary"
            type="button"
            disabled={busy || !budget.allocations.length || allocatedTotal <= 0}
            onClick={() => perform(
              () => budgetApi.approve(budget.id),
              `FY ${budget.financial_year} budget approved.`,
            )}
          >
            Approve budget
          </button>
        )}
      </div>

      {loading ? (
        <div className="panel p-8 text-center text-sm text-parchment/50">Loading annual budget…</div>
      ) : !budget ? (
        <div className="panel p-8 text-center text-sm text-parchment/50">
          {isAdmin ? 'Create an annual budget to begin.' : 'No annual budgets are available yet.'}
        </div>
      ) : (
        <>
          <div className={`grid grid-cols-1 gap-4 ${isHod ? 'sm:grid-cols-2' : 'sm:grid-cols-2 xl:grid-cols-4'}`}>
            {!isHod && (
              <SummaryCard label="Total Annual Budget" value={budget.total_budget === null ? '—' : formatINR(budget.total_budget, true)} />
            )}
            <SummaryCard label={isHod ? 'Department Allocation' : 'AI Recommended'} value={formatINR(isHod ? (budget.approved_total || budget.recommended_total) : budget.recommended_total, true)} />
            {!isHod && (
              <>
                <SummaryCard label={budget.status === 'Approved' ? 'Approved Allocation' : 'Current Admin Allocation'} value={formatINR(allocatedTotal, true)} />
                <SummaryCard
                  label="Remaining Unallocated"
                  value={remaining === null ? '—' : formatINR(remaining, true)}
                  warning={remaining !== null && remaining < 0}
                />
              </>
            )}
          </div>

          {budget.warnings.length > 0 && (
            <div className="panel border-risk-mid/30 p-4">
              <h3 className="text-sm font-semibold text-risk-mid">Data gaps to review</h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-parchment/60">
                {[...new Set(budget.warnings)].map((warning) => <li key={warning}>{warning}</li>)}
              </ul>
            </div>
          )}

          {budget.allocations.length > 0 && (
            <>
              <div className="panel">
                <div className="panel-header">
                  <h3 className="font-display text-sm font-semibold text-parchment">Department-wise allocations</h3>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[1100px] text-left text-sm">
                    <thead>
                      <tr className="border-b border-ink-600/60 bg-ink-700/40">
                        {['Department', 'Historical expenditure', 'Forecast', 'Requested', 'AI recommendation', 'Admin allocation', 'Utilization', 'Actions'].map((label) => (
                          <th key={label} className="px-3 py-3 text-xs font-semibold uppercase tracking-wider text-parchment/50">{label}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {budget.allocations.map((row) => (
                        <tr key={row.id} className="border-b border-ink-600/30 align-top last:border-0">
                          <td className="px-3 py-3 text-parchment">{row.department}</td>
                          <td className="px-3 py-3 font-mono text-parchment/70">
                            {formatINR(row.historical_expenditure, true)}
                            <p className="mt-1 text-[11px] text-parchment/40">
                              Prior budget: {row.previous_budget === null ? '—' : formatINR(row.previous_budget, true)}
                            </p>
                            <p className="text-[11px] text-parchment/40">
                              Trend: {row.historical_trend || 'insufficient history'} · Recurring: {formatINR(row.recurring_expenses, true)}
                            </p>
                          </td>
                          <td className="px-3 py-3 font-mono text-parchment/70">{row.forecasted_expenditure === null ? '—' : formatINR(row.forecasted_expenditure, true)}</td>
                          <td className="px-3 py-3 font-mono text-parchment/70">{row.requested_budget === null ? '—' : formatINR(row.requested_budget, true)}</td>
                          <td className="px-3 py-3 font-mono text-ledger-300">{formatINR(row.ai_recommended_budget, true)}</td>
                          <td className="px-3 py-3 font-mono text-parchment">
                            {editingId === row.id && isAdmin ? (
                              <div className="min-w-44 space-y-2">
                                <input
                                  aria-label={`${row.department} approved allocation`}
                                  className="input-field w-40"
                                  type="number"
                                  min="0"
                                  step="0.01"
                                  value={editValues.amount}
                                  onChange={(event) => setEditValues({ ...editValues, amount: event.target.value })}
                                />
                                <input
                                  aria-label={`${row.department} management priority`}
                                  className="input-field w-40"
                                  type="number"
                                  min="0.0001"
                                  step="0.1"
                                  value={editValues.priority}
                                  onChange={(event) => setEditValues({ ...editValues, priority: event.target.value })}
                                />
                                <input
                                  aria-label={`${row.department} revision reason`}
                                  className="input-field w-48"
                                  value={editValues.reason}
                                  onChange={(event) => setEditValues({ ...editValues, reason: event.target.value })}
                                  placeholder="Reason for change"
                                />
                              </div>
                            ) : formatINR(row.approved_budget ?? row.ai_recommended_budget, true)}
                            {budget.total_budget && (
                              <p className="mt-1 text-[11px] text-parchment/40">
                                {(((row.approved_budget ?? row.ai_recommended_budget) / budget.total_budget) * 100).toFixed(1)}% of total
                              </p>
                            )}
                            <p className="text-[11px] text-parchment/40">
                              vs AI: {(row.approved_budget ?? row.ai_recommended_budget) >= row.ai_recommended_budget ? '+' : ''}
                              {formatINR((row.approved_budget ?? row.ai_recommended_budget) - row.ai_recommended_budget, true)}
                            </p>
                          </td>
                          <td className="px-3 py-3 text-parchment/70">
                            {row.budget_utilization_pct === null ? '—' : `${row.budget_utilization_pct.toFixed(1)}%`}
                            <p className="mt-1 text-[11px] text-parchment/40">Actual: {formatINR(row.actual_expenditure, true)}</p>
                            {row.historical_utilization_pct !== null && (
                              <p className="text-[11px] text-parchment/40">
                                Prior FY: {row.historical_utilization_pct.toFixed(1)}% · Unused: {formatINR(row.unutilized_budget ?? 0, true)}
                              </p>
                            )}
                          </td>
                          <td className="px-3 py-3">
                            {isAdmin && editingId === row.id ? (
                              <div className="flex flex-wrap gap-2">
                                <button className="btn-primary text-xs" type="button" disabled={busy} onClick={() => saveAllocation(row)}>Save</button>
                                <button className="btn-secondary text-xs" type="button" onClick={() => setEditingId(null)}>Cancel</button>
                              </div>
                            ) : isAdmin && (budget.status === 'AI Recommended' || budget.status === 'Approved') ? (
                              <div className="flex flex-wrap gap-2">
                                <button className="btn-secondary text-xs" type="button" disabled={busy} onClick={() => beginEdit(row)}>Edit</button>
                                <button
                                  className="btn-secondary text-xs"
                                  type="button"
                                  disabled={busy || row.approved_budget === row.ai_recommended_budget}
                                  onClick={() => perform(
                                    () => budgetApi.updateAllocation(budget.id, row.id, {
                                      approved_budget: row.ai_recommended_budget,
                                      reason: 'Reset to AI recommendation',
                                    }),
                                    `${row.department} reset to the AI recommendation.`,
                                  )}
                                >
                                  Reset to AI
                                </button>
                              </div>
                            ) : <span className="text-xs text-parchment/35">
                              {isAdmin ? 'Generate recommendations first' : 'View only'}
                            </span>}
                            {row.missing_information && (
                              <p className="mt-2 max-w-48 text-[11px] text-risk-mid">{row.missing_information}</p>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="panel">
                <div className="panel-header">
                  <h3 className="font-display text-sm font-semibold text-parchment">Allocation and actual expenditure</h3>
                </div>
                <div className="p-4">
                  <DeptBarChart
                    data={budget.allocations.map((row) => ({
                      department: row.department,
                      budget: editingId === row.id && editedAmount !== null && Number.isFinite(editedAmount)
                        ? editedAmount
                        : row.approved_budget ?? row.ai_recommended_budget,
                      expenditure: row.actual_expenditure,
                    }))}
                  />
                </div>
              </div>
            </>
          )}

          {isAdmin && (
            <form onSubmit={savePriority} className="panel grid gap-3 p-4 md:grid-cols-[1fr_1fr_auto] md:items-end">
              <label className="flex flex-col gap-1.5 text-xs font-medium text-parchment/50">
                Department
                <input
                  className="input-field"
                  list="budget-departments"
                  value={priorityDepartment}
                  onChange={(event) => setPriorityDepartment(event.target.value)}
                  placeholder="Select or enter a department"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-xs font-medium text-parchment/50">
                Management priority weight
                <input
                  className="input-field"
                  type="number"
                  min="0.0001"
                  step="0.1"
                  value={priorityValue}
                  onChange={(event) => setPriorityValue(event.target.value)}
                />
              </label>
              <button className="btn-secondary" type="submit" disabled={busy || budget.status === 'Approved'}>
                Save priority
              </button>
            </form>
          )}

          {isAdmin && (budget.status === 'AI Recommended' || budget.status === 'Approved') && (
            <form onSubmit={addAllocation} className="panel space-y-3 p-4">
              <h3 className="text-sm font-semibold text-parchment">Add a department</h3>
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                <input
                  className="input-field"
                  list="budget-departments"
                  value={newDepartment}
                  onChange={(event) => setNewDepartment(event.target.value)}
                  placeholder="Department name"
                  aria-label="New department name"
                />
                <datalist id="budget-departments">
                  {departments.map((name) => <option key={name} value={name} />)}
                </datalist>
                <input
                  className="input-field"
                  type="number"
                  min="0"
                  step="0.01"
                  required
                  value={newDepartmentAmount}
                  onChange={(event) => setNewDepartmentAmount(event.target.value)}
                  placeholder="Initial allocation (₹)"
                  aria-label="Initial department allocation"
                />
                <input
                  className="input-field"
                  value={newDepartmentReason}
                  onChange={(event) => setNewDepartmentReason(event.target.value)}
                  placeholder="Reason for adding allocation"
                  aria-label="Reason for adding allocation"
                />
                <button className="btn-secondary" type="submit" disabled={busy}>Add department</button>
              </div>
            </form>
          )}

          {isHod && (
            <form onSubmit={submitRequirement} className="panel space-y-3 p-4">
              <h3 className="text-sm font-semibold text-parchment">Submit department budget requirement</h3>
              <p className="text-xs text-parchment/50">Your request is routed for administrator review and does not change the approved allocation.</p>
              <div className="grid gap-3 md:grid-cols-[1fr_2fr_auto]">
                <input
                  className="input-field"
                  type="number"
                  min="0"
                  step="0.01"
                  value={requirement}
                  onChange={(event) => setRequirement(event.target.value)}
                  placeholder="Requested amount (₹)"
                  aria-label="Requested department budget"
                />
                <input
                  className="input-field"
                  value={requirementReason}
                  onChange={(event) => setRequirementReason(event.target.value)}
                  placeholder="Requirement and justification"
                  aria-label="Budget requirement reason"
                />
                <button className="btn-secondary" type="submit" disabled={busy}>Submit request</button>
              </div>
            </form>
          )}

          {history.length > 0 && (
            <div className="panel">
              <div className="panel-header">
                <h3 className="font-display text-sm font-semibold text-parchment">Allocation history</h3>
              </div>
              <div className="overflow-x-auto p-4">
                <table className="w-full min-w-[720px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-ink-600/60 text-xs uppercase text-parchment/50">
                      <th className="px-3 py-2">Department / change</th>
                      <th className="px-3 py-2">Previous</th>
                      <th className="px-3 py-2">New amount</th>
                      <th className="px-3 py-2">Changed by</th>
                      <th className="px-3 py-2">Reason</th>
                      <th className="px-3 py-2">Date</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((revision) => (
                      <tr key={revision.id} className="border-b border-ink-600/30 last:border-0">
                        <td className="px-3 py-3 text-parchment/80">
                          {revision.department || revision.revision_type.replace('_', ' ')}
                          {revision.revision_type === 'priority' ? ' · priority' : ''}
                        </td>
                        <td className="px-3 py-3 font-mono text-parchment/60">{revision.previous_amount === null ? '—' : formatINR(revision.previous_amount)}</td>
                        <td className="px-3 py-3 font-mono text-parchment/80">{formatINR(revision.revised_amount)}</td>
                        <td className="px-3 py-3 text-parchment/70">{revision.changed_by_name || `User ${revision.changed_by}`}</td>
                        <td className="max-w-xs px-3 py-3 text-parchment/60">{revision.reason}</td>
                        <td className="whitespace-nowrap px-3 py-3 text-xs text-parchment/50">{new Date(revision.changed_at).toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  )
}

function SummaryCard({ label, value, warning = false }: { label: string; value: string; warning?: boolean }) {
  return (
    <div className="panel p-4">
      <p className="text-xs font-semibold uppercase tracking-wider text-parchment/45">{label}</p>
      <p className={`mt-2 font-mono text-xl font-semibold ${warning ? 'text-risk-high' : 'text-ledger-300'}`}>{value}</p>
    </div>
  )
}
