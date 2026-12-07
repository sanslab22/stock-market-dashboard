import { useState } from 'react'
import { createOneMinuteChartSeries } from '../data/marketData'
import { PerformanceChart } from './PerformanceChart'

type OneMinuteChartData = ReturnType<typeof createOneMinuteChartSeries>

interface OneMinuteMarketChartProps {
  data: OneMinuteChartData
}

export function OneMinuteMarketChart({ data }: OneMinuteMarketChartProps) {
  const [hoveredTicker, setHoveredTicker] = useState<string | null>(null)
  const chartData = data
  const activeTickers = hoveredTicker
    ? new Set([hoveredTicker])
    : new Set<string>()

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
