import { HardDrive } from 'lucide-react'

export function SiteFooter() {
  return (
    <footer className="print:hidden border-t border-border px-4 py-3 lg:px-6">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <p className="flex items-center gap-1.5">
          <HardDrive aria-hidden="true" className="size-3.5" />
          Offline local engine · Zero external APIs
        </p>
        <p>Saffron Retail Group · Team Zeail · ZENITH ’26</p>
      </div>
    </footer>
  )
}
