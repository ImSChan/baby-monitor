function StatusBadge({ children, type = 'normal' }) {
  const colorMap = {
    normal: 'bg-emerald-400/15 text-emerald-700 border-emerald-200',
    warning: 'bg-amber-400/15 text-amber-700 border-amber-200',
    danger: 'bg-rose-400/15 text-rose-700 border-rose-200',
    info: 'bg-blue-400/15 text-blue-700 border-blue-200',
  }

  return (
    <span
      className={
        'inline-flex items-center rounded-full border px-3 py-1 text-xs font-semibold ' +
        colorMap[type]
      }
    >
      {children}
    </span>
  )
}

export default StatusBadge
