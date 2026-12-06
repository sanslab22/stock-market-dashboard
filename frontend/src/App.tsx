import { lazy, Suspense, useEffect, useState } from 'react'
import useSWR from 'swr'
import { DashboardIcon } from './components/DashboardIcon'
import {
  createChartSeries,
  createMarketOpenSeries,
  TIMEFRAMES,
  type MarketDataResponse,
  type OneMinuteMarketDataResponse,
  type Timeframe,
} from './data/marketData'
import './App.css'

const MARKET_DATA_URL = '/api/fastest-upward-movers'
const ONE_MINUTE_MARKET_DATA_URL = '/api/one-minute-market-data'
type PanelId = 'performance' | 'chart-2' | 'chart-3' | 'portfolio'

function isMarketDataResponse(value: unknown): value is MarketDataResponse {
  if (
    typeof value !== 'object' ||
    value === null ||
    !('currentTime' in value) ||
    typeof value.currentTime !== 'number' ||
    !('rows' in value) ||
    !Array.isArray(value.rows)
  ) {
    return false
  }

  return value.rows.every(
    (row) =>
      typeof row === 'object' &&
      row !== null &&
      'symbol' in row &&
      typeof row.symbol === 'string' &&
      'price' in row &&
      typeof row.price === 'number' &&
      'change5m' in row &&
      typeof row.change5m === 'number' &&
      'change15m' in row &&
      typeof row.change15m === 'number' &&
      'change30m' in row &&
      typeof row.change30m === 'number' &&
      'change60m' in row &&
      typeof row.change60m === 'number' &&
      'dateTime' in row &&
      typeof row.dateTime === 'string',
  )
}

function isOneMinuteMarketDataResponse(
  value: unknown,
): value is OneMinuteMarketDataResponse {
  return (
    typeof value === 'object' &&
    value !== null &&
    'rows' in value &&
    Array.isArray(value.rows) &&
    value.rows.every(
      (row) =>
        typeof row === 'object' &&
        row !== null &&
        'symbol' in row &&
        typeof row.symbol === 'string' &&
        'dateTime' in row &&
        typeof row.dateTime === 'string' &&
        'open' in row &&
        typeof row.open === 'number' &&
        Number.isFinite(row.open) &&
        'close' in row &&
        typeof row.close === 'number' &&
        Number.isFinite(row.close),
    )
  )
}

async function fetchMarketData(url: string): Promise<MarketDataResponse> {
  const response = await fetch(url)
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new Error(`Market data API returned invalid JSON (${response.status}).`)
  }

  if (!response.ok) {
    const message =
      typeof payload === 'object' &&
      payload !== null &&
      'error' in payload &&
      typeof payload.error === 'string'
        ? payload.error
        : response.statusText
    throw new Error(message || `Market data request failed (${response.status}).`)
  }

  if (!isMarketDataResponse(payload)) {
    throw new Error('Market data API returned an unexpected response.')
  }

  return payload
}

async function fetchOneMinuteMarketData(
  url: string,
): Promise<OneMinuteMarketDataResponse> {
  const response = await fetch(url)
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new Error(
      `One-minute market data API returned invalid JSON (${response.status}).`,
    )
  }

  if (!response.ok) {
    const message =
      typeof payload === 'object' &&
      payload !== null &&
      'error' in payload &&
      typeof payload.error === 'string'
        ? payload.error
        : response.statusText
    throw new Error(
      message || `One-minute market data request failed (${response.status}).`,
    )
  }

  if (!isOneMinuteMarketDataResponse(payload)) {
    throw new Error('One-minute market data API returned an unexpected response.')
  }

  return payload
}

const PerformanceChart = lazy(() =>
  import('./components/PerformanceChart').then((module) => ({
    default: module.PerformanceChart,
  })),
)
const MarketOpenChart = lazy(() =>
  import('./components/MarketOpenChart').then((module) => ({
    default: module.MarketOpenChart,
  })),
)
const OneMinuteMarketChart = lazy(() =>
  import('./components/OneMinuteMarketChart').then((module) => ({
    default: module.OneMinuteMarketChart,
  })),
)

