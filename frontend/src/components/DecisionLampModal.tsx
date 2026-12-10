import { useState } from 'react'
import type { IncidentReport } from '../types'
import { GlassIcon } from './GlassIcon'
import { ScheduleDiffGantt } from './ScheduleDiffGantt'

interface Props {
  incident: IncidentReport
  onClose: () => void
  onDecide: (decision: string, optionId: string, reasonCode: string) => Promise<void>
}

export function DecisionLampModal({ incident, onClose, onDecide }: Props) {
  const options = incident.plans?.options ?? []
  const [chosenId, setChosenId] = useState<string>(incident.selected_option_id ?? incident.plans?.recommended_id ?? 'PLAN_C')
  const [reasonCode, setReasonCode] = useState<string>('SUPERVISOR_APPROVED')

  const chosenOption = options.find((o) => o.option_id === chosenId) ?? options[0]
  const dotTone = incident.requires_human_approval ? 'warn' : incident.trust_status === 'DEGRADED_TRUST' ? 'danger' : 'ok'

  return (
    <div className="dialog-backdrop" onClick={onClose}>
      <div className="authorization-sheet" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="panel-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <GlassIcon name="authorization-seal" size={24} />
            <div>
              <h2 className="panel-title">
                <span className={`dot ${dotTone}`} />
                {incident.machine_id} · Supervisor Authorization
              </h2>
              <div className="subtext">
                {incident.sop?.title ?? 'Operational Schedule Review'}
              </div>
            </div>
          </div>
          <button className="aero-btn" onClick={onClose}>Close</button>
        </div>

        {incident.ml && incident.ml.shap_causes.length > 0 && (
          <div style={{ marginBottom: 12, padding: 10, borderRadius: 12, background: 'rgba(255,255,255,0.62)', border: '1px solid rgba(148,163,184,0.26)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
              <span className="subtext" style={{ fontWeight: 600 }}>Feature Attribution</span>
              <span className="subtext mono">RUL {incident.ml.rul_interval[0]}–{incident.ml.rul_interval[1]}t</span>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
              {incident.ml.shap_causes.map((s) => (
                <div key={s.feature}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem' }}>
                    <span className="subtext mono">{s.feature}</span>
                    <strong style={{ color: '#090d16' }}>{s.share_pct}%</strong>
                  </div>
                  <div style={{ height: 5, borderRadius: 99, background: '#e2e8f0', marginTop: 3 }}>
                    <div style={{ height: 5, borderRadius: 99, width: `${Math.min(100, s.share_pct)}%`, background: 'linear-gradient(90deg, #0284c7, #4f46e5)' }} />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {options.length > 0 && (
          <div style={{ marginBottom: 12 }}>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
              {options.map((opt) => (
                <button
                  key={opt.option_id}
                  className={`aero-btn ${chosenId === opt.option_id ? 'primary' : ''}`}
                  onClick={() => setChosenId(opt.option_id)}
                  disabled={!opt.feasible}
                >
                  <span className={`dot ${opt.feasible ? 'ok' : 'danger'}`} />
                  {opt.option_id} {opt.feasible ? `(${opt.makespan_ticks}t)` : ''}
                </button>
              ))}
            </div>
            {chosenOption && <ScheduleDiffGantt option={chosenOption} />}
          </div>
        )}

        {incident.requires_human_approval && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', justifyContent: 'space-between', marginTop: 12 }}>
            <select
              value={reasonCode}
              onChange={(e) => setReasonCode(e.target.value)}
              style={{
                padding: '7px 10px',
                borderRadius: 10,
                border: '1px solid rgba(148,163,184,0.4)',
                background: 'rgba(255,255,255,0.88)',
                fontSize: '0.84rem',
                color: '#475569',
                fontFamily: 'inherit',
              }}
            >
              <option value="SUPERVISOR_APPROVED">Standard Authorization</option>
              <option value="PROTECT_ORDER_SLA">Order Priority Override</option>
              <option value="PREVENT_ASSET_DAMAGE">Asset Protection</option>
            </select>

            <div style={{ display: 'flex', gap: 8 }}>
              <button className="aero-btn danger" onClick={() => onDecide('REJECT_HOLD', chosenId, reasonCode)}>
                Reject &amp; Hold
              </button>
              <button className="aero-btn warn" onClick={() => onDecide('MODIFY_DERATE', 'PLAN_B', reasonCode)}>
                Approve Derating (-25%)
              </button>
              <button className="aero-btn primary" onClick={() => onDecide('APPROVE_EXECUTE', chosenId, reasonCode)}>
                <GlassIcon name="shield-lock" size={15} />
                Authorize Execution
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
