import Link from 'next/link'
import { createClient } from '@/lib/supabase/server'
import { pct, num, verdictClass } from '@/lib/format'

export const dynamic = 'force-dynamic'

const PAGE_SIZE = 100
const VERDICTS = ['BUY CANDIDATE', 'WATCHLIST', 'GOOD - NO PRICE', 'NOT GOOD', 'INSUFFICIENT DATA', 'ERROR']
const SHORTLIST = 'shortlist' // BUY CANDIDATE + WATCHLIST

// Sortable columns: key -> [label, ascending by default?]
const SORTS: Record<string, [string, boolean]> = {
  price_to_limit: ['Price / limit', true],
  roce_worst: ['ROCE', false],
  fcfroce_worst: ['FCFROCE', false],
  d_oi_fds: ['ΔOI/FDS', false],
  d_fcf_fds: ['ΔFCF/FDS', false],
  liabilities_to_equity: ['L/E', true],
  mcap_fcf: ['MCAP/FCF', true],
  ev_oi_high: ['EV/OI', true],
  mcap_bv: ['MCAP/BV', true],
  ticker: ['Ticker', true],
}

type Row = Record<string, string | number | null>
type SP = Record<string, string | undefined>

function href(sp: SP, change: SP) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries({ ...sp, ...change })) if (v) p.set(k, v)
  const s = p.toString()
  return s ? `/?${s}` : '/'
}

