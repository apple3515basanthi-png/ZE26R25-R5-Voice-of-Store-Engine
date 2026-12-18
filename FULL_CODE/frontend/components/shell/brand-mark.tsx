import { AudioLines } from 'lucide-react'

export function BrandMark({ subtitle = 'Saffron Retail Group' }: { subtitle?: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="flex size-8 items-center justify-center rounded-md bg-primary-strong text-primary-foreground">
        <AudioLines aria-hidden="true" className="size-4.5" />
      </span>
      <div className="flex flex-col leading-tight">
        <span className="text-sm font-semibold text-foreground">Voice-of-Store</span>
        <span className="text-[11px] text-muted-foreground">{subtitle}</span>
      </div>
    </div>
  )
}
