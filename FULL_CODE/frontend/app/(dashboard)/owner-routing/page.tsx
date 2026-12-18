import type { Metadata } from 'next'
import { RoutingView } from '@/components/routing/routing-view'

export const metadata: Metadata = { title: 'Owner Routing' }

export default function OwnerRoutingPage() {
  return <RoutingView />
}
