import { ChevronDown } from 'lucide-react'
import { cn } from '@/lib/utils'

export interface NativeSelectOption {
  value: string
  label: string
}

interface NativeSelectProps extends Omit<React.ComponentProps<'select'>, 'children'> {
  options: NativeSelectOption[]
  containerClassName?: string
}

export function NativeSelect({ options, className, containerClassName, ...props }: NativeSelectProps) {
  return (
    <div className={cn('relative', containerClassName)}>
      <select
        className={cn(
          'h-8 w-full appearance-none rounded-md border border-input bg-card pl-2.5 pr-8 text-sm text-foreground shadow-xs outline-none transition-colors hover:border-[#c1c9d2] focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive',
          className,
        )}
        {...props}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      <ChevronDown
        aria-hidden="true"
        className="pointer-events-none absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
      />
    </div>
  )
}