function App() {
  const [timeframe, setTimeframe] = useState<Timeframe>('15m')
  const [maximizedPanel, setMaximizedPanel] = useState<PanelId | null>(null)
  const [selectedTickers, setSelectedTickers] = useState<Set<string>>(
    () => new Set(),
  )
  const [hoveredTicker, setHoveredTicker] = useState<string | null>(null)
  const { data, error, isLoading } = useSWR<MarketDataResponse>(
    MARKET_DATA_URL,
    fetchMarketData,
    {
      refreshInterval: 2000,
      dedupingInterval: 2000,
      errorRetryInterval: 5000,
    },
  )
  const {
    data: oneMinuteData,
    error: oneMinuteError,
    isLoading: isOneMinuteLoading,
  } = useSWR<OneMinuteMarketDataResponse>(
    ONE_MINUTE_MARKET_DATA_URL,
    fetchOneMinuteMarketData,
    {
      refreshInterval: 2000,
      dedupingInterval: 2000,
      errorRetryInterval: 5000,
    },
  )
  const now = data?.currentTime ?? 0
  const chartData = createChartSeries(data?.rows ?? [], timeframe, now)
  const marketOpenData = createMarketOpenSeries(data?.rows ?? [])
  const emphasizedTickers = new Set(selectedTickers)
  if (hoveredTicker) {
    emphasizedTickers.add(hoveredTicker)
  }
  const latestPoint = chartData.points.at(-1)

  useEffect(() => {
    if (!maximizedPanel) {
      return
    }

    const panel = document.querySelector<HTMLElement>(
      '[data-maximized="true"]',
    )
    const previousFocus =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null
    const focusableSelector =
      'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    const focusable = panel?.querySelectorAll<HTMLElement>(focusableSelector)
    const closeButton = panel?.querySelector<HTMLElement>('.icon-button')
    const previousOverflow = document.body.style.overflow

    document.body.style.overflow = 'hidden'
    closeButton?.focus()

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setMaximizedPanel(null)
        return
      }

      if (event.key !== 'Tab' || !focusable?.length) {
        return
      }

      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('keydown', handleKeyDown)
      document.body.style.overflow = previousOverflow
      previousFocus?.focus()
    }
  }, [maximizedPanel])

  function togglePanel(panel: PanelId) {
    setMaximizedPanel((current) => (current === panel ? null : panel))
  }

  function toggleTicker(symbol: string) {
    setSelectedTickers((current) => {
      const next = new Set(current)
      if (next.has(symbol)) {
        next.delete(symbol)
      } else {
        next.add(symbol)
      }
      return next
    })
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-mark" aria-hidden="true">
          <DashboardIcon name="bars" size={30} />
        </div>
        <h1>Market Dashboard</h1>
        <span className={`demo-badge${error ? ' has-error' : ''}`}>
          {error ? 'DATA ERROR' : 'LIVE CSV'}
        </span>
      </header>

      <main className="dashboard">
        <section className="top-grid" aria-label="Market charts">
          <article
            className={`panel performance-panel${maximizedPanel === 'performance' ? ' is-maximized' : ''}`}
            data-maximized={maximizedPanel === 'performance' ? 'true' : undefined}
            role={maximizedPanel === 'performance' ? 'dialog' : undefined}
            aria-modal={maximizedPanel === 'performance' || undefined}
            aria-labelledby="ticker-performance-heading"
            tabIndex={maximizedPanel === 'performance' ? -1 : undefined}
          >
            <header className="panel-header">
              <div className="panel-title">
                <DashboardIcon name="trend" size={23} />
                <h2 id="ticker-performance-heading">Ticker Performance</h2>
              </div>
              {chartData.latestTimestamp !== undefined && (
                <span className="updated-time">
                  Updated{' '}
                  {new Intl.DateTimeFormat('en-US', {
                    hour: 'numeric',
                    minute: '2-digit',
                    second: '2-digit',
                  }).format(new Date(chartData.latestTimestamp))}
                </span>
              )}
              <ExpandMark
                label="Ticker Performance"
                expanded={maximizedPanel === 'performance'}
                onClick={() => togglePanel('performance')}
              />
            </header>

            <div className="legend" role="group" aria-label="Select tickers">
              {chartData.tickers.map((ticker) => {
                const change = latestPoint?.[ticker.symbol]
                const selected = selectedTickers.has(ticker.symbol)
                const highlighted = emphasizedTickers.has(ticker.symbol)
                const dimmed =
                  emphasizedTickers.size > 0 && !highlighted
                const changeLabel =
                  change === undefined
                    ? ''
                    : `${change > 0 ? '+' : ''}${change.toFixed(2)}%`

                return (
                  <button
                    type="button"
                    className={[
                      'legend-item',
                      selected ? 'is-selected' : '',
                      highlighted ? 'is-highlighted' : '',
                      dimmed ? 'is-dimmed' : '',
                    ]
                      .filter(Boolean)
                      .join(' ')}
                    key={ticker.symbol}
                    aria-label={`${ticker.symbol} ${changeLabel} change`}
                    aria-pressed={selected}
                    onClick={() => toggleTicker(ticker.symbol)}
                    onMouseEnter={() => setHoveredTicker(ticker.symbol)}
                    onMouseLeave={() =>
                      setHoveredTicker((current) =>
                        current === ticker.symbol ? null : current,
                      )
                    }
                  >
                    <span
                      className="legend-dot"
                      style={{ backgroundColor: ticker.color }}
                      aria-hidden="true"
                    />
                    <span>{ticker.symbol}</span>
                    {change !== undefined && (
                      <span
                        className={`legend-change${change < 0 ? ' is-negative' : ''}`}
                        style={change >= 0 ? { color: ticker.color } : undefined}
                      >
                        {changeLabel}
                      </span>
                    )}
                  </button>
                )
              })}
            </div>

            <Suspense
              fallback={
                <div className="chart-frame chart-loading" aria-label="Loading chart">
                  Loading chart...
                </div>
              }
            >
              <PerformanceChart
                data={chartData.points}
                activeTickers={emphasizedTickers}
                pricesByTimestamp={chartData.pricesByTimestamp}
                tickers={chartData.tickers}
                timeframe={timeframe}
                timeDomain={chartData.timeDomain}
                timeTicks={chartData.timeTicks}
                nowTimestamp={data?.currentTime}
                changeLabel={chartData.changeLabel}
                onTickerHover={setHoveredTicker}
              />
            </Suspense>

            {error ? (
              <p className="data-message data-error" role="alert">
                Live data unavailable: {error.message}
              </p>
            ) : chartData.points.length === 0 ? (
              <p className="data-message" role="status">
                {isLoading
                  ? 'Connecting to the local market data API...'
                  : 'Waiting for CSV data...'}
              </p>
            ) : null}

            <div className="timeframe-control" aria-label="Chart timeframe">
              {TIMEFRAMES.map((option) => (
                <button
                  type="button"
                  key={option.value}
                  className={
                    timeframe === option.value
                      ? 'timeframe-button is-active'
                      : 'timeframe-button'
                  }
                  aria-pressed={timeframe === option.value}
                  onClick={() => setTimeframe(option.value)}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </article>

          <article
            className={`panel market-open-panel${maximizedPanel === 'chart-2' ? ' is-maximized' : ''}`}
            data-maximized={maximizedPanel === 'chart-2' ? 'true' : undefined}
            role={maximizedPanel === 'chart-2' ? 'dialog' : undefined}
            aria-modal={maximizedPanel === 'chart-2' || undefined}
            aria-labelledby="market-open-heading"
            tabIndex={maximizedPanel === 'chart-2' ? -1 : undefined}
          >
            <header className="panel-header">
              <div className="panel-title">
                <DashboardIcon name="trend" size={23} />
                <h2 id="market-open-heading">Change Since Market Open</h2>
              </div>
              {marketOpenData.latestTimestamp !== undefined && (
                <span className="updated-time">
                  Updated{' '}
                  {new Intl.DateTimeFormat('en-US', {
                    hour: 'numeric',
                    minute: '2-digit',
                    second: '2-digit',
                  }).format(new Date(marketOpenData.latestTimestamp))}
                </span>
              )}
              <ExpandMark
                label="Change Since Market Open"
                expanded={maximizedPanel === 'chart-2'}
                onClick={() => togglePanel('chart-2')}
              />
            </header>

            <Suspense
              fallback={
                <div
                  className="chart-frame chart-loading"
                  aria-label="Loading chart"
                >
                  Loading chart...
                </div>
              }
            >
              <MarketOpenChart data={marketOpenData} />
            </Suspense>

            {error ? (
              <p className="data-message data-error" role="alert">
                Live data unavailable: {error.message}
              </p>
            ) : marketOpenData.points.length === 0 ? (
              <p className="data-message" role="status">
                {isLoading
                  ? 'Connecting to the local market data API...'
                  : 'Waiting for market open data...'}
              </p>
            ) : null}
          </article>
          <article
            className={`panel minute-chart-panel${maximizedPanel === 'chart-3' ? ' is-maximized' : ''}`}
            data-maximized={maximizedPanel === 'chart-3' ? 'true' : undefined}
            role={maximizedPanel === 'chart-3' ? 'dialog' : undefined}
            aria-modal={maximizedPanel === 'chart-3' || undefined}
            aria-labelledby="one-minute-heading"
            tabIndex={maximizedPanel === 'chart-3' ? -1 : undefined}
          >
            <header className="panel-header">
              <div className="panel-title">
                <DashboardIcon name="trend" size={23} />
                <h2 id="one-minute-heading">1-Minute Change Since Open</h2>
              </div>
              <ExpandMark
                label="1-Minute Change Since Open"
                expanded={maximizedPanel === 'chart-3'}
                onClick={() => togglePanel('chart-3')}
              />
            </header>

            <Suspense
              fallback={
                <div
                  className="chart-frame chart-loading"
                  aria-label="Loading chart"
                >
                  Loading chart...
                </div>
              }
            >
              <OneMinuteMarketChart rows={oneMinuteData?.rows ?? []} />
            </Suspense>

            {oneMinuteError ? (
              <p className="data-message data-error" role="alert">
                One-minute data unavailable: {oneMinuteError.message}
              </p>
            ) : isOneMinuteLoading || oneMinuteData?.rows.length === 0 ? (
              <p className="data-message" role="status">
                {isOneMinuteLoading
                  ? 'Connecting to the one-minute market data API...'
                  : 'Waiting for one-minute data...'}
              </p>
            ) : null}
          </article>
        </section>

        <section
          className={`panel portfolio-panel${maximizedPanel === 'portfolio' ? ' is-maximized' : ''}`}
          data-maximized={maximizedPanel === 'portfolio' ? 'true' : undefined}
          role={maximizedPanel === 'portfolio' ? 'dialog' : undefined}
          aria-modal={maximizedPanel === 'portfolio' || undefined}
          aria-labelledby="portfolio-heading"
          tabIndex={maximizedPanel === 'portfolio' ? -1 : undefined}
        >
          <header className="panel-header">
            <div className="panel-title">
              <DashboardIcon name="pie" size={23} />
              <h2 id="portfolio-heading">My Portfolio</h2>
            </div>
            <ExpandMark
              label="My Portfolio"
              expanded={maximizedPanel === 'portfolio'}
              onClick={() => togglePanel('portfolio')}
            />
          </header>
          <div className="portfolio-placeholder">Coming Soon</div>
        </section>
      </main>
      {maximizedPanel && (
        <button
          type="button"
          className="panel-backdrop"
          aria-label="Close maximized panel"
          onClick={() => setMaximizedPanel(null)}
        />
      )}
    </div>
  )
}

function ExpandMark({
  label,
  expanded,
  onClick,
}: {
  label: string
  expanded: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={`${expanded ? 'Restore' : 'Maximize'} ${label}`}
      aria-pressed={expanded}
      onClick={onClick}
    >
      <DashboardIcon name={expanded ? 'close' : 'expand'} size={19} />
    </button>
  )
}

export default App
