export type Timeframe = '5m' | '15m' | '30m' | '1h'

export interface TickerDefinition {
  symbol: string
  color: string
}

export interface MarketDataRow {
  symbol: string
  price: number
  change5m: number
  change15m: number
  change30m: number
  change60m: number
  dateTime: string
}

export interface MarketDataResponse {
  currentTime: number
  rows: MarketDataRow[]
}

export interface OneMinuteMarketRow {
  symbol: string
  dateTime: string
  open: number
  close: number
}

export interface OneMinuteMarketDataResponse {
  rows: OneMinuteMarketRow[]
}

export interface ChartPoint {
  timestamp: number
  [symbol: string]: number
}

type ChangeKey = 'change5m' | 'change15m' | 'change30m' | 'change60m'

export const TIMEFRAMES = [
  {
    value: '5m',
    label: '5m',
    minutes: 5,
    changeKey: 'change5m',
    axisLabel: '5 Min %',
    tickIntervalMs: 30_000,
  },
  {
    value: '15m',
    label: '15m',
    minutes: 15,
    changeKey: 'change15m',
    axisLabel: '15 Min %',
    tickIntervalMs: 60_000,
  },
  {
    value: '30m',
    label: '30m',
    minutes: 30,
    changeKey: 'change30m',
    axisLabel: '30 Min %',
    tickIntervalMs: 5 * 60_000,
  },
  {
    value: '1h',
    label: '1h',
    minutes: 60,
    changeKey: 'change60m',
    axisLabel: '60 Min %',
    tickIntervalMs: 10 * 60_000,
  },
] as const satisfies readonly {
  value: Timeframe
  label: string
  minutes: number
  changeKey: ChangeKey
  axisLabel: string
  tickIntervalMs: number
}[]

const TICKER_COLORS = [
  '#138bff',
  '#00d47b',
  '#ff8b16',
  '#f12692',
  '#b58aff',
  '#f2d14b',
  '#29c5d8',
  '#ff625c',
  '#8bd450',
  '#ef8dce',
  '#829eff',
  '#d5a35b',
  '#5dd6a7',
  '#e77bff',
]

const MARKET_OPEN_HOUR = 9
const MARKET_OPEN_MINUTE = 30
const MARKET_CLOSE_HOUR = 16
const MINIMUM_MARKET_OPEN_WINDOW_MS = 5 * 60_000
const MARKET_SESSION_DURATION_MS = 6.5 * 60 * 60_000

function normalizeDateTime(dateTime: string) {
  return dateTime.replace(' ', 'T').replace(/\.(\d{3})\d+$/, '.$1')
}

function parseTimestamp(dateTime: string) {
  return Date.parse(normalizeDateTime(dateTime))
}

function getSessionTimestamp(dateTime: string, hour: number) {
  const normalizedDateTime = normalizeDateTime(dateTime)
  const date = normalizedDateTime.slice(0, 10)
  const timezone = normalizedDateTime.match(/(?:Z|[+-]\d{2}:\d{2})$/)?.[0] ?? ''
  const minute =
    hour === MARKET_OPEN_HOUR
      ? String(MARKET_OPEN_MINUTE).padStart(2, '0')
      : '00'
  return Date.parse(
    `${date}T${String(hour).padStart(2, '0')}:${minute}:00${timezone}`,
  )
}

function createTimeTicks(start: number, end: number, interval: number) {
  const ticks: number[] = []
  for (let tick = start; tick <= end; tick += interval) {
    ticks.push(tick)
  }
  return ticks
}

function createEmptySeries(changeLabel: string) {
  return {
    points: [] as ChartPoint[],
    pricesByTimestamp: new Map<number, Record<string, number>>(),
    tickers: [] as TickerDefinition[],
    latestTimestamp: undefined,
    timeDomain: undefined,
    timeTicks: [] as number[],
    changeLabel,
  }
}

function createTickers(symbols: string[]) {
  return symbols.map((symbol, index) => ({
    symbol,
    color: TICKER_COLORS[index % TICKER_COLORS.length],
  }))
}

