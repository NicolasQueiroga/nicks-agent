import * as React from 'react'
import { createPortal } from 'react-dom'
import { cn } from '@/lib/utils'

interface DropdownProps {
  trigger: React.ReactNode
  children: React.ReactNode
  align?: 'start' | 'end'
}

export function Dropdown({ trigger, children, align = 'end' }: DropdownProps) {
  const [open, setOpen] = React.useState(false)
  const [coords, setCoords] = React.useState({ top: 0, left: 0, right: 0 })
  const triggerRef = React.useRef<HTMLDivElement>(null)

  React.useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      const target = event.target as Node
      // Check if click is outside trigger and menu
      if (triggerRef.current && !triggerRef.current.contains(target)) {
        const menu = document.getElementById('dropdown-menu')
        if (!menu || !menu.contains(target)) {
          setOpen(false)
        }
      }
    }

    function handleScroll() {
      if (open) setOpen(false)
    }

    if (open) {
      document.addEventListener('mousedown', handleClickOutside)
      window.addEventListener('scroll', handleScroll, true)
      return () => {
        document.removeEventListener('mousedown', handleClickOutside)
        window.removeEventListener('scroll', handleScroll, true)
      }
    }
  }, [open])

  const handleOpen = () => {
    if (triggerRef.current) {
      const rect = triggerRef.current.getBoundingClientRect()
      setCoords({
        top: rect.bottom + 4,
        left: rect.left,
        right: window.innerWidth - rect.right,
      })
    }
    setOpen(!open)
  }

  return (
    <>
      <div ref={triggerRef} onClick={handleOpen} className="inline-block cursor-pointer">
        {trigger}
      </div>
      {open &&
        createPortal(
          <div
            id="dropdown-menu"
            className="fixed z-[9999] min-w-[180px] rounded-md border border-border bg-popover p-1 shadow-lg"
            style={{
              top: coords.top,
              ...(align === 'end' ? { right: coords.right } : { left: coords.left }),
            }}
          >
            <div onClick={() => setOpen(false)}>{children}</div>
          </div>,
          document.body
        )}
    </>
  )
}

interface DropdownItemProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'default' | 'destructive'
}

export function DropdownItem({
  className,
  variant = 'default',
  ...props
}: DropdownItemProps) {
  return (
    <button
      className={cn(
        'flex w-full items-center gap-2 rounded-sm px-3 py-2 text-sm outline-none transition-colors hover:bg-accent text-left',
        variant === 'destructive' && 'text-destructive hover:bg-destructive/10',
        className
      )}
      {...props}
    />
  )
}

export function DropdownSeparator() {
  return <div className="my-1 h-px bg-border" />
}
