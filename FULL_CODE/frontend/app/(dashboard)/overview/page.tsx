import type { Metadata } from 'next'
import { OverviewView } from '@/components/overview/overview-view'

export const metadata: Metadata = { title: 'Executive Overview' }

export default function OverviewPage() {
  return <OverviewView />
}
