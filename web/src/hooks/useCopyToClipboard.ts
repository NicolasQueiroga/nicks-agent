import { useState, useCallback } from 'react'

/**
 * Hook for copying text to clipboard with visual feedback.
 * Returns [copied, copy] where:
 * - copied: boolean indicating if text was recently copied
 * - copy: function to copy text to clipboard
 *
 * The copied state resets to false after 2 seconds.
 */
export function useCopyToClipboard(resetDelay = 2000): [boolean, (text: string) => void] {
  const [copied, setCopied] = useState(false)

  const copy = useCallback(
    (text: string) => {
      navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), resetDelay)
    },
    [resetDelay]
  )

  return [copied, copy]
}