export function createChartSeries(
  rows: readonly MarketDataRow[],
  timeframe: Timeframe,
  now: number,
) {
  const timeframeOption = TIMEFRAMES.find(
    (option) => option.value === timeframe,
  )!
  const parsedRows = rows.flatMap((row) => {
    const timestamp = parseTimestamp(row.dateTime)
    if (
      !Number.isFinite(timestamp) ||
      !Number.isFinite(row.price) ||
      !Number.isFinite(row[timeframeOption.changeKey])
    ) {
      return []
    }
    return [{ ...row, timestamp }]
  })

  if (parsedRows.length === 0) {
    return createEmptySeries(timeframeOption.axisLabel)
  }

  const latestSourceTimestamp = parsedRows.reduce(
    (latest, row) => Math.max(latest, row.timestamp),
    Number.NEGATIVE_INFINITY,
  )
  const timestampOffset = now - latestSourceTimestamp
  const alignedRows = parsedRows.map((row) => ({
    ...row,
    timestamp: row.timestamp + timestampOffset,
  }))
  const latestTimestamp = now
  const durationMs = timeframeOption.minutes * 60_000
  const relevantRows = alignedRows.filter(
    (row) => row.timestamp >= latestTimestamp - durationMs,
  )
  if (relevantRows.length === 0) {
    return createEmptySeries(timeframeOption.axisLabel)
  }

  const symbols = [...new Set(relevantRows.map((row) => row.symbol))].sort()
  const pointsByTimestamp = new Map<number, ChartPoint>()
  const pricesByTimestamp = new Map<number, Record<string, number>>()

  for (const row of relevantRows) {
    let point = pointsByTimestamp.get(row.timestamp)
    if (!point) {
      point = { timestamp: row.timestamp }
      pointsByTimestamp.set(row.timestamp, point)
    }
    point[row.symbol] = row[timeframeOption.changeKey]

    let prices = pricesByTimestamp.get(row.timestamp)
    if (!prices) {
      prices = {}
      pricesByTimestamp.set(row.timestamp, prices)
    }
    prices[row.symbol] = row.price
  }

  const firstAvailableTimestamp = relevantRows.reduce(
    (earliest, row) => Math.min(earliest, row.timestamp),
    Number.POSITIVE_INFINITY,
  )
  const timeDomain: [number, number] = [
    firstAvailableTimestamp,
    firstAvailableTimestamp + durationMs * 1.25,
  ]
  const timeTicks = createTimeTicks(
    Math.ceil(timeDomain[0] / timeframeOption.tickIntervalMs) *
      timeframeOption.tickIntervalMs,
    timeDomain[1],
    timeframeOption.tickIntervalMs,
  )

  return {
    points: [...pointsByTimestamp.values()].sort(
      (left, right) => left.timestamp - right.timestamp,
    ),
    pricesByTimestamp,
    tickers: createTickers(symbols),
    latestTimestamp,
    timeDomain,
    timeTicks,
    changeLabel: timeframeOption.axisLabel,
  }
}

