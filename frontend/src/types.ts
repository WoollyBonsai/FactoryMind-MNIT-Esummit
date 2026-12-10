export interface MachineTelemetry {
  machine_id: string
  line_id: string
  type: string
  state: 'RUNNING' | 'IDLE' | 'DEGRADING' | 'FAULT' | 'MAINTENANCE' | 'BLOCKED' | 'STARVED'
  opcua_status: string
  temperature_k: number
  vibration_mms: number
  torque_nm: number
  rpm: number
  target_rpm: number
  max_safe_rpm: number
  warning_temp_k: number
  max_safe_temp_k: number
  warning_vibration_mms: number
  max_safe_vibration_mms: number
  tool_wear_min: number
  power_w: number
  bearing_health: number
  active_fault: string | null
  last_failure_mode: string | null
  active_job_id: string | null
  active_lot_id: string | null
  scrap_rate: number
  tick?: number
}

export interface MachineML {
  machine_id: string
  fault_probability: number
  iso_anomaly_score: number
  rul_ticks_est: number
  rul_interval: [number, number]
  shap_causes: Array<{ feature: string; share_pct: number; direction: string }>
  latency_ms: number
}

export interface GanttBar {
  id: string
  order_id?: string
  label: string
  line: string
  machine: string
  start: number
  end: number
  rerouted?: boolean
  kind: 'production' | 'maintenance'
}

export interface ScheduleOption {
  option_id: string
  title: string
  description: string
  feasible: boolean
  status: string
  makespan_ticks?: number
  total_tardiness_ticks?: number
  wear_cost_penalty?: number
  stability_score?: number
  solve_ms?: number
  unsat_core?: string[]
  gantt_bars?: GanttBar[]
}

export interface IncidentReport {
  run_id: string
  machine_id: string
  status: string
  requires_human_approval: boolean
  autonomy_tier?: string
  trust_status: string
  title: string
  summary: string
  recommended_action?: string
  ml?: MachineML
  qc_trace?: {
    scrap_detected: boolean
    implicated_machine: string | null
    confidence: number
    evidence_summary: string
  }
  sop?: {
    sop_id: string
    title: string
    part_code: string
    part_sku: string
    estimated_repair_ticks: number
  }
  plans?: {
    baseline: ScheduleOption
    options: ScheduleOption[]
    recommended_id: string
  }
  selected_option_id?: string
  saga?: {
    steps: Array<{ step_id: string; name: string; status: string }>
    rollback_events: Array<{ step_id: string; name: string; trigger_reason: string }>
  }
  trace: Array<{ agent: string; summary: string; ts: string }>
}

export interface BufferState {
  level: number
  capacity: number
}

export interface SpareState {
  on_hand: number
  reserved: number
  capacity: number
  reorder_point: number
  lead_time_ticks: number
}

export interface OrderState {
  order_id: string
  part_family: string
  quantity: number
  completed_qty: number
  scrap_qty: number
  priority: number
  assigned_line: string
  status: string
  due_tick: number
}

export interface OeeMetrics {
  availability: number
  effectiveness: number
  quality: number
  oee: number
}

export interface PlantSnapshot {
  tick: number
  ts: string
  plant_id: string
  machines: Record<string, MachineTelemetry>
  buffers: Record<string, BufferState>
  spares: Record<string, SpareState>
  technicians: { in_use: number; capacity: number }
  orders: OrderState[]
  oee: OeeMetrics
  ml?: Record<string, MachineML>
  incident?: IncidentReport | null
}

export interface AuditRecord {
  seq: number
  event_id: string
  ts: string
  actor: string
  action_type: string
  autonomy_tier: string
  merkle_root: string
}

export interface AuditVerifyResult {
  valid: boolean
  checked_entries: number
  latest_merkle_root?: string
  error?: string
}

export interface BenchmarkStrategyResult {
  strategy: string
  oee: OeeMetrics
  completed_units: number
  scrap_units: number
  downtime_pct: number
  repairs: number
  false_escalations: number
  safety_violations: number
}
