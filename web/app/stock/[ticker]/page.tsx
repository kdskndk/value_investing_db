import Link from 'next/link'
import { notFound } from 'next/navigation'
import { createClient } from '@/lib/supabase/server'
import { pct, num, big, verdictClass } from '@/lib/format'

export const dynamic = 'force-dynamic'

type Row = Record<string, string | number | null>

export default async function Stock({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = await params
  const supabase = await createClient()
  const { data } = await supabase.from('stock_screen').select('*').eq('ticker', decodeURIComponent(ticker)).maybeSingle()
  if (!data) notFound()
  const r = data as Row
  const n = (k: string) => (r[k] == null ? null : Number(r[k]))
  const list = (k: string) => String(r[k] ?? '').split(';').map((s) => s.trim()).filter(Boolean)

  const section = (title: string, items: [string, string][]) => (
    <section className="card">
      <h2>{title}</h2>
      <dl>{items.map(([k, v]) => [<dt key={`${k}t`}>{k}</dt>, <dd key={`${k}d`}>{v}</dd>])}</dl>
    </section>
  )

  return (
    <main>
      <p><Link href="/">← Back to list</Link></p>
      <header className="top">
        <h1>
          {r.ticker} · {r.name}{' '}
          <span className={`verdict ${verdictClass(r.verdict as string)}`}>{r.verdict}</span>
        </h1>
        <span className="muted">{[r.country, r.sector, r.industry].filter(Boolean).join(' · ')}</span>
      </header>

      <div className="grid">
        {section('Price (Ch. 14)', [
          ['Price', `${num(n('price'))} ${r.currency ?? ''}`],
          ['Limit price', num(n('limit_price'))],
          ['Limit price (cash subtracted)', num(n('limit_price_cash_subtracted'))],
          ['Price / limit', num(n('price_to_limit'))],
          ['MCAP / FCF', num(n('mcap_fcf'), 1)],
          ['EV / OI (no cash subtracted)', num(n('ev_oi_high'), 1)],
          ['EV / OI (cash subtracted)', num(n('ev_oi_low'), 1)],
          ['MCAP / BV', num(n('mcap_bv'), 1)],
          ['MCAP / TBV', num(n('mcap_tbv'), 1)],
          ['MCAP / FCF backvalued', num(n('mcap_fcf_backvalued'), 1)],
          ['EV / OI backvalued', num(n('ev_oi_backvalued_high'), 1)],
          ['Market cap', `${big(n('market_cap_reporting_ccy'))} ${r.reporting_currency ?? ''}`],
        ])}
        {section('Returns (Ch. 11)', [
          ['ROCE, worst of 4', pct(n('roce_worst'))],
          ['  begin, with cash', pct(n('roce_begin_with_cash'))],
          ['  begin, without cash', pct(n('roce_begin_without_cash'))],
          ['  end, with cash', pct(n('roce_end_with_cash'))],
          ['  end, without cash', pct(n('roce_end_without_cash'))],
          ['FCFROCE, worst of 4', pct(n('fcfroce_worst'))],
          ['  begin, with cash', pct(n('fcfroce_begin_with_cash'))],
          ['  begin, without cash', pct(n('fcfroce_begin_without_cash'))],
          ['  end, with cash', pct(n('fcfroce_end_with_cash'))],
          ['  end, without cash', pct(n('fcfroce_end_without_cash'))],
        ])}
        {section('Growth and balance sheet', [
          ['ΔOI / FDS', pct(n('d_oi_fds'))],
          ['ΔFCF / FDS', pct(n('d_fcf_fds'))],
          ['ΔBV / FDS', pct(n('d_bv_fds'))],
          ['ΔTBV / FDS', pct(n('d_tbv_fds'))],
          ['Liabilities / equity', num(n('liabilities_to_equity'), 2)],
          ['Insider ownership', pct(n('insider_ownership'))],
          ['Fiscal years', String(r.fiscal_years ?? '–')],
          ['Balance sheet date', String(r.balance_sheet_date ?? '–')],
        ])}
        <section className="card">
          <h2>Checks</h2>
          {list('failed_checks').length > 0 && (<><p className="muted">Failed</p><ul className="checks">{list('failed_checks').map((c) => <li key={c}>{c}</li>)}</ul></>)}
          {list('unknown_checks').length > 0 && (<><p className="muted">Could not check</p><ul className="checks">{list('unknown_checks').map((c) => <li key={c}>{c}</li>)}</ul></>)}
          {list('flags').length > 0 && (<><p className="muted">Flags</p><ul className="checks">{list('flags').map((c) => <li key={c}>{c}</li>)}</ul></>)}
          {!list('failed_checks').length && !list('unknown_checks').length && !list('flags').length && <p className="muted">All checks passed, no flags.</p>}
        </section>
      </div>
      <p className="muted">A BUY CANDIDATE has only passed the numbers. The book's qualitative checks are still yours to do.</p>
    </main>
  )
}
