import type { Metadata } from 'next'
import { SubmitView } from '@/components/submit/submit-view'

export const metadata: Metadata = { title: 'Submit New Feedback' }

export default function SubmitFeedbackPage() {
  return <SubmitView />
}
