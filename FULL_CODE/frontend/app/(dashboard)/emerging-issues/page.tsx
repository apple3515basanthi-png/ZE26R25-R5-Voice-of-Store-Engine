import type { Metadata } from 'next'
import { EmergingView } from '@/components/emerging/emerging-view'

export const metadata: Metadata = { title: 'Emerging Issues' }

export default function EmergingIssuesPage() {
  return <EmergingView />
}
