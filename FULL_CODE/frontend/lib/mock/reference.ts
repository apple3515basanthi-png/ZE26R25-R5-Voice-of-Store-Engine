/**
 * MOCK DATA — reference lists matching frontend-api-contract.md shapes.
 * Store records align with StoreItem (store_id, store_name, city, state, region, format).
 * Used strictly when NEXT_PUBLIC_USE_MOCK_DATA !== "false".
 */
import type { IssueCategory, Severity, StoreItem } from '@/lib/api/types'
import { STANDARD_CHANNELS, UNRESOLVED_REGION } from '@/lib/api/types'

export const MOCK_REGIONS = ['Central', 'East', 'North', 'South', 'West', UNRESOLVED_REGION]
export const MOCK_STORE_REGIONS = ['Central', 'East', 'North', 'South', 'West']
export const MOCK_SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low']
export const MOCK_CHANNELS: string[] = [...STANDARD_CHANNELS]

export const MOCK_WEEKS = Array.from({ length: 26 }, (_, index) => {
  const date = new Date(Date.UTC(2026, 2, 30 + index * 7))
  const week_start = date.toISOString().slice(0, 10)
  return { week_start, label: `W${String(index + 1).padStart(2, '0')} · ${week_start}` }
})

export const MOCK_STORES: StoreItem[] = [
  { store_id: 'ST-B1HRP', store_name: 'Saffron Hyper Vijay Nagar', city: 'Indore', state: 'MP', region: 'Central', format: 'Hyper' },
  { store_id: 'ST-FAZ5R', store_name: 'Saffron Express Bhawarkuan', city: 'Indore', state: 'MP', region: 'Central', format: 'Express' },
  { store_id: 'ST-JF6RC', store_name: 'Saffron Express Napier Town', city: 'Jabalpur', state: 'MP', region: 'Central', format: 'Express' },
  { store_id: 'ST-LZWVE', store_name: 'Saffron Market Arera Colony', city: 'Bhopal', state: 'MP', region: 'Central', format: 'Market' },
  { store_id: 'ST-M3B5V', store_name: 'Saffron Express Freeganj', city: 'Ujjain', state: 'MP', region: 'Central', format: 'Express' },
  { store_id: 'ST-NL50I', store_name: 'Saffron Market Palasia', city: 'Indore', state: 'MP', region: 'Central', format: 'Market' },
  { store_id: 'ST-RRI9Q', store_name: 'Saffron Express Telibandha', city: 'Raipur', state: 'CG', region: 'Central', format: 'Express' },
  { store_id: 'ST-VQDPW', store_name: 'Saffron Express Nehru Nagar', city: 'Bhopal', state: 'MP', region: 'Central', format: 'Express' },
  { store_id: 'ST-XAHPU', store_name: 'Saffron Hyper MP Nagar', city: 'Bhopal', state: 'MP', region: 'Central', format: 'Hyper' },
  { store_id: 'ST-ZLR7H', store_name: 'Saffron Market City Centre', city: 'Gwalior', state: 'MP', region: 'Central', format: 'Market' },
  { store_id: 'ST-ZX6E5', store_name: 'Saffron Market Shankar Nagar', city: 'Raipur', state: 'CG', region: 'Central', format: 'Market' },
  { store_id: 'ST-D69EG', store_name: null, city: null, state: null, region: 'East', format: null },
  { store_id: 'ST-H0PEI', store_name: null, city: null, state: null, region: 'East', format: null },
  { store_id: 'ST-5S4XI', store_name: 'Saffron Express Vaishali Nagar', city: 'Jaipur', state: 'RJ', region: 'North', format: 'Express' },
  { store_id: 'ST-ALA1P', store_name: 'Saffron Market Sarabha Nagar', city: 'Ludhiana', state: 'PB', region: 'North', format: 'Market' },
  { store_id: 'ST-FG0F3', store_name: 'Saffron Market Lajpat Nagar', city: 'New Delhi', state: 'DL', region: 'North', format: 'Market' },
  { store_id: 'ST-FX7C5', store_name: 'Saffron Express Mayur Vihar', city: 'New Delhi', state: 'DL', region: 'North', format: 'Express' },
  { store_id: 'ST-NPYQ5', store_name: null, city: null, state: null, region: 'North', format: null },
  { store_id: 'ST-BLYKN', store_name: null, city: null, state: null, region: 'South', format: null },
  { store_id: 'ST-C6EO2', store_name: 'Saffron Market Jayanagar', city: 'Bengaluru', state: 'KA', region: 'South', format: 'Market' },
  { store_id: 'ST-KXEU6', store_name: null, city: null, state: null, region: 'South', format: null },
  { store_id: 'ST-JGAH4', store_name: 'Saffron Express Baner', city: 'Pune', state: 'MH', region: 'West', format: 'Express' },
  { store_id: 'ST-UGHH4', store_name: 'Saffron Market Borivali', city: 'Mumbai', state: 'MH', region: 'West', format: 'Market' },
]

