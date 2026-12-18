'use client'

import { useRef, useState } from 'react'
import { useSWRConfig } from 'swr'
import { CheckCircle2, FileSpreadsheet, Loader2, TriangleAlert, Upload, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Panel } from '@/components/dashboard/primitives'
import { ApiError, generateIdempotencyKey } from '@/lib/api/client'
import { uploadFeedbackCsv } from '@/lib/api/services'
import {
  CSV_ALLOWED_COLUMNS,
  MAX_CSV_BYTES,
  MAX_CSV_ROWS,
  type FeedbackUploadResponse,
} from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtBytes } from '@/lib/format'
import { cn } from '@/lib/utils'

type UploadState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'success'; data: FeedbackUploadResponse }
  | { status: 'error'; message: string; code?: string }

export function CsvUpload() {
  const { mutate } = useSWRConfig()
  const { user, isRegionalManager, assignedRegion } = useAuth()
  const inputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [idempotencyKey, setIdempotencyKey] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [state, setState] = useState<UploadState>({ status: 'idle' })

  function choose(next: File | undefined) {
    if (!next) return
    if (!next.name.toLowerCase().endsWith('.csv')) {
      setState({ status: 'error', message: 'Only .csv files are supported.' })
      return
    }
    if (next.size > MAX_CSV_BYTES) {
      setState({
        status: 'error',
        message: `File exceeds the 1 MiB (${MAX_CSV_BYTES.toLocaleString()} bytes) upload limit.`,
        code: 'payload_too_large',
      })
      return
    }
    setFile(next)
    setIdempotencyKey(generateIdempotencyKey())
    setState({ status: 'idle' })
  }

  async function upload() {
    if (!file) return
    setState({ status: 'loading' })
    try {
      const data = await uploadFeedbackCsv(file, {
        idempotencyKey: idempotencyKey ?? generateIdempotencyKey(),
        mockUser: user,
      })
      setState({ status: 'success', data })
      if (data.accepted > 0) {
        void mutate((key) =>
          Array.isArray(key) &&
          ['overview', 'emerging', 'feedback', 'routing'].includes(String(key[0])),
        ).catch(() => undefined)
      }
    } catch (error) {
      const apiErr = error instanceof ApiError ? error : null
      setState({
        status: 'error',
        message: (error as Error).message,
        code: apiErr?.code,
      })
    }
  }

  return (
    <Panel
      title="Bulk upload (CSV)"
      description={`Required column: text. Optional: channel, rating, store_id, created_at. Unknown columns are rejected. Max 1 MiB / ${MAX_CSV_ROWS} rows.`}
      bodyClassName="flex flex-col gap-3"
    >
      <p className="text-xs leading-relaxed text-muted-foreground">
        Allowed columns: <code className="font-mono">{CSV_ALLOWED_COLUMNS.join(', ')}</code>.
        {isRegionalManager
          ? ` As Regional Manager (${assignedRegion}), out-of-region or unresolved rows are rejected per row.`
          : ' Valid rows commit independently as live_unscored records.'}
      </p>

      <label
        htmlFor="csv-file"
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          choose(event.dataTransfer.files?.[0])
        }}
        className={cn(
          'flex cursor-pointer flex-col items-center gap-2 rounded-md border border-dashed px-4 py-6 text-center transition-colors focus-within:ring-2 focus-within:ring-ring',
          dragging ? 'border-primary bg-secondary' : 'border-input hover:bg-muted/50',
        )}
      >
        <Upload aria-hidden="true" className="size-5 text-muted-foreground" />
        <span className="text-sm font-medium text-foreground">
          Drop a CSV here or <span className="text-primary-strong">browse</span>
        </span>
        <span className="text-xs text-muted-foreground">Up to 1 MiB · Max {MAX_CSV_ROWS} rows</span>
        <input
          ref={inputRef}
          id="csv-file"
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          onChange={(event) => choose(event.target.files?.[0])}
        />
      </label>

      {file ? (
        <div className="flex items-center gap-3 rounded-md border border-border px-3 py-2">
          <FileSpreadsheet aria-hidden="true" className="size-4 text-primary" />
          <div className="flex min-w-0 flex-1 flex-col">
            <span className="truncate text-sm font-medium">{file.name}</span>
            <span className="text-xs text-muted-foreground">{fmtBytes(file.size)}</span>
          </div>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Remove file"
            onClick={() => {
              setFile(null)
              setIdempotencyKey(null)
              setState({ status: 'idle' })
              if (inputRef.current) inputRef.current.value = ''
            }}
          >
            <X aria-hidden="true" />
          </Button>
          <Button size="sm" onClick={() => void upload()} disabled={state.status === 'loading'}>
            {state.status === 'loading' ? <Loader2 aria-hidden="true" className="animate-spin" /> : <Upload aria-hidden="true" />}
            {state.status === 'loading' ? 'Uploading…' : 'Upload CSV'}
          </Button>
        </div>
      ) : null}

      <div aria-live="polite">
        {state.status === 'error' ? (
          <p role="alert" className="flex items-start gap-2 rounded-md bg-sev-critical-soft px-3 py-2 text-sm text-foreground">
            <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-sev-critical" />
            <span>{state.message}</span>
          </p>
        ) : null}
        {state.status === 'success' ? (
          <div className="flex flex-col gap-2 rounded-md bg-success-soft px-3 py-2 text-sm">
            <p className="flex items-center gap-2 font-medium">
              <CheckCircle2 aria-hidden="true" className="size-4 text-success" />
              Upload complete: {state.data.accepted} accepted, {state.data.rejected} rejected
            </p>
            {state.data.errors.length > 0 ? (
              <ul className="flex flex-col gap-0.5 pl-6 text-xs text-muted-foreground">
                {state.data.errors.slice(0, 10).map((error, index) => (
                  <li key={`${error.row}-${index}`}>
                    Row {error.row}: {error.message}
                  </li>
                ))}
                {state.data.errors.length > 10 ? (
                  <li>…and {state.data.errors.length - 10} more rejected row(s).</li>
                ) : null}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>
    </Panel>
  )
}
