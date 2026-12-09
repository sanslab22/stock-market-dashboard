import { lazy, Suspense, useEffect, useState } from 'react'
import useSWR from 'swr'
import { DashboardIcon } from './components/DashboardIcon'
import {
  createMarketOpenSeries,
  createOneMinuteChartSeries,
  type PriceSnapshotResponse,
} from './data/marketData'
import './App.css'

const INCLUDE_OUTSIDE_SESSION =
  import.meta.env.VITE_INCLUDE_OUTSIDE_SESSION === '1'
const USE_MOCK_DATA = import.meta.env.VITE_USE_MOCK_DATA === '1'
const DATA_PROVIDERS = [
  { id: 'yfinance', label: 'yfinance' },
  { id: 'alpaca', label: 'Alpaca' },
  { id: 'finnhub', label: 'Finnhub' },
  { id: 'robinhood', label: 'Robinhood' },
] as const
type DataProvider = (typeof DATA_PROVIDERS)[number]['id']
type PanelId = 'chart-2' | 'chart-3' | 'portfolio'
const PROVIDER_ENDPOINTS: Record<
  DataProvider,
  { marketOpen: string; oneMinute: string }
> = {
  yfinance: {
    marketOpen: '/api/yfinance/market-open',
    oneMinute: '/api/yfinance/one-minute',
  },
  alpaca: {
    marketOpen: '/api/alpaca/market-open',
    oneMinute: '/api/alpaca/one-minute',
  },
  finnhub: {
    marketOpen: '/api/finnhub/market-open',
    oneMinute: '/api/finnhub/one-minute',
  },
  robinhood: {
    marketOpen: '/api/robinhood/market-open',
    oneMinute: '/api/robinhood/one-minute',
  },
}

function isPriceSnapshotResponse(
  value: unknown,
): value is PriceSnapshotResponse {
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
        'name' in row &&
        typeof row.name === 'string' &&
        'dateTime' in row &&
        typeof row.dateTime === 'string' &&
        'open' in row &&
        typeof row.open === 'number' &&
        Number.isFinite(row.open),
    )
  )
}

function formatUpdatedTime(dateTime: string | undefined) {
  if (!dateTime) {
    return undefined
  }

  const timestamp = Date.parse(dateTime)
  return Number.isFinite(timestamp)
    ? new Intl.DateTimeFormat('en-US', {
        hour: 'numeric',
        minute: '2-digit',
        second: '2-digit',
      }).format(new Date(timestamp))
    : undefined
}

async function fetchPriceSnapshotData(
  url: string,
  chartLabel: string,
): Promise<PriceSnapshotResponse> {
  const response = await fetch(url)
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new Error(`${chartLabel} API returned invalid JSON (${response.status}).`)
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
      message || `${chartLabel} request failed (${response.status}).`,
    )
  }

  if (!isPriceSnapshotResponse(payload)) {
    throw new Error(`${chartLabel} API returned an unexpected response.`)
  }

  return payload
}

