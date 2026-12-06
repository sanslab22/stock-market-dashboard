import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useEffect, useRef, useState } from 'react'
import type {
  ChartPoint,
  TickerDefinition,
  Timeframe,
} from '../data/marketData'

interface TooltipDatum {
  color?: string
  name?: string | number
  value?: number | string
}

interface NearestTooltipDatum extends TooltipDatum {
  distance: number
}

interface TooltipCoordinate {
  y: number
}

interface PriceTooltipProps {
  active?: boolean
  coordinate?: TooltipCoordinate
  label?: number | string
  payload?: TooltipDatum[]
  pricesByTimestamp: Map<number, Record<string, number>>
  changeLabel: string
  chartHeight: number
  valueDomain: [number, number]
  onTickerHover: (symbol: string | null) => void
}

interface PerformanceChartProps {
  activeTickers: ReadonlySet<string>
  data: ChartPoint[]
  nowTimestamp?: number
  pricesByTimestamp: Map<number, Record<string, number>>
  tickers: readonly TickerDefinition[]
  timeframe: Timeframe
  timeTicks: number[]
  timeDomain?: [number, number]
  changeLabel: string
  onTickerHover: (symbol: string | null) => void
}

function PriceTooltip({
  active,
  coordinate,
  label,
  payload,
  pricesByTimestamp,
  changeLabel,
  chartHeight,
  valueDomain,
  onTickerHover,
}: PriceTooltipProps) {
  const quote =
    active && label !== undefined && payload?.length && coordinate
      ? getNearestQuote(payload, coordinate.y, chartHeight, valueDomain)
      : undefined
  const hoveredTicker =
    quote && quote.distance <= 16 && quote.name !== undefined
      ? String(quote.name)
      : null

  useEffect(() => {
    onTickerHover(hoveredTicker)
  }, [hoveredTicker, onTickerHover])

  if (!quote || quote.name === undefined || quote.value === undefined) {
    return null
  }
  if (quote.distance > 16) {
    return null
  }

  const dateTime = new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(new Date(Number(label)))
  const prices = pricesByTimestamp.get(Number(label))
  const price = prices?.[String(quote.name)]

  return (
    <div className="chart-tooltip" role="status">
      <p className="tooltip-datetime">{dateTime}</p>
      <div className="tooltip-quote">
        <div className="tooltip-row">
          <span>Ticker:</span>
          <strong className="tooltip-ticker">
            <span
              className="tooltip-dot"
              style={{ backgroundColor: quote.color }}
              aria-hidden="true"
            />
            {quote.name}
          </strong>
        </div>
        <div className="tooltip-row">
          <span>Price:</span>
          <strong>{price === undefined ? '—' : `$${price.toFixed(2)}`}</strong>
        </div>
        <div className="tooltip-row">
          <span>{changeLabel}:</span>
          <strong
            className={
              Number(quote.value) < 0
                ? 'tooltip-change is-negative'
                : 'tooltip-change is-positive'
            }
          >
            {Number(quote.value) > 0 ? '+' : ''}
            {Number(quote.value).toFixed(2)}%
          </strong>
        </div>
      </div>
    </div>
  )
}

function getNearestQuote(
  payload: TooltipDatum[],
  cursorY: number,
  chartHeight: number,
  valueDomain: [number, number],
): NearestTooltipDatum | undefined {
  const [minValue, maxValue] = valueDomain
  const plotTop = 10
  const plotBottom = chartHeight - 34
  const valueRange = maxValue - minValue
  if (valueRange <= 0 || plotBottom <= plotTop) {
    return undefined
  }

  return payload.reduce<NearestTooltipDatum | undefined>((nearest, point) => {
    if (
      point.name === undefined ||
      typeof point.value !== 'number' ||
      !Number.isFinite(point.value)
    ) {
      return nearest
    }

    const pointY =
      plotTop +
      ((maxValue - point.value) / valueRange) * (plotBottom - plotTop)
    const distance = Math.abs(cursorY - pointY)
    if (!nearest || distance < nearest.distance) {
      return { ...point, distance }
    }
    return nearest
  }, undefined)
}

function formatTime(timestamp: number, timeframe?: Timeframe) {
  const date = new Date(timestamp)
  const formatted = new Intl.DateTimeFormat('en-US', {
    hour: 'numeric',
    minute: '2-digit',
  }).format(date)
  if (!timeframe) {
    return formatted
  }

  const compact = formatted.replace(/\s?(AM|PM)$/i, '')
  if (timeframe === '5m' && date.getSeconds() !== 0) {
    return `${compact}:${String(date.getSeconds()).padStart(2, '0')}`
  }
  return compact
}

