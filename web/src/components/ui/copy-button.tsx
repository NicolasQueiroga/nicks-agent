import { useState } from 'react'
import { Copy, Check } from 'lucide-react'
import { Button } from './button'

interface CopyButtonProps {
  text: string
  variant?: 'default' | 'outline' | 'ghost'
  size?: 'default' | 'sm' | 'icon'
  className?: string
  label?: string
  showLabel?: boolean
}

/**
 * Button that copies text to clipboard with visual feedback.
 * Shows a checkmark for 2 seconds after copying.
 */
export function CopyButton({ 
  text, 
  variant = 'ghost', 
  size = 'icon',
  className = '',
  label = 'Copy',
  showLabel = false,
}: CopyButtonProps) {
  const [copied, setCopied] = useState(false)

  const handleCopy = () => {
    navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <Button
      variant={variant}
      size={size}
      onClick={handleCopy}
      className={className}
      title={copied ? 'Copied!' : label}
      aria-label={copied ? 'Copied!' : label}
    >
      {copied ? (
        <Check className={`h-4 w-4 text-green-500 ${showLabel ? 'mr-2' : ''}`} />
      ) : (
        <Copy className={`h-4 w-4 ${showLabel ? 'mr-2' : ''}`} />
      )}
      {showLabel && (copied ? 'Copied!' : label)}
    </Button>
  )
}
