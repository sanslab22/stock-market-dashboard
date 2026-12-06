import { useMemo, useState } from 'react'
import {
  createOneMinuteChartSeries,
  type OneMinuteMarketRow,
} from '../data/marketData'
import { PerformanceChart } from './PerformanceChart'

interface OneMinuteMarketChartProps {
  rows: readonly OneMinuteMarketRow[]
}

export function OneMinuteMarketChart({ rows }: OneMinuteMarketChartProps) {
  const [hoveredTicker, setHoveredTicker] = useState<string | null>(null)
  const chartData = useMemo(() => createOneMinuteChartSeries(rows), [rows])
  const activeTickers = useMemo(
    () => (hoveredTicker ? new Set([hoveredTicker]) : new Set<string>()),
    [hoveredTicker],
  )

  return (
    <>
      <div className="legend minute-chart-legend" role="list" aria-label="Chart 3 ticker legend">
        {chartData.tickers.map((ticker) => (
          <span className="legend-item minute-chart-legend-item" key={ticker.symbol} role="listitem">
            <span
              className="legend-dot"
              style={{ backgroundColor: ticker.color }}
              aria-hidden="true"
            />
            <span>{ticker.symbol}</span>
          </span>
        ))}
      </div>
      <PerformanceChart
        data={chartData.points}
        activeTickers={activeTickers}
        pricesByTimestamp={chartData.pricesByTimestamp}
        tickers={chartData.tickers}
        timeframe="5m"
        timeDomain={chartData.timeDomain}
        timeTicks={chartData.timeTicks}
        nowTimestamp={chartData.latestTimestamp}
        changeLabel={chartData.changeLabel}
        onTickerHover={setHoveredTicker}
      />
    </>
  )
}