function getPercentAxis(values: number[]) {
  const minValue = values.reduce(
    (minimum, value) => Math.min(minimum, value),
    0,
  )
  const maxValue = values.reduce(
    (maximum, value) => Math.max(maximum, value),
    0,
  )
  const range = maxValue - minValue
  if (range === 0) {
    return {
      domain: [-1, 1] as [number, number],
      ticks: [-1, -0.5, 0, 0.5, 1],
    }
  }

  const roughStep = range / 4
  const magnitude = 10 ** Math.floor(Math.log10(roughStep))
  const stepMultiplier = [1, 2, 5, 10].find(
    (multiplier) => multiplier * magnitude >= roughStep,
  )!
  const step = stepMultiplier * magnitude
  const min = Math.floor(minValue / step) * step
  const max = Math.ceil(maxValue / step) * step
  const tickCount = Math.round((max - min) / step)
  const ticks = Array.from({ length: tickCount + 1 }, (_, index) =>
    Number((min + index * step).toPrecision(10)),
  )

  if (!ticks.includes(0)) {
    ticks.push(0)
    ticks.sort((left, right) => left - right)
  }

  return { domain: [min, max] as [number, number], ticks }
}

export function PerformanceChart({
  activeTickers,
  data,
  nowTimestamp,
  pricesByTimestamp,
  tickers,
  timeframe,
  timeTicks,
  timeDomain,
  changeLabel,
  onTickerHover,
}: PerformanceChartProps) {
  const frameRef = useRef<HTMLDivElement>(null)
  const [chartHeight, setChartHeight] = useState(286)
  const values = data.flatMap((point) =>
    tickers.flatMap((ticker) => {
      const value = point[ticker.symbol]
      return value === undefined ? [] : [value]
    }),
  )
  const { domain: valueDomain, ticks: valueTicks } = getPercentAxis(values)

  useEffect(() => {
    const frame = frameRef.current
    if (!frame) {
      return
    }

    const observer = new ResizeObserver(([entry]) => {
      setChartHeight(entry.contentRect.height)
    })
    observer.observe(frame)
    return () => observer.disconnect()
  }, [])

  return (
    <div className="chart-frame" ref={frameRef}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart
          data={data}
          margin={{ top: 24, right: 12, bottom: 4, left: 0 }}
        >
          {nowTimestamp !== undefined &&
            data.length > 0 &&
            timeDomain !== undefined && (
              <ReferenceArea
                x1={nowTimestamp}
                x2={timeDomain[1]}
                fill="#2a3d5a"
                fillOpacity={0.28}
                label={{
                  value: 'Buffer +25%',
                  position: 'insideTopRight',
                  fill: '#829ab9',
                  fontSize: 10,
                }}
              />
            )}
          <CartesianGrid
            stroke="#16263b"
            strokeDasharray="0"
            vertical
            horizontal
          />
          <XAxis
            dataKey="timestamp"
            type="number"
            scale="time"
            domain={timeDomain ?? ['dataMin', 'dataMax']}
            allowDataOverflow={timeDomain !== undefined}
            ticks={timeTicks}
            interval={0}
            tickFormatter={(value: number) => formatTime(value, timeframe)}
            tick={{ fill: '#a8bbd4', fontSize: timeframe === '5m' ? 9 : 10 }}
            tickLine={false}
            axisLine={{ stroke: '#24364d' }}
          />
          <YAxis
            domain={valueDomain}
            ticks={valueTicks}
            interval={0}
            tickFormatter={(value: number) =>
              value === 0 ? '0%' : `${value.toFixed(1)}%`
            }
            tick={{ fill: '#a8bbd4', fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            width={54}
            label={{
              value: changeLabel,
              angle: -90,
              position: 'insideLeft',
              fill: '#b7c8df',
              fontSize: 11,
              dx: 8,
            }}
          />
          <Tooltip
            shared={false}
            content={
              <PriceTooltip
                pricesByTimestamp={pricesByTimestamp}
                changeLabel={changeLabel}
                chartHeight={chartHeight}
                valueDomain={valueDomain}
                onTickerHover={onTickerHover}
              />
            }
            cursor={{ stroke: '#d3e2f5', strokeDasharray: '4 4' }}
            wrapperStyle={{ outline: 'none' }}
          />
          {nowTimestamp !== undefined && data.length > 0 && (
            <ReferenceLine
              x={nowTimestamp}
              stroke="#8fc6ff"
              strokeDasharray="4 4"
              label={{
                value: `Now ${formatTime(nowTimestamp)}`,
                fill: '#a8d7ff',
                position: 'top',
                fontSize: 11,
              }}
            />
          )}
          {tickers.map((ticker) => {
            const isDimmed =
              activeTickers.size > 0 && !activeTickers.has(ticker.symbol)
            const stroke = isDimmed ? '#718096' : ticker.color

            return (
              <Line
                key={ticker.symbol}
                type="monotone"
                dataKey={ticker.symbol}
                name={ticker.symbol}
                stroke={stroke}
                strokeOpacity={isDimmed ? 0.38 : 1}
                strokeWidth={activeTickers.has(ticker.symbol) ? 3 : 2.5}
                dot={data.length === 1 ? { r: 3, fill: stroke } : false}
                activeDot={{
                  r: 5,
                  fill: stroke,
                  stroke: '#f4f8ff',
                  strokeWidth: 2,
                }}
                isAnimationActive={false}
              />
            )
          })}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
