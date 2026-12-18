import type { Metadata } from 'next'
import { BriefsView } from '@/components/briefs/briefs-view'

export const metadata: Metadata = { title: 'Regional Weekly Briefs' }

export default function RegionalBriefsPage() {
  return <BriefsView />
}