export default async function Dashboard({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams
  const verdict = sp.verdict ?? SHORTLIST
  const sort = sp.sort && SORTS[sp.sort] ? sp.sort : 'price_to_limit'
  const asc = sp.dir ? sp.dir === 'asc' : SORTS[sort][1]
  const page = Math.max(1, Number(sp.page) || 1)
  const q = (sp.q ?? '').replace(/[^\p{L}\p{N} .&-]/gu, '').trim()

  const supabase = await createClient()
  const { data: claims } = await supabase.auth.getClaims()

  let query = supabase.from('stock_screen').select('*', { count: 'exact' })
  if (verdict === SHORTLIST) query = query.in('verdict', ['BUY CANDIDATE', 'WATCHLIST'])
  else if (verdict !== 'all') query = query.eq('verdict', verdict)
  if (sp.country) query = query.eq('country', sp.country)
  if (sp.sector) query = query.eq('sector', sp.sector)
  if (q) query = query.or(`ticker.ilike.%${q}%,name.ilike.%${q}%`)
  query = query
    .order(sort, { ascending: asc, nullsFirst: false })
    .order('ticker')
    .range((page - 1) * PAGE_SIZE, page * PAGE_SIZE - 1)

  const [{ data, count, error }, { data: facets }] = await Promise.all([
    query,
    supabase.from('stock_screen_facets').select('kind, value, n'),
  ])
  const rows = (data ?? []) as Row[]
  const f = (facets ?? []) as { kind: string; value: string; n: number }[]
  const facet = (kind: string) => f.filter((x) => x.kind === kind).sort((a, b) => a.value.localeCompare(b.value))
  const verdictCount = (v: string) => f.find((x) => x.kind === 'verdict' && x.value === v)?.n ?? 0
  const total = f.filter((x) => x.kind === 'verdict').reduce((s, x) => s + x.n, 0)
  const fetchedAt = f.find((x) => x.kind === 'fetched_at')?.value
  const pages = Math.max(1, Math.ceil((count ?? 0) / PAGE_SIZE))

  const sortLink = (key: string) => {
    const nextAsc = sort === key ? !asc : SORTS[key][1]
    return href(sp, { sort: key, dir: nextAsc ? 'asc' : 'desc', page: undefined })
  }
  const arrow = (key: string) => (sort === key ? (asc ? ' ▲' : ' ▼') : '')

  return (
    <main>
      <header className="top">
        <h1>Stock screen</h1>
        <span className="muted">
          {fetchedAt ? `Data fetched ${new Date(fetchedAt).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' })} UTC · ` : ''}
          {String(claims?.claims?.email ?? '')}{' '}
          <form action="/auth/signout" method="post" style={{ display: 'inline' }}>
            <button className="link" type="submit">Sign out</button>
          </form>
        </span>
      </header>

      {total === 0 && !error && (
        <p className="note">
          No data visible. Either the screener has not uploaded yet, or this account has not been granted
          access (app_metadata.dashboard = true).
        </p>
      )}
      {error && <p className="error">Could not load data: {error.message}</p>}

      <nav className="counts">
        <Link className={verdict === SHORTLIST ? 'on' : ''} href={href(sp, { verdict: undefined, page: undefined })}>
          Shortlist {verdictCount('BUY CANDIDATE') + verdictCount('WATCHLIST')}
        </Link>
        {VERDICTS.filter(verdictCount).map((v) => (
          <Link key={v} className={verdict === v ? 'on' : ''} href={href(sp, { verdict: v, page: undefined })}>
            {v.toLowerCase()} {verdictCount(v)}
          </Link>
        ))}
        <Link className={verdict === 'all' ? 'on' : ''} href={href(sp, { verdict: 'all', page: undefined })}>
          all {total}
        </Link>
      </nav>

      <form className="filters" method="get">
        <input type="hidden" name="verdict" value={verdict === SHORTLIST ? '' : verdict} />
        <input type="hidden" name="sort" value={sp.sort ?? ''} />
        <input type="hidden" name="dir" value={sp.dir ?? ''} />
        <label>
          Search
          <input name="q" defaultValue={q} placeholder="Ticker or name" />
        </label>
        <label>
          Country
          <select name="country" defaultValue={sp.country ?? ''}>
            <option value="">All</option>
            {facet('country').map((c) => (
              <option key={c.value} value={c.value}>{c.value} ({c.n})</option>
            ))}
          </select>
        </label>
        <label>
          Sector
          <select name="sector" defaultValue={sp.sector ?? ''}>
            <option value="">All</option>
            {facet('sector').map((c) => (
              <option key={c.value} value={c.value}>{c.value} ({c.n})</option>
            ))}
          </select>
        </label>
        <button type="submit">Apply</button>
        <Link href="/">Reset</Link>
      </form>

      <div className="tablewrap">
        <table>
          <thead>
            <tr>
              <th className="l"><a href={sortLink('ticker')}>Ticker{arrow('ticker')}</a></th>
              <th className="l">Name</th>
              <th className="l">Country</th>
              <th className="l">Verdict</th>
              <th>Price</th>
              <th>Limit price</th>
              {(['price_to_limit', 'roce_worst', 'fcfroce_worst', 'd_oi_fds', 'd_fcf_fds', 'liabilities_to_equity', 'mcap_fcf', 'ev_oi_high', 'mcap_bv'] as const).map((k) => (
                <th key={k}><a href={sortLink(k)}>{SORTS[k][0]}{arrow(k)}</a></th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const n = (k: string) => (r[k] == null ? null : Number(r[k]))
              return (
                <tr key={String(r.ticker)}>
                  <td className="l"><Link href={`/stock/${encodeURIComponent(String(r.ticker))}`}>{r.ticker}</Link></td>
                  <td className="l name" title={String(r.name ?? '')}>{r.name}</td>
                  <td className="l">{r.country}</td>
                  <td className="l"><span className={`verdict ${verdictClass(r.verdict as string)}`}>{r.verdict}</span></td>
                  <td>{num(n('price'))} <span className="muted">{r.currency}</span></td>
                  <td>{num(n('limit_price'))}</td>
                  <td>{num(n('price_to_limit'))}</td>
                  <td>{pct(n('roce_worst'))}</td>
                  <td>{pct(n('fcfroce_worst'))}</td>
                  <td>{pct(n('d_oi_fds'))}</td>
                  <td>{pct(n('d_fcf_fds'))}</td>
                  <td>{num(n('liabilities_to_equity'), 1)}</td>
                  <td>{num(n('mcap_fcf'), 1)}</td>
                  <td>{num(n('ev_oi_high'), 1)}</td>
                  <td>{num(n('mcap_bv'), 1)}</td>
                </tr>
              )
            })}
            {rows.length === 0 && (
              <tr><td className="l muted" colSpan={15}>No stocks match these filters.</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="pager">
        <span className="muted">{count ?? 0} stocks · page {page} of {pages}</span>
        {page > 1 && <Link href={href(sp, { page: String(page - 1) })}>← Previous</Link>}
        {page < pages && <Link href={href(sp, { page: String(page + 1) })}>Next →</Link>}
      </div>
    </main>
  )
}
