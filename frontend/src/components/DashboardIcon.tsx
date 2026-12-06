type IconName = 'bars' | 'close' | 'expand' | 'pie' | 'trend'

interface DashboardIconProps {
  className?: string
  name: IconName
  size?: number
}

export function DashboardIcon({
  className,
  name,
  size = 20,
}: DashboardIconProps) {
  const commonProps = {
    'aria-hidden': true as const,
    className,
    fill: 'none',
    height: size,
    stroke: 'currentColor',
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    strokeWidth: 2,
    viewBox: '0 0 24 24',
    width: size,
  }

  if (name === 'expand') {
    return (
      <svg {...commonProps}>
        <path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M8 21H5a2 2 0 0 1-2-2v-3" />
        <path d="M8 8 3 3m13 5 5-5M8 16l-5 5m13-5 5 5" />
      </svg>
    )
  }

  if (name === 'close') {
    return (
      <svg {...commonProps}>
        <path d="m6 6 12 12M18 6 6 18" />
      </svg>
    )
  }

  if (name === 'pie') {
    return (
      <svg {...commonProps}>
        <path d="M12 3v9h9A9 9 0 1 1 12 3Z" fill="currentColor" />
        <path d="M15 3.5A8.5 8.5 0 0 1 20.5 9H15V3.5Z" />
      </svg>
    )
  }

  if (name === 'trend') {
    return (
      <svg {...commonProps}>
        <path d="M3 17 9 11l4 4 8-9" />
        <path d="M15 6h6v6" />
      </svg>
    )
  }

  return (
    <svg {...commonProps}>
      <path d="M4 20V12h4v8H4Zm6 0V4h4v16h-4Zm6 0v-9h4v9h-4Z" />
    </svg>
  )
}
