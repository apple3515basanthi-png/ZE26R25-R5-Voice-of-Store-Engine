/**
 * MOCK DATA — Executive Overview matching OverviewResponse contract.
 */
import type { OverviewResponse } from '@/lib/api/types'
import { MOCK_EMERGING_ITEMS } from './alerts'

const weeklyTotals = [
  1380, 1450, 1520, 1490, 1560, 1610, 1540, 1480, 1590, 1630, 1570, 1520, 1600,
  1550, 1640, 1590, 1660, 1720, 1980, 2010, 1700, 1620, 1580, 1540, 1500, 1490,
]

export const MOCK_OVERVIEW: OverviewResponse = {
  filters: {
    region: 'All Regions',
    week_start: 'All Weeks',
    store_id: 'All Stores',
    severity: 'All Severities',
    channel: 'All Channels',
    source: 'all',
  },
  total_feedback: 39769,
  operational_issues: 31881,
  actionable_feedback: 24548,
  high_critical_feedback: 5406,
  emerging_alerts: 78,
  affected_stores: 60,
  unresolved_feedback: 7349,
  evaluation_scope: 'dashboard_counts_not_model_evaluation',
  evaluation_metrics: null,
  source_counts: { historical: 39769, live: 0 },
  weekly_trend: weeklyTotals.map((total, index) => ({
    week_start: `W${String(index + 1).padStart(2, '0')}`,
    label: `W${String(index + 1).padStart(2, '0')}`,
    total_feedback: total,
    operational_issues: Math.round(total * 0.8),
  })),
  severity_distribution: [
    { severity: 'critical', count: 163 },
    { severity: 'high', count: 5243 },
    { severity: 'medium', count: 13500 },
    { severity: 'low', count: 20863 },
  ],
  regional_issues: [
    { region: 'West', all_issues: 7500, high_critical: 1200 },
    { region: 'South', all_issues: 6800, high_critical: 1100 },
    { region: 'North', all_issues: 5500, high_critical: 900 },
    { region: 'Unresolved / Chain-Wide', all_issues: 5500, high_critical: 850 },
    { region: 'Central', all_issues: 4000, high_critical: 700 },
    { region: 'East', all_issues: 3200, high_critical: 550 },
  ],
  top_categories: [
    { issue_type_id: 'IT23', issue_type: 'Online order delivery delay / missed slot', count: 2900 },
    { issue_type_id: 'IT14', issue_type: 'Out of stock / empty shelves', count: 2100 },
    { issue_type_id: 'IT01', issue_type: 'Long checkout queue / slow billing', count: 2050 },
    { issue_type_id: 'IT26', issue_type: 'App / website crash, login or bug', count: 2000 },
    { issue_type_id: 'IT15', issue_type: 'Poor quality fresh produce', count: 1700 },
    { issue_type_id: 'IT24', issue_type: 'Wrong or missing items in online order', count: 1650 },
    { issue_type_id: 'IT20', issue_type: 'Promotion / offer not applied', count: 1450 },
    { issue_type_id: 'IT27', issue_type: 'Payment failure / money debited but order failed', count: 1400 },
  ],
  department_distribution: [
    { owner_function: 'Supply Chain', assigned: 9700, actionable: 6900 },
    { owner_function: 'Store Ops', assigned: 9100, actionable: 7300 },
    { owner_function: 'None (not actionable)', assigned: 7900, actionable: 0 },
    { owner_function: 'Digital', assigned: 5800, actionable: 4400 },
    { owner_function: 'Merchandising', assigned: 5000, actionable: 3600 },
    { owner_function: 'HR', assigned: 2600, actionable: 2100 },
  ],
  alert_summary: [
    { owner_function: 'Store Ops', critical: 9, high: 34, medium: 1, low: 0 },
    { owner_function: 'Merchandising', critical: 8, high: 10, medium: 1, low: 0 },
    { owner_function: 'HR', critical: 0, high: 4, medium: 2, low: 0 },
    { owner_function: 'Digital', critical: 0, high: 3, medium: 2, low: 0 },
    { owner_function: 'Supply Chain', critical: 0, high: 1, medium: 0, low: 0 },
  ],
  recent_alerts: MOCK_EMERGING_ITEMS,
  field_quality: {
    weekly_trend: 'illustrative',
    severity_distribution: 'approximate',
    regional_issues: 'approximate',
    top_categories: 'approximate',
    department_distribution: 'approximate',
    alert_summary: 'approximate',
    recent_alerts: 'partial',
  },
  data_source: 'mock',
}