function getMockChartMessage({
  error,
  isLoading,
  hasRows,
  hasPoints,
}: {
  error: Error | undefined
  isLoading: boolean
  hasRows: boolean
  hasPoints: boolean
}) {
  if (error) {
    return `Mock data unavailable: ${error.message}`
  }
  if (isLoading) {
    return 'Starting generated mock data...'
  }
  if (hasPoints) {
    return 'Displaying generated mock market data for testing.'
  }
  if (hasRows) {
    return 'Mock data is available, but this chart only plots regular-session samples (9:30 AM–4:00 PM ET). Use --include-outside-session to show out-of-session samples.'
  }
  return 'Waiting for generated mock data...'
}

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
  const [maximizedPanel, setMaximizedPanel] = useState<PanelId | null>(null)
  const [dataProvider, setDataProvider] = useState<DataProvider>('yfinance')
  const {
    data: marketOpenSourceData,
    error: marketOpenError,
    isLoading: isMarketOpenLoading,
  } = useSWR<PriceSnapshotResponse>(
    PROVIDER_ENDPOINTS[dataProvider].marketOpen,
    (url: string) => fetchPriceSnapshotData(url, 'Market-open market data'),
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
  } = useSWR<PriceSnapshotResponse>(
    PROVIDER_ENDPOINTS[dataProvider].oneMinute,
    (url: string) => fetchPriceSnapshotData(url, 'One-minute market data'),
    {
      refreshInterval: 2000,
      dedupingInterval: 2000,
      errorRetryInterval: 5000,
    },
  )
  const marketOpenData = createMarketOpenSeries(
    marketOpenSourceData?.rows ?? [],
    INCLUDE_OUTSIDE_SESSION,
  )
  const oneMinuteChartData = createOneMinuteChartSeries(
    oneMinuteData?.rows ?? [],
    INCLUDE_OUTSIDE_SESSION,
  )
  const hasChartDataError = Boolean(marketOpenError || oneMinuteError)
  const marketOpenUpdatedTime = formatUpdatedTime(
    marketOpenSourceData?.rows.at(-1)?.dateTime,
  )
  const oneMinuteUpdatedTime = formatUpdatedTime(
    oneMinuteData?.rows.at(-1)?.dateTime,
  )
  const activeProviderLabel =
    DATA_PROVIDERS.find((provider) => provider.id === dataProvider)?.label ??
    'Yahoo Finance'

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

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-mark" aria-hidden="true">
          <DashboardIcon name="bars" size={30} />
        </div>
        <h1>Market Dashboard</h1>
        <span
          className={`demo-badge${hasChartDataError && !USE_MOCK_DATA ? ' has-error' : ''}`}
        >
          {USE_MOCK_DATA
            ? 'MOCK DATA'
            : hasChartDataError
            ? 'DATA ERROR'
            : dataProvider === 'yfinance'
              ? 'LIVE yfinance'
              : `LIVE ${dataProvider.toUpperCase()}`}
        </span>
      </header>

      <main className="dashboard">
        <section className="data-source-section" aria-label="Market charts">
          <div className="provider-tabs" role="group" aria-label="Chart data source">
            {DATA_PROVIDERS.map((provider) => (
              <button
                type="button"
                key={provider.id}
                className={
                  dataProvider === provider.id
                    ? 'provider-tab is-active'
                    : 'provider-tab'
                }
                aria-pressed={dataProvider === provider.id}
                onClick={() => {
                  setDataProvider(provider.id)
                  setMaximizedPanel(null)
                }}
              >
                {provider.label}
              </button>
            ))}
          </div>

          <div className="top-grid" aria-label={`${activeProviderLabel} charts`}>
          {/* <article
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
          </article> */}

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
              {marketOpenUpdatedTime && (
                <span className="updated-time">
                  Updated {marketOpenUpdatedTime}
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

            {USE_MOCK_DATA ? (
              <p
                className={`data-message${marketOpenError ? ' data-error' : ''}`}
                role={marketOpenError ? 'alert' : 'status'}
              >
                {getMockChartMessage({
                  error: marketOpenError,
                  isLoading: isMarketOpenLoading,
                  hasRows: Boolean(marketOpenSourceData?.rows.length),
                  hasPoints: marketOpenData.points.length > 0,
                })}
              </p>
            ) : marketOpenError ? (
              <p className="data-message data-error" role="alert">
                Live data unavailable: {marketOpenError.message}
              </p>
            ) : marketOpenData.points.length === 0 ? (
              <p className="data-message" role="status">
                {isMarketOpenLoading
                  ? 'Connecting to the local market data API...'
                  : marketOpenSourceData?.rows.length
                    ? 'CSV data is updating, but this chart only plots regular-session samples (9:30 AM–4:00 PM ET).'
                    : 'Waiting for market open data...'}
              </p>
            ) : INCLUDE_OUTSIDE_SESSION &&
              marketOpenData.changeLabel === 'Since First Snapshot %' ? (
              <p className="data-message" role="status">
                Outside regular hours: change is measured from the first
                available snapshot, not market open.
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
              {oneMinuteUpdatedTime && (
                <span className="updated-time">
                  Updated {oneMinuteUpdatedTime}
                </span>
              )}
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
              <OneMinuteMarketChart data={oneMinuteChartData} />
            </Suspense>

            {USE_MOCK_DATA ? (
              <p
                className={`data-message${oneMinuteError ? ' data-error' : ''}`}
                role={oneMinuteError ? 'alert' : 'status'}
              >
                {getMockChartMessage({
                  error: oneMinuteError,
                  isLoading: isOneMinuteLoading,
                  hasRows: Boolean(oneMinuteData?.rows.length),
                  hasPoints: oneMinuteChartData.points.length > 0,
                })}
              </p>
            ) : oneMinuteError ? (
              <p className="data-message data-error" role="alert">
                One-minute data unavailable: {oneMinuteError.message}
              </p>
            ) : isOneMinuteLoading || oneMinuteChartData.points.length === 0 ? (
              <p className="data-message" role="status">
                {isOneMinuteLoading
                  ? 'Connecting to the one-minute market data API...'
                  : oneMinuteData?.rows.length
                    ? 'CSV data is updating, but this chart only plots regular-session samples (9:30 AM–4:00 PM ET).'
                    : 'Waiting for one-minute data...'}
              </p>
            ) : INCLUDE_OUTSIDE_SESSION &&
              oneMinuteChartData.changeLabel === 'Since First Snapshot %' ? (
              <p className="data-message" role="status">
                Outside regular hours: change is measured from the first
                available snapshot, not market open.
              </p>
            ) : null}
          </article>
          </div>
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
