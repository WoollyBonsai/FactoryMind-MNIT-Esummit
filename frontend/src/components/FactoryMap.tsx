import { useMemo } from 'react'
import {
  Background,
  Edge,
  Handle,
  Node,
  NodeProps,
  Position,
  ReactFlow,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { BufferState, MachineTelemetry } from '../types'
import { GlassIcon } from './GlassIcon'

interface MachineNodeData extends Record<string, unknown> {
  machine: MachineTelemetry
  selected: boolean
  onSelect: (id: string) => void
}

function iconForType(type: string) {
  if (type === 'cnc_milling') return 'cnc-mill' as const
  if (type === 'precision_drill') return 'precision-drill' as const
  if (type === 'assembly_cell') return 'assembly-arm' as const
  if (type === 'quality_inspection') return 'qc-scanner' as const
  return 'pack-crate' as const
}

function dotClassForState(state: string) {
  if (state === 'RUNNING') return 'ok'
  if (state === 'DEGRADING') return 'warn'
  if (state === 'FAULT') return 'danger'
  if (state === 'MAINTENANCE') return 'maint'
  return ''
}

function MachineNode({ data }: NodeProps<Node<MachineNodeData>>) {
  const { machine, selected, onSelect } = data
  return (
    <div
      className={`machine-node ${machine.state} ${selected ? 'selected' : ''}`}
      onClick={() => onSelect(machine.machine_id)}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') onSelect(machine.machine_id)
      }}
    >
      <Handle type="target" position={Position.Left} />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: '0.92rem', color: '#090d16', letterSpacing: '-0.015em' }}>
          <GlassIcon name={iconForType(machine.type)} size={16} />
          {machine.machine_id}
        </span>
        <span className={`dot ${dotClassForState(machine.state)}`} title={machine.state} />
      </div>
      <div style={{ marginTop: 6, display: 'flex', justifyContent: 'space-between', color: '#6b7788', fontSize: '0.76rem', fontWeight: 500 }}>
        <span>{machine.temperature_k.toFixed(0)} K</span>
        <span>{machine.vibration_mms.toFixed(1)} mm/s</span>
        <span>{machine.rpm.toFixed(0)} rpm</span>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

const nodeTypes = { machine: MachineNode }

const POSITIONS: Record<string, { x: number; y: number }> = {
  'CNC-01': { x: 16, y: 18 },
  'DRILL-01': { x: 256, y: 18 },
  'CNC-02': { x: 16, y: 148 },
  'DRILL-02': { x: 256, y: 148 },
  'ASSY-01': { x: 496, y: 82 },
  'QC-01': { x: 724, y: 82 },
  'PACK-01': { x: 952, y: 82 },
}

interface Props {
  machines: Record<string, MachineTelemetry>
  buffers: Record<string, BufferState>
  selectedMachine: string
  onSelectMachine: (id: string) => void
}

export function FactoryMap({ machines, buffers, selectedMachine, onSelectMachine }: Props) {
  const nodes: Node<MachineNodeData>[] = useMemo(() => {
    return Object.values(machines).map((m) => ({
      id: m.machine_id,
      type: 'machine',
      position: POSITIONS[m.machine_id] ?? { x: 0, y: 0 },
      data: {
        machine: m,
        selected: selectedMachine === m.machine_id,
        onSelect: onSelectMachine,
      },
      draggable: false,
    }))
  }, [machines, selectedMachine, onSelectMachine])

  const edges: Edge[] = useMemo(() => {
    const wip = (id: string) => {
      const b = buffers[id]
      return b ? `${b.level}/${b.capacity}` : ''
    }
    const edgeStyle = { stroke: '#64748b', strokeWidth: 1.6 }
    return [
      { id: 'e1', source: 'CNC-01', target: 'DRILL-01', animated: true, label: wip('buf_cnc01_drill01'), style: edgeStyle },
      { id: 'e2', source: 'CNC-02', target: 'DRILL-02', animated: true, label: wip('buf_cnc02_drill02'), style: edgeStyle },
      { id: 'e3', source: 'DRILL-01', target: 'ASSY-01', animated: true, label: wip('buf_lines_assy01'), style: edgeStyle },
      { id: 'e4', source: 'DRILL-02', target: 'ASSY-01', animated: true, style: edgeStyle },
      { id: 'e5', source: 'ASSY-01', target: 'QC-01', animated: true, label: wip('buf_assy01_qc01'), style: edgeStyle },
      { id: 'e6', source: 'QC-01', target: 'PACK-01', animated: true, label: wip('buf_qc01_pack01'), style: edgeStyle },
    ]
  }, [buffers])

  return (
    <div style={{ width: '100%', height: 270, borderRadius: 14, overflow: 'hidden', border: '1px solid rgba(148,163,184,0.3)', background: 'rgba(255,255,255,0.42)' }}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        proOptions={{ hideAttribution: true }}
        nodesConnectable={false}
      >
        <Background color="#cbd5e1" gap={22} />
      </ReactFlow>
    </div>
  )
}
