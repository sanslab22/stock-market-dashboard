export type Timeframe = '5m' | '15m' | '30m' | '1h'

export interface TickerDefinition {
  symbol: string
  name: string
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
  name: string
  dateTime: string
  open: number
}

export interface PriceSnapshotResponse {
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

function createTickers(
  symbols: string[],
  names: ReadonlyMap<string, string> = new Map(),
) {
  return symbols.map((symbol, index) => ({
    symbol,
    name: names.get(symbol) ?? symbol,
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

type ParsedPriceRow = OneMinuteMarketRow & { timestamp: number }

function parsePriceRows(rows: readonly OneMinuteMarketRow[]) {
  return rows.flatMap((row): ParsedPriceRow[] => {
    const timestamp = parseTimestamp(row.dateTime)
    if (
      !Number.isFinite(timestamp) ||
      !Number.isFinite(row.open) ||
      row.open <= 0
    ) {
      return []
    }
    return [{ ...row, timestamp }]
  })
}

function getLatestDateRows(rows: readonly ParsedPriceRow[]) {
  const sortedRows = [...rows].sort((left, right) => left.timestamp - right.timestamp)
  const latestRow = sortedRows[sortedRows.length - 1]
  const latestDate = normalizeDateTime(latestRow.dateTime).slice(0, 10)
  const sessionStart = getSessionTimestamp(latestRow.dateTime, MARKET_OPEN_HOUR)
  const sessionClose = getSessionTimestamp(latestRow.dateTime, MARKET_CLOSE_HOUR)
  const dateRows = sortedRows.filter(
    (row) => normalizeDateTime(row.dateTime).slice(0, 10) === latestDate,
  )
  const sessionRows = dateRows.filter(
    (row) => row.timestamp >= sessionStart && row.timestamp <= sessionClose,
  )
  return { dateRows, sessionRows, sessionStart, sessionClose }
}

function getBaselineRows(
  dateRows: readonly ParsedPriceRow[],
  sessionRows: readonly ParsedPriceRow[],
  includeOutsideSession: boolean,
) {
  const baselines = new Map<string, ParsedPriceRow>()
  for (const row of sessionRows) {
    if (!baselines.has(row.symbol)) {
      baselines.set(row.symbol, row)
    }
  }
  if (includeOutsideSession) {
    for (const row of dateRows) {
      if (!baselines.has(row.symbol)) {
        baselines.set(row.symbol, row)
      }
    }
  }
  return [...baselines.values()]
}

export function createMarketOpenSeries(
  rows: readonly OneMinuteMarketRow[],
  includeOutsideSession = false,
) {
  const parsedRows = parsePriceRows(rows)
  if (parsedRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  const { dateRows, sessionRows, sessionStart } = getLatestDateRows(parsedRows)
  const baselineRows = getBaselineRows(
    dateRows,
    sessionRows,
    includeOutsideSession,
  )
  const baselineBySymbol = new Map(
    baselineRows.map((row) => [row.symbol, row]),
  )
  const rowsToPlot = includeOutsideSession ? dateRows : sessionRows
  const plotRows = rowsToPlot.filter(
    (row) => row.timestamp >= baselineBySymbol.get(row.symbol)!.timestamp,
  )
  if (plotRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  const openingPrices = new Map(
    baselineRows.map((row) => [row.symbol, row.open]),
  )
  const tickerNames = new Map(
    baselineRows.map((row) => [row.symbol, row.name]),
  )
  const pointsByTimestamp = new Map<number, ChartPoint>()
  const pricesByTimestamp = new Map<number, Record<string, number>>()
  for (const row of plotRows) {
    const openingPrice = openingPrices.get(row.symbol)
    if (openingPrice === undefined) {
      continue
    }

    let point = pointsByTimestamp.get(row.timestamp)
    if (!point) {
      point = { timestamp: row.timestamp }
      pointsByTimestamp.set(row.timestamp, point)
    }
    point[row.symbol] = ((row.open - openingPrice) / openingPrice) * 100

    let prices = pricesByTimestamp.get(row.timestamp)
    if (!prices) {
      prices = {}
      pricesByTimestamp.set(row.timestamp, prices)
    }
    prices[row.symbol] = row.open
  }

  const latestTimestamp = Math.max(
    ...plotRows.map((row) => row.timestamp),
  )
  const firstBaselineTimestamp = Math.min(
    ...baselineRows.map((row) => row.timestamp),
  )
  const domainStart =
    includeOutsideSession && sessionRows.length === 0
      ? firstBaselineTimestamp
      : sessionStart
  const elapsedMs = Math.max(
    MINIMUM_MARKET_OPEN_WINDOW_MS,
    latestTimestamp - domainStart,
  )
  const proposedWindowEnd = domainStart + elapsedMs * 1.25
  const windowEnd = includeOutsideSession
    ? proposedWindowEnd
    : Math.min(
        proposedWindowEnd,
        sessionStart + MARKET_SESSION_DURATION_MS,
      )
  const timeDomain: [number, number] = [domainStart, windowEnd]
  const visibleDuration = windowEnd - domainStart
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
    points: [...pointsByTimestamp.values()].sort(
      (left, right) => left.timestamp - right.timestamp,
    ),
    pricesByTimestamp,
    tickers: createTickers([...openingPrices.keys()].sort(), tickerNames),
    latestTimestamp,
    timeDomain,
    timeTicks: createTimeTicks(domainStart, windowEnd, tickIntervalMs),
    changeLabel:
      includeOutsideSession && sessionRows.length === 0
        ? 'Since First Snapshot %'
        : 'Since Open %',
  }
}

export function createOneMinuteChartSeries(
  rows: readonly OneMinuteMarketRow[],
  includeOutsideSession = false,
) {
  const parsedRows = parsePriceRows(rows)
  if (parsedRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  const { dateRows, sessionRows, sessionStart, sessionClose } =
    getLatestDateRows(parsedRows)
  const baselineRows = getBaselineRows(
    dateRows,
    sessionRows,
    includeOutsideSession,
  )
  const baselineBySymbol = new Map(
    baselineRows.map((row) => [row.symbol, row]),
  )
  const openingPrices = new Map(
    baselineRows.map((row) => [row.symbol, row.open]),
  )
  const tickerNames = new Map(
    baselineRows.map((row) => [row.symbol, row.name]),
  )
  const rowsToPlot = includeOutsideSession ? dateRows : sessionRows
  const plotRows = rowsToPlot.filter(
    (row) => row.timestamp >= baselineBySymbol.get(row.symbol)!.timestamp,
  )
  if (plotRows.length === 0) {
    return createEmptySeries('Since Open %')
  }

  const pointsByTimestamp = new Map<number, ChartPoint>()
  const pricesByTimestamp = new Map<number, Record<string, number>>()
  const firstBaselineTimestamp = Math.min(
    ...baselineRows.map((row) => row.timestamp),
  )
  const domainStart =
    includeOutsideSession && sessionRows.length === 0
      ? firstBaselineTimestamp
      : sessionStart
  const openingPoint: ChartPoint = { timestamp: domainStart }
  const openingPricesBySymbol: Record<string, number> = {}
  for (const row of baselineRows) {
    openingPoint[row.symbol] = 0
    openingPricesBySymbol[row.symbol] = row.open
  }
  pointsByTimestamp.set(domainStart, openingPoint)
  pricesByTimestamp.set(domainStart, openingPricesBySymbol)

  for (const row of plotRows) {
    const openingPrice = openingPrices.get(row.symbol)
    if (openingPrice === undefined) {
      continue
    }

    const timestamp = row.timestamp
    let point = pointsByTimestamp.get(timestamp)
    if (!point) {
      point = { timestamp }
      pointsByTimestamp.set(timestamp, point)
    }
    point[row.symbol] = ((row.open - openingPrice) / openingPrice) * 100

    let prices = pricesByTimestamp.get(timestamp)
    if (!prices) {
      prices = {}
      pricesByTimestamp.set(timestamp, prices)
    }
    prices[row.symbol] = row.open
  }

  const symbols = [...openingPrices.keys()].sort()
  const latestTimestamp = Math.max(
    ...plotRows.map((row) => row.timestamp),
  )
  const elapsedMs = Math.max(
    MINIMUM_MARKET_OPEN_WINDOW_MS,
    latestTimestamp - domainStart,
  )
  const proposedWindowEnd = domainStart + elapsedMs * 1.25
  const windowEnd = includeOutsideSession
    ? proposedWindowEnd
    : Math.min(proposedWindowEnd, sessionClose)
  const timeDomain: [number, number] = [domainStart, windowEnd]
  const visibleDuration = windowEnd - domainStart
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
    points: [...pointsByTimestamp.values()].sort(
      (left, right) => left.timestamp - right.timestamp,
    ),
    pricesByTimestamp,
    tickers: createTickers(symbols, tickerNames),
    latestTimestamp,
    timeDomain,
    timeTicks: createTimeTicks(domainStart, windowEnd, tickIntervalMs),
    changeLabel:
      includeOutsideSession && sessionRows.length === 0
        ? 'Since First Snapshot %'
        : 'Since Open %',
  }
}