export const MOCK_TAXONOMY: IssueCategory[] = [
  { issue_type_id: 'IT01', issue_type: 'Long checkout queue / slow billing', owner_function: 'Store Ops' },
  { issue_type_id: 'IT06', issue_type: 'Hygiene lapse (pests, dirty food areas, foul smell)', owner_function: 'Store Ops' },
  { issue_type_id: 'IT08', issue_type: 'Physical safety hazard (wet floor, wiring, falling stock)', owner_function: 'Store Ops' },
  { issue_type_id: 'IT10', issue_type: 'Refrigeration / cold-chain failure', owner_function: 'Store Ops' },
  { issue_type_id: 'IT11', issue_type: 'Equipment breakdown (AC, lift, lights, scale, POS)', owner_function: 'Store Ops' },
  { issue_type_id: 'IT14', issue_type: 'Out of stock / empty shelves', owner_function: 'Supply Chain' },
  { issue_type_id: 'IT15', issue_type: 'Poor quality fresh produce', owner_function: 'Merchandising' },
  { issue_type_id: 'IT16', issue_type: 'Expired / near-expiry product on shelf', owner_function: 'Store Ops' },
  { issue_type_id: 'IT17', issue_type: 'EX-1 public worked incident category', owner_function: null },
  { issue_type_id: 'IT18', issue_type: 'Allergen / ingredient labelling error', owner_function: 'Merchandising' },
  { issue_type_id: 'IT20', issue_type: 'Promotion / offer not applied', owner_function: 'Merchandising' },
  { issue_type_id: 'IT21', issue_type: 'Private-label product quality', owner_function: 'Merchandising' },
  { issue_type_id: 'IT23', issue_type: 'Online order delivery delay / missed slot', owner_function: 'Supply Chain' },
  { issue_type_id: 'IT24', issue_type: 'Wrong or missing items in online order', owner_function: 'Supply Chain' },
  { issue_type_id: 'IT26', issue_type: 'App / website crash, login or bug', owner_function: 'Digital' },
  { issue_type_id: 'IT27', issue_type: 'Payment failure / money debited but order failed', owner_function: 'Digital' },
  { issue_type_id: 'IT28', issue_type: 'Refund / return not processed', owner_function: 'Digital' },
  { issue_type_id: 'IT29', issue_type: 'Loyalty points / coupon problem', owner_function: 'Digital' },
  { issue_type_id: 'NI01', issue_type: 'Non-issue (general praise / neutral)', owner_function: 'None (not actionable)' },
  { issue_type_id: 'NI02', issue_type: 'Non-issue (category name not shown in source)', owner_function: 'None (not actionable)' },
  { issue_type_id: 'NI03', issue_type: 'Non-issue (category name not shown in source)', owner_function: 'None (not actionable)' },
]

export function findMockStore(storeId: string | null | undefined): StoreItem | undefined {
  if (!storeId) return undefined
  return MOCK_STORES.find((store) => store.store_id === storeId)
}

export function findMockCategory(code: string): IssueCategory | undefined {
  return MOCK_TAXONOMY.find((item) => item.issue_type_id === code)
}
