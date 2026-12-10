interface Props {
  name:
    | 'brand-core'
    | 'cnc-mill'
    | 'precision-drill'
    | 'assembly-arm'
    | 'qc-scanner'
    | 'pack-crate'
    | 'shield-lock'
    | 'authorization-seal'
    | 'heat-fault'
    | 'sensor-drift'
    | 'benchmark-gauge'
    | 'merkle-chain'
    | 'wrench-repair'
    | 'stock-crate'
  size?: number
}

export function GlassIcon({ name, size = 17 }: Props) {
  return (
    <img
      src={`/icons/${name}.svg`}
      alt=""
      width={size}
      height={size}
      style={{ display: 'inline-block', flexShrink: 0 }}
    />
  )
}
