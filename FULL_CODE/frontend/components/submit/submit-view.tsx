'use client'

import { useRef, useState } from 'react'
import { useSWRConfig } from 'swr'
import { Eye, Loader2, Save } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { PageHeader, Panel } from '@/components/dashboard/primitives'
import { ApiError, generateIdempotencyKey } from '@/lib/api/client'
import { createFeedback, previewFeedback } from '@/lib/api/services'
import { STANDARD_CHANNELS, type FeedbackCreateRequest } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtChannel } from '@/lib/format'
import { useScope } from '@/lib/scope-context'
import { ClassificationResult, type ResultState } from './classification-result'
import { CsvUpload } from './csv-upload'

interface FormErrors {
  text?: string
  rating?: string
  store_id?: string
}

export function SubmitView() {
  const { mutate } = useSWRConfig()
  const { stores } = useScope()
  const { user, isRegionalManager, assignedRegion } = useAuth()

  const [text, setText] = useState('')
  const [channel, setChannel] = useState<string>('in_app')
  const [rating, setRating] = useState<string>('')
  const [storeId, setStoreId] = useState<string>('')
  const [createdAt, setCreatedAt] = useState<string>('')
  const [errors, setErrors] = useState<FormErrors>({})
  const [result, setResult] = useState<ResultState>({ status: 'idle' })

  // Reuse the same Idempotency-Key when retrying an unchanged payload to prevent duplicates.
  const idempotencyRef = useRef<{ fingerprint: string; key: string } | null>(null)

  const selectableStores = isRegionalManager
    ? stores.filter((store) => store.region === assignedRegion)
    : stores

  function buildPayload(): FeedbackCreateRequest {
    return {
      text: text.trim(),
      channel: channel.trim() || undefined,
      rating: rating ? Number(rating) : null,
      store_id: storeId || null,
      created_at: createdAt ? new Date(createdAt).toISOString() : null,
    }
  }

  function validate(): FormErrors {
    const next: FormErrors = {}
    if (!text.trim()) next.text = 'Feedback text cannot be blank.'
    if (rating) {
      const parsed = Number(rating)
      if (!Number.isInteger(parsed) || parsed < 1 || parsed > 5) {
        next.rating = 'Rating must be an integer from 1 to 5.'
      }
    }
    if (isRegionalManager && !storeId) {
      next.store_id = `Regional managers (${assignedRegion}) must select a store in their assigned region.`
    }
    return next
  }

  async function handleAction(mode: 'preview' | 'save') {
    const nextErrors = validate()
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    const payload = buildPayload()
    setResult({ status: 'loading', mode })

    try {
      if (mode === 'preview') {
        const data = await previewFeedback(payload, user)
        setResult({ status: 'success', mode: 'preview', data })
      } else {
        const fingerprint = JSON.stringify(payload)
        if (!idempotencyRef.current || idempotencyRef.current.fingerprint !== fingerprint) {
          idempotencyRef.current = { fingerprint, key: generateIdempotencyKey() }
        }
        const data = await createFeedback(payload, {
          idempotencyKey: idempotencyRef.current.key,
          mockUser: user,
        })
        setResult({ status: 'success', mode: 'save', data })
        // Revalidate every dashboard surface that can include newly persisted feedback.
        void mutate((key) =>
          Array.isArray(key) &&
          ['overview', 'emerging', 'feedback', 'routing'].includes(String(key[0])),
        ).catch(() => undefined)
      }
    } catch (error) {
      const apiErr = error instanceof ApiError ? error : null
      setResult({
        status: 'error',
        message: (error as Error).message,
        code: apiErr?.code,
        requestId: apiErr?.requestId,
      })
    }
  }

  function onReset() {
    setText('')
    setRating('')
    setStoreId('')
    setCreatedAt('')
    setErrors({})
    idempotencyRef.current = null
    setResult({ status: 'idle' })
  }

  const loading = result.status === 'loading'

  return (
    <>
      <PageHeader
        title="Submit New Feedback"
        description="Preview an ephemeral prediction without saving, persist a single live_unscored record (with Idempotency-Key), or upload a CSV batch (max 1 MiB / 500 rows)."
      />

      <div className="grid gap-4 xl:grid-cols-[1.25fr_1fr]">
        <div className="flex flex-col gap-4">
          <Panel
            title="Feedback details"
            description={
              isRegionalManager
                ? `Scoped to your assigned region (${assignedRegion}). Unresolved stores are administrator-only.`
                : 'Only feedback text is required. Unspecified store IDs are kept unresolved unless uniquely inferred by exact locality.'
            }
          >
            <form
              noValidate
              onSubmit={(event) => {
                event.preventDefault()
                void handleAction('save')
              }}
              className="flex flex-col gap-4"
            >
              <div className="flex flex-col gap-1.5">
                <label htmlFor="fb-text" className="text-sm font-medium text-foreground">Feedback text</label>
                <Textarea
                  id="fb-text"
                  rows={6}
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                  aria-invalid={Boolean(errors.text)}
                  aria-describedby={errors.text ? 'fb-text-error' : undefined}
                  placeholder="Enter customer review, in-app comment, call-centre ticket, or staff shift note…"
                  className="min-h-32 resize-y text-sm leading-relaxed"
                />
                {errors.text ? <p id="fb-text-error" className="text-xs text-destructive" role="alert">{errors.text}</p> : null}
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <Field id="fb-store" label={isRegionalManager ? 'Store (required for your region)' : 'Store (optional)'} error={errors.store_id}>
                  <NativeSelect
                    id="fb-store"
                    value={storeId}
                    aria-invalid={Boolean(errors.store_id)}
                    onChange={(event) => setStoreId(event.target.value)}
                    options={[
                      {
                        value: '',
                        label: isRegionalManager ? 'Select an assigned-region store' : 'Unknown / not provided',
                      },
                      ...selectableStores.map((store) => ({
                        value: store.store_id,
                        label: store.store_name ? `${store.store_id} · ${store.store_name}` : `${store.store_id} (${store.region})`,
                      })),
                    ]}
                  />
                </Field>
                <Field id="fb-channel" label="Channel (optional)">
                  <NativeSelect
                    id="fb-channel"
                    value={channel}
                    onChange={(event) => setChannel(event.target.value)}
                    options={STANDARD_CHANNELS.map((item) => ({ value: item, label: fmtChannel(item) }))}
                  />
                </Field>
                <Field id="fb-rating" label="Rating 1–5 (optional)" error={errors.rating}>
                  <NativeSelect
                    id="fb-rating"
                    value={rating}
                    aria-invalid={Boolean(errors.rating)}
                    onChange={(event) => setRating(event.target.value)}
                    options={[
                      { value: '', label: 'Not provided' },
                      { value: '1', label: '1 — Very poor' },
                      { value: '2', label: '2 — Poor' },
                      { value: '3', label: '3 — Neutral' },
                      { value: '4', label: '4 — Good' },
                      { value: '5', label: '5 — Excellent' },
                    ]}
                  />
                </Field>
                <Field id="fb-created-at" label="Event timestamp (optional)">
                  <Input
                    id="fb-created-at"
                    type="datetime-local"
                    value={createdAt}
                    onChange={(event) => setCreatedAt(event.target.value)}
                    className="h-8"
                  />
                </Field>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-4">
                <Button type="button" variant="ghost" onClick={onReset} disabled={loading}>
                  Clear
                </Button>
                <Button type="button" variant="outline" onClick={() => void handleAction('preview')} disabled={loading}>
                  {loading && result.mode === 'preview' ? <Loader2 aria-hidden="true" className="animate-spin" /> : <Eye aria-hidden="true" />}
                  {loading && result.mode === 'preview' ? 'Previewing…' : 'Preview classification'}
                </Button>
                <Button type="submit" disabled={loading}>
                  {loading && result.mode === 'save' ? <Loader2 aria-hidden="true" className="animate-spin" /> : <Save aria-hidden="true" />}
                  {loading && result.mode === 'save' ? 'Saving…' : 'Submit & save'}
                </Button>
              </div>
            </form>
          </Panel>
          <CsvUpload />
        </div>

        <ClassificationResult state={result} />
      </div>
    </>
  )
}

function Field({ id, label, error, children }: { id: string; label: string; error?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-foreground">{label}</label>
      {children}
      {error ? <p className="text-xs text-destructive" role="alert">{error}</p> : null}
    </div>
  )
}