export function createMarketOpenSeries(rows: readonly MarketDataRow[]) {
  const parsedRows = rows.flatMap((row) => {
    const timestamp = parseTimestamp(row.dateTime)
    if (
      !Number.isFinite(timestamp) ||
      !Number.isFinite(row.price) ||
      row.price <= 0
    ) {
      return []
    }
    return [{ ...row, timestamp }]
  })

  if (parsedRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  const latestSourceTimestamp = parsedRows.reduce(
    (latest, row) => Math.max(latest, row.timestamp),
    Number.NEGATIVE_INFINITY,
  )
  const latestSourceDate = new Date(latestSourceTimestamp)
  const sessionStart = new Date(
    latestSourceDate.getFullYear(),
    latestSourceDate.getMonth(),
    latestSourceDate.getDate(),
    MARKET_OPEN_HOUR,
    MARKET_OPEN_MINUTE,
  ).getTime()
  const sessionClose = new Date(
    latestSourceDate.getFullYear(),
    latestSourceDate.getMonth(),
    latestSourceDate.getDate(),
    MARKET_CLOSE_HOUR,
  ).getTime()
  const sessionRows = parsedRows
    .filter((row) => row.timestamp >= sessionStart && row.timestamp <= sessionClose)
    .sort((left, right) => left.timestamp - right.timestamp)
  if (sessionRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  const openingPrices = new Map<string, number>()
  for (const row of sessionRows) {
    if (!openingPrices.has(row.symbol)) {
      openingPrices.set(row.symbol, row.price)
    }
  }

  const pointsByTimestamp = new Map<number, ChartPoint>()
  const pricesByTimestamp = new Map<number, Record<string, number>>()
  for (const row of sessionRows) {
    const openingPrice = openingPrices.get(row.symbol)
    if (openingPrice === undefined) {
      continue
    }

    let point = pointsByTimestamp.get(row.timestamp)
    if (!point) {
      point = { timestamp: row.timestamp }
      pointsByTimestamp.set(row.timestamp, point)
    }
    point[row.symbol] = ((row.price - openingPrice) / openingPrice) * 100

    let prices = pricesByTimestamp.get(row.timestamp)
    if (!prices) {
      prices = {}
      pricesByTimestamp.set(row.timestamp, prices)
    }
    prices[row.symbol] = row.price
  }

  const latestTimestamp = sessionRows[sessionRows.length - 1].timestamp
  const elapsedMs = Math.max(
    MINIMUM_MARKET_OPEN_WINDOW_MS,
    latestTimestamp - sessionStart,
  )
  const windowEnd = Math.min(
    sessionStart + elapsedMs * 1.25,
    sessionStart + MARKET_SESSION_DURATION_MS,
  )
  const timeDomain: [number, number] = [sessionStart, windowEnd]
  const visibleDuration = windowEnd - sessionStart
  const tickIntervalMs =
    visibleDuration <= 8 * 60_000
      ? 30_000
      : visibleDuration <= 20 * 60_000
        ? 60_000
        : visibleDuration <= 45 * 60_000
          ? 5 * 60_000
          : visibleDuration <= 90 * 60_000
            ? 10 * 60_000
            : visibleDuration <= 150 * 60_000
              ? 15 * 60_000
              : 30 * 60_000

  return {
    points: [...pointsByTimestamp.values()],
    pricesByTimestamp,
    tickers: createTickers([...openingPrices.keys()].sort()),
    latestTimestamp,
    timeDomain,
    timeTicks: createTimeTicks(sessionStart, windowEnd, tickIntervalMs),
    changeLabel: 'Since Open %',
  }
}

export function createOneMinuteChartSeries(
  rows: readonly OneMinuteMarketRow[],
) {
  const parsedRows = rows.flatMap((row) => {
    const timestamp = parseTimestamp(row.dateTime)
    if (
      !Number.isFinite(timestamp) ||
      !Number.isFinite(row.open) ||
      row.open <= 0 ||
      !Number.isFinite(row.close) ||
      row.close <= 0
    ) {
      return []
    }
    return [{ ...row, timestamp }]
  })

  if (parsedRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  parsedRows.sort((left, right) => left.timestamp - right.timestamp)
  const firstRow = parsedRows[0]
  const sessionStart = getSessionTimestamp(firstRow.dateTime, MARKET_OPEN_HOUR)
  const sessionClose = getSessionTimestamp(firstRow.dateTime, MARKET_CLOSE_HOUR)
  const sessionRows = parsedRows.filter(
    (row) => row.timestamp >= sessionStart && row.timestamp < sessionClose,
  )
  if (sessionRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  const openingPrices = new Map<string, number>()
  for (const row of sessionRows) {
    if (!openingPrices.has(row.symbol)) {
      openingPrices.set(row.symbol, row.open)
    }
  }

  const pointsByTimestamp = new Map<number, ChartPoint>()
  const pricesByTimestamp = new Map<number, Record<string, number>>()
  const openingPoint: ChartPoint = { timestamp: sessionStart }
  const openingPricesBySymbol: Record<string, number> = {}
  for (const [symbol, price] of openingPrices) {
    openingPoint[symbol] = 0
    openingPricesBySymbol[symbol] = price
  }
  pointsByTimestamp.set(sessionStart, openingPoint)
  pricesByTimestamp.set(sessionStart, openingPricesBySymbol)

  for (const row of sessionRows) {
    const openingPrice = openingPrices.get(row.symbol)
    if (openingPrice === undefined) {
      continue
    }

    const timestamp = Math.min(row.timestamp + 60_000, sessionClose)
    let point = pointsByTimestamp.get(timestamp)
    if (!point) {
      point = { timestamp }
      pointsByTimestamp.set(timestamp, point)
    }
    point[row.symbol] = ((row.close - openingPrice) / openingPrice) * 100

    let prices = pricesByTimestamp.get(timestamp)
    if (!prices) {
      prices = {}
      pricesByTimestamp.set(timestamp, prices)
    }
    prices[row.symbol] = row.close
  }

  const symbols = [...openingPrices.keys()].sort()
  const latestBar = sessionRows[sessionRows.length - 1]
  const latestTimestamp = Math.min(latestBar.timestamp + 60_000, sessionClose)
  const elapsedMs = Math.max(
    MINIMUM_MARKET_OPEN_WINDOW_MS,
    latestTimestamp - sessionStart,
  )
  const windowEnd = Math.min(sessionStart + elapsedMs * 1.25, sessionClose)
  const timeDomain: [number, number] = [sessionStart, windowEnd]
  const visibleDuration = windowEnd - sessionStart
  const tickIntervalMs =
    visibleDuration <= 12 * 60_000
      ? 60_000
      : visibleDuration <= 20 * 60_000
        ? 2 * 60_000
        : visibleDuration <= 45 * 60_000
          ? 5 * 60_000
          : visibleDuration <= 90 * 60_000
            ? 10 * 60_000
            : visibleDuration <= 150 * 60_000
              ? 15 * 60_000
              : 30 * 60_000

  return {
    points: [...pointsByTimestamp.values()],
    pricesByTimestamp,
    tickers: createTickers(symbols),
    latestTimestamp,
    timeDomain,
    timeTicks: createTimeTicks(sessionStart, windowEnd, tickIntervalMs),
    changeLabel: 'Since Open %',
  }
}
