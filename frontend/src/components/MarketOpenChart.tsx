import { useState } from 'react'
import type { createMarketOpenSeries } from '../data/marketData'
import { PerformanceChart } from './PerformanceChart'

type MarketOpenChartData = ReturnType<typeof createMarketOpenSeries>

interface MarketOpenChartProps {
  data: MarketOpenChartData
}

export function MarketOpenChart({ data }: MarketOpenChartProps) {
  const [selectedTickers, setSelectedTickers] = useState<Set<string>>(
    () => new Set(),
  )
  const [hoveredTicker, setHoveredTicker] = useState<string | null>(null)
  const activeTickers = new Set(selectedTickers)
  if (hoveredTicker) {
    activeTickers.add(hoveredTicker)
  }
  const latestPoint = data.points.at(-1)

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
    <>
      <div className="legend" role="group" aria-label="Select Chart 2 tickers">
        {data.tickers.map((ticker) => {
          const change = latestPoint?.[ticker.symbol]
          const selected = selectedTickers.has(ticker.symbol)
          const highlighted = activeTickers.has(ticker.symbol)
          const dimmed = activeTickers.size > 0 && !highlighted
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
              aria-label={`${ticker.symbol} ${changeLabel} change since open`}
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

      <PerformanceChart
        data={data.points}
        activeTickers={activeTickers}
        pricesByTimestamp={data.pricesByTimestamp}
        tickers={data.tickers}
        timeframe="5m"
        timeDomain={data.timeDomain}
        timeTicks={data.timeTicks}
        nowTimestamp={data.latestTimestamp}
        changeLabel={data.changeLabel}
        onTickerHover={setHoveredTicker}
      />
    </>
  )
}
