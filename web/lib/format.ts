export const pct = (v: number | null | undefined, d = 1) =>
  v == null ? '–' : `${(v * 100).toFixed(d)}%`

export const num = (v: number | null | undefined, d = 2) =>
  v == null ? '–' : v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })

export const big = (v: number | null | undefined) => {
  if (v == null) return '–'
  const a = Math.abs(v)
  if (a >= 1e12) return `${(v / 1e12).toFixed(2)}T`
  if (a >= 1e9) return `${(v / 1e9).toFixed(2)}B`
  if (a >= 1e6) return `${(v / 1e6).toFixed(1)}M`
  return v.toFixed(0)
}

export const verdictClass = (v: string | null) =>
  ({
    'BUY CANDIDATE': 'v-buy',
    WATCHLIST: 'v-watch',
    'GOOD - NO PRICE': 'v-watch',
    'NOT GOOD': 'v-bad',
    'INSUFFICIENT DATA': 'v-na',
    ERROR: 'v-na',
  })[v ?? ''] ?? 'v-na'
