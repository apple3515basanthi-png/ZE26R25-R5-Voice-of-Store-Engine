/**
 * MOCK DATA — causal emerging alerts matching EmergingIssueItem contract.
 * Confidence values are heuristic support scores (confidence_type = heuristic_not_probability).
 */
import type { EmergingIssueItem } from '@/lib/api/types'

export const MOCK_EMERGING_ITEMS: EmergingIssueItem[] = [
  {
    as_of_week_start: '2026-09-21',
    store_id: 'ST-XAHPU',
    store_name: 'Saffron Hyper MP Nagar',
    region: 'Central',
    issue_type_id: 'IT18',
    issue_type: 'Allergen / ingredient labelling error',
    owner_function: 'Merchandising',
    escalation_level: 'L4_immediate_incident_command',
    effective_severity: 'critical',
    confidence: 0.694,
    confidence_type: 'heuristic_not_probability',
    current_issue_count: 4,
    current_complaint_rate: 0.089,
    actionable_count: 4,
    evidence_feedback_ids: ['FB-CSDLZAYV', 'FB-NX2ENHOE', 'FB-3TO6YXAJ', 'FB-YMWH82ER'],
    recommended_action:
      'Withdraw mislabelled product from display immediately, verify allergen/veg-dot declaration, and notify Merchandising compliance.',
    suggested_response_target:
      'Suggested recommendation: immediate same-day escalation to Store Ops / Functional Head and Safety Lead.',
    trajectory: [
      { week_start: 'W08', count: 1 },
      { week_start: 'W09', count: 1 },
      { week_start: 'W12', count: 1 },
      { week_start: 'W16', count: 1 },
      { week_start: 'W19', count: 1 },
      { week_start: 'W25', count: 1 },
      { week_start: 'W26', count: 4 },
    ],
  },
  makeAlert('2026-09-21', 'North', 'ST-FX7C5', 'Saffron Express Mayur Vihar', 'Store Ops', 'IT06', 'Hygiene lapse (pests, dirty food areas, foul smell)', 'high', 0.642, 3),
  makeAlert('2026-09-21', 'West', 'ST-JGAH4', 'Saffron Express Baner', 'Store Ops', 'IT16', 'Expired / near-expiry product on shelf', 'high', 0.618, 3),
  makeAlert('2026-09-14', 'Central', 'ST-VQDPW', 'Saffron Express Nehru Nagar', 'Store Ops', 'IT16', 'Expired / near-expiry product on shelf', 'high', 0.605, 2),
  makeAlert('2026-09-14', 'Central', 'ST-XAHPU', 'Saffron Hyper MP Nagar', 'Store Ops', 'IT08', 'Physical safety hazard (wet floor, wiring, falling stock)', 'high', 0.631, 3),
  makeAlert('2026-09-14', 'Central', 'ST-B1HRP', 'Saffron Hyper Vijay Nagar', 'Merchandising', 'IT18', 'Allergen / ingredient labelling error', 'critical', 0.678, 2),
  makeAlert('2026-09-07', 'North', 'ST-FG0F3', 'Saffron Market Lajpat Nagar', 'Store Ops', 'IT11', 'Equipment breakdown (AC, lift, lights, scale, POS)', 'medium', 0.584, 2),
  makeAlert('2026-09-07', 'North', 'ST-ALA1P', 'Saffron Market Sarabha Nagar', 'Store Ops', 'IT08', 'Physical safety hazard (wet floor, wiring, falling stock)', 'high', 0.622, 3),
  makeAlert('2026-09-07', 'South', 'ST-C6EO2', 'Saffron Market Jayanagar', 'Store Ops', 'IT08', 'Physical safety hazard (wet floor, wiring, falling stock)', 'high', 0.611, 2),
  makeAlert('2026-08-31', 'West', 'ST-UGHH4', 'Saffron Market Borivali', 'Digital', 'IT29', 'Loyalty points / coupon problem', 'medium', 0.562, 2),
  makeAlert('2026-08-31', 'West', 'ST-UGHH4', 'Saffron Market Borivali', 'Store Ops', 'IT11', 'Equipment breakdown (AC, lift, lights, scale, POS)', 'medium', 0.579, 2),
  makeAlert('2026-08-31', 'North', 'ST-5S4XI', 'Saffron Express Vaishali Nagar', 'Store Ops', 'IT10', 'Refrigeration / cold-chain failure', 'high', 0.648, 3),
]

function makeAlert(
  as_of_week_start: string,
  region: string,
  store_id: string,
  store_name: string,
  owner_function: EmergingIssueItem['owner_function'],
  issue_type_id: string,
  issue_type: string,
  effective_severity: EmergingIssueItem['effective_severity'],
  confidence: number,
  current_issue_count: number,
): EmergingIssueItem {
  return {
    as_of_week_start,
    store_id,
    store_name,
    region,
    issue_type_id,
    issue_type,
    owner_function,
    escalation_level:
      effective_severity === 'critical'
        ? 'L4_immediate_incident_command'
        : effective_severity === 'high'
          ? 'L3_urgent_functional_escalation'
          : 'L2_priority_queue',
    effective_severity,
    confidence,
    confidence_type: 'heuristic_not_probability',
    current_issue_count,
    current_complaint_rate: Number((current_issue_count * 0.018).toFixed(3)),
    actionable_count: current_issue_count,
    evidence_feedback_ids: [],
  }
}

const candidatePool = [130, 58, 47, 52, 44, 61, 49, 42, 55, 46, 63, 41, 48, 52, 45, 57, 43, 50, 60, 44, 47, 53, 42, 49, 46, 41]

export const MOCK_ALERT_BUDGET = candidatePool.map((candidates, index) => ({
  week_start: `W${String(index + 1).padStart(2, '0')}`,
  candidates,
  selected: 3,
}))

export const MOCK_ALERT_CAP_NOTE =
  'Every week (26/26) reaches the official 3-alert/week cap without flood penalty (flood factor = 1.0). Mean 49.42 evidence-qualified candidates/week; 1,207 overflow candidates; median rank-3 minus rank-4 priority margin 0.0122.'
