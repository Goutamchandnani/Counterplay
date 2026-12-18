import type { ButtonHTMLAttributes } from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '../../lib/utils'

const buttonStyles = cva(
  'inline-flex items-center justify-center gap-2 rounded-md border font-medium transition-colors disabled:pointer-events-none disabled:opacity-50',
  {
    variants: {
      variant: {
        primary:
          'border-transparent bg-emerald-400 text-slate-950 hover:bg-emerald-300',
        secondary:
          'border-slate-700 bg-slate-800 text-slate-100 hover:bg-slate-700',
        ghost:
          'border-transparent bg-transparent text-slate-200 hover:bg-slate-800',
      },
      size: {
        default: 'min-h-10 px-4 text-sm',
        sm: 'min-h-8 px-3 text-xs',
      },
    },
    defaultVariants: {
      variant: 'secondary',
      size: 'default',
    },
  },
)

interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonStyles> {}

export function Button({
  className,
  size,
  variant,
  ...props
}: ButtonProps) {
  return (
    <button
      className={cn(buttonStyles({ size, variant }), className)}
      {...props}
    />
  )
}