import type { Metadata } from 'next'
import { PerformanceView } from '@/components/performance/performance-view'

export const metadata: Metadata = { title: 'Model Performance' }

export default function ModelPerformancePage() {
  return <PerformanceView />
}
