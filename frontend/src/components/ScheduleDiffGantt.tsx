import type { ScheduleOption } from '../types'

interface Props {
  option: ScheduleOption
}

export function ScheduleDiffGantt({ option }: Props) {
  if (!option.feasible) {
    return (
      <div style={{ padding: '10px 12px', borderRadius: 12, background: 'rgba(254, 226, 226, 0.72)', border: '1px solid rgba(220,38,38,0.28)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontWeight: 650, color: '#090d16', fontSize: '0.9rem', display: 'inline-flex', alignItems: 'center', gap: 7 }}>
          <span className="dot danger" />
          {option.title}
        </span>
        <span className="subtext mono">{(option.unsat_core ?? []).join(', ')}</span>
      </div>
    )
  }

  const bars = option.gantt_bars ?? []
  const maxEnd = Math.max(45, ...bars.map((b) => b.end))

  return (
    <div style={{ padding: '10px 12px', borderRadius: 12, background: 'rgba(255, 255, 255, 0.65)', border: '1px solid rgba(148,163,184,0.28)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 7 }}>
        <span style={{ fontWeight: 650, fontSize: '0.92rem', color: '#090d16', letterSpacing: '-0.015em', display: 'inline-flex', alignItems: 'center', gap: 7 }}>
          <span className="dot ok" />
          {option.title}
        </span>
        <span className="subtext mono">
          {option.makespan_ticks}t · Δ{option.total_tardiness_ticks}t
        </span>
      </div>
      {(['lineA', 'lineB'] as const).map((line) => (
        <div key={line} className="gantt-row">
          <span className="subtext mono" style={{ fontWeight: 600 }}>{line}</span>
          <div className="gantt-track">
            {bars
              .filter((b) => b.line === line)
              .map((b) => {
                const leftPct = (b.start / maxEnd) * 100
                const widthPct = Math.max(6, ((b.end - b.start) / maxEnd) * 100)
                const bg =
                  b.kind === 'maintenance'
                    ? 'linear-gradient(135deg, #6366f1, #4f46e5)'
                    : b.rerouted
                    ? 'linear-gradient(135deg, #d97706, #f59e0b)'
                    : 'linear-gradient(135deg, #0284c7, #38bdf8)'
                return (
                  <div
                    key={`${b.id}-${b.start}`}
                    className="gantt-bar"
                    style={{ left: `${leftPct}%`, width: `${widthPct}%`, background: bg }}
                    title={`${b.label} [${b.start}–${b.end}]`}
                  >
                    {b.id}
                  </div>
                )
              })}
          </div>
        </div>
      ))}
    </div>
  )
}
