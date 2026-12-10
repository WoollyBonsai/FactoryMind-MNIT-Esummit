import { useEffect, useRef } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'

export interface TelemetryPoint {
  tick: number
  temperature_k: number
  vibration_mms: number
  torque_nm: number
}

interface Props {
  machineId: string
  series: TelemetryPoint[]
}

export function TelemetryStrip({ machineId, series }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const plotRef = useRef<uPlot | null>(null)

  useEffect(() => {
    if (!containerRef.current) return
    const width = containerRef.current.clientWidth || 540
    const opts: uPlot.Options = {
      title: `${machineId} Telemetry`,
      width,
      height: 210,
      scales: {
        x: { time: false },
      },
      axes: [
        { stroke: '#475569', grid: { stroke: 'rgba(148,163,184,0.25)' } },
        { stroke: '#0284c7', grid: { stroke: 'rgba(148,163,184,0.25)' } },
      ],
      series: [
        { label: 'Tick' },
        { label: 'Temp (K)', stroke: '#ea580c', width: 2 },
        { label: 'Vib x10 (mm/s)', stroke: '#0284c7', width: 2 },
        { label: 'Torque (Nm)', stroke: '#16a34a', width: 2 },
      ],
    }

    const plot = new uPlot(opts, [[0], [309], [18], [40]], containerRef.current)
    plotRef.current = plot

    const onResize = () => {
      if (containerRef.current && plotRef.current) {
        plotRef.current.setSize({ width: containerRef.current.clientWidth || 540, height: 210 })
      }
    }
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      plot.destroy()
      plotRef.current = null
    }
  }, [machineId])

  useEffect(() => {
    if (!plotRef.current || series.length === 0) return
    plotRef.current.setData([
      series.map((p) => p.tick),
      series.map((p) => p.temperature_k),
      series.map((p) => p.vibration_mms * 10),
      series.map((p) => p.torque_nm),
    ])
  }, [series])

  return <div ref={containerRef} style={{ width: '100%' }} />
}
