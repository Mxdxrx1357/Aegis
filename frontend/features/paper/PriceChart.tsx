"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";

import type { Candle } from "./types";

export type ChartLevelTone = "entry" | "tp" | "sl" | "buy" | "sell";

export type ChartLevel = {
  price: number;
  label: string;
  tone: ChartLevelTone;
};

type PriceChartProps = {
  symbol: string;
  timeframe: string;
  candles: Candle[];
  levels?: ChartLevel[];
  loading?: boolean;
  emptyMessage?: string;
};

const DEFAULT_VISIBLE = 90;
const MIN_VISIBLE = 12;
const AXIS_HEIGHT = 24;
const TOP_PAD = 12;
const LEFT_PAD = 6;

type View = { start: number; count: number };
type Hover = { index: number; x: number; y: number } | null;

type Palette = {
  up: string;
  down: string;
  text: string;
  muted: string;
  grid: string;
  crosshair: string;
  panel: string;
  entry: string;
  tp: string;
  sl: string;
  buy: string;
  sell: string;
};

type Metrics = {
  plotLeft: number;
  plotTop: number;
  plotW: number;
  plotH: number;
  slot: number;
  start: number;
  count: number;
};

type CandlePoint = { t: number; o: number; h: number; l: number; c: number; v: number };

type Row = {
  y: number;
  price: number;
  color: string;
  axis: string;
  label: string;
  text: string;
  pill: string | null;
  dir: 0 | 1 | -1;
};

function clamp(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}

function readVar(style: CSSStyleDeclaration, name: string, fallback: string): string {
  const value = style.getPropertyValue(name).trim();
  return value || fallback;
}

function readPalette(el: HTMLElement): Palette {
  const style = getComputedStyle(el);
  return {
    up: readVar(style, "--chart-up", "#1e8a55"),
    down: readVar(style, "--chart-down", "#c0392b"),
    text: readVar(style, "--text", "#1c2229"),
    muted: readVar(style, "--muted", "#676c73"),
    grid: readVar(style, "--chart-grid", "rgba(28,34,41,0.07)"),
    crosshair: readVar(style, "--chart-crosshair", "rgba(28,34,41,0.4)"),
    panel: readVar(style, "--panel", "#ffffff"),
    entry: readVar(style, "--chart-entry", "#2563eb"),
    tp: readVar(style, "--chart-tp", "#15803d"),
    sl: readVar(style, "--chart-sl", "#dc2626"),
    buy: readVar(style, "--chart-buy", "#0e7490"),
    sell: readVar(style, "--chart-sell", "#b45309"),
  };
}

export function formatPrice(value: number): string {
  if (!Number.isFinite(value)) return "—";
  const abs = Math.abs(value);
  if (abs === 0) return "0.00";
  if (abs >= 1000) {
    return value.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }
  if (abs >= 1) {
    return value.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 4,
    });
  }
  return value.toLocaleString("en-US", { maximumSignificantDigits: 4 });
}

function axisPrice(value: number, compact: boolean): string {
  const abs = Math.abs(value);
  if (abs >= 1000) {
    return value.toLocaleString("en-US", {
      minimumFractionDigits: compact ? 1 : 2,
      maximumFractionDigits: compact ? 1 : 2,
    });
  }
  return formatPrice(value);
}

function niceStep(span: number, target: number): number {
  const rough = span / Math.max(1, target);
  const power = Math.pow(10, Math.floor(Math.log10(rough || 1)));
  const fraction = rough / power;
  const nice = fraction >= 5 ? 5 : fraction >= 2 ? 2 : 1;
  return nice * power;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

function isDaily(timeframe: string): boolean {
  return timeframe === "1d" || timeframe === "1w" || timeframe === "1mo";
}

function dayLabel(ms: number, timeframe: string): string {
  const date = new Date(ms);
  if (timeframe === "1mo") {
    return `${MONTHS[date.getMonth()]} ${String(date.getFullYear()).slice(2)}`;
  }
  return `${date.getDate()} ${MONTHS[date.getMonth()]}`;
}

function clockLabel(ms: number): string {
  const date = new Date(ms);
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

function tooltipTime(ms: number, timeframe: string): string {
  const date = new Date(ms);
  if (timeframe === "1mo") return `${MONTHS[date.getMonth()]} ${date.getFullYear()}`;
  const day = `${date.getDate()} ${MONTHS[date.getMonth()]} ${date.getFullYear()}`;
  if (timeframe === "1d" || timeframe === "1w") return day;
  return `${day} ${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.lineTo(x + w - radius, y);
  ctx.arcTo(x + w, y, x + w, y + radius, radius);
  ctx.lineTo(x + w, y + h - radius);
  ctx.arcTo(x + w, y + h, x + w - radius, y + h, radius);
  ctx.lineTo(x + radius, y + h);
  ctx.arcTo(x, y + h, x, y + h - radius, radius);
  ctx.lineTo(x, y + radius);
  ctx.arcTo(x, y, x + radius, y, radius);
  ctx.closePath();
}

function spreadRows<T extends { y: number }>(items: T[], top: number, bottom: number, gap: number): T[] {
  items.sort((a, b) => a.y - b.y);
  for (let i = 0; i < items.length; i += 1) {
    const min = i === 0 ? top + gap / 2 : items[i - 1].y + gap;
    if (items[i].y < min) items[i].y = min;
  }
  if (items.length && items[items.length - 1].y > bottom - gap / 2) {
    items[items.length - 1].y = bottom - gap / 2;
    for (let i = items.length - 2; i >= 0; i -= 1) {
      if (items[i].y > items[i + 1].y - gap) items[i].y = items[i + 1].y - gap;
    }
  }
  return items;
}

export default function PriceChart({
  symbol,
  timeframe,
  candles,
  levels = [],
  loading = false,
  emptyMessage = "No candles stored for this instrument and timeframe.",
}: PriceChartProps) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const metricsRef = useRef<Metrics | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    x: number;
    start: number;
    count: number;
    moved: boolean;
  } | null>(null);

  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState<View>({ start: 0, count: DEFAULT_VISIBLE });
  const [hover, setHover] = useState<Hover>(null);
  const [themeTick, setThemeTick] = useState(0);
  const [dragging, setDragging] = useState(false);

  const points = useMemo<CandlePoint[]>(
    () =>
      candles.map((item) => ({
        t: new Date(item.timestamp).getTime(),
        o: Number(item.open),
        h: Number(item.high),
        l: Number(item.low),
        c: Number(item.close),
        v: Number(item.volume),
      })),
    [candles],
  );

  // Track the drawing surface size so the canvas stays crisp at any width.
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const update = () => {
      const width = el.clientWidth;
      const height = el.clientHeight;
      setSize((prev) => (prev.w === width && prev.h === height ? prev : { w: width, h: height }));
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Redraw when the light/dark theme switches.
  useEffect(() => {
    const observer = new MutationObserver(() => setThemeTick((value) => value + 1));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => observer.disconnect();
  }, []);

  // New data (instrument or timeframe change) starts at the most recent bars.
  useEffect(() => {
    const total = points.length;
    const count = Math.max(1, Math.min(total || DEFAULT_VISIBLE, DEFAULT_VISIBLE));
    setView({ start: Math.max(0, total - count), count });
    setHover(null);
  }, [points]);

  const zoom = useCallback(
    (factor: number, anchor: number | null) => {
      const total = points.length;
      if (!total) return;
      setView((prev) => {
        const count = Math.max(1, Math.min(prev.count, total));
        const start = Math.max(0, Math.min(prev.start, total - count));
        const nextCount = clamp(Math.round(count * factor), Math.min(MIN_VISIBLE, total), total);
        if (nextCount === count) return prev;
        const ratio = anchor === null ? 1 : clamp(anchor, 0, 1);
        const anchorIndex = start + ratio * count;
        const nextStart = clamp(Math.round(anchorIndex - ratio * nextCount), 0, total - nextCount);
        return { start: nextStart, count: nextCount };
      });
    },
    [points.length],
  );

  const resetView = useCallback(() => {
    const total = points.length;
    const count = Math.max(1, Math.min(total || DEFAULT_VISIBLE, DEFAULT_VISIBLE));
    setView({ start: Math.max(0, total - count), count });
  }, [points.length]);

  // Wheel zoom needs a non-passive listener so the page does not scroll.
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const onWheel = (event: WheelEvent) => {
      const metrics = metricsRef.current;
      if (!metrics) return;
      event.preventDefault();
      const rect = el.getBoundingClientRect();
      const ratio = (event.clientX - rect.left - metrics.plotLeft) / Math.max(1, metrics.plotW);
      zoom(event.deltaY > 0 ? 1.15 : 0.87, ratio);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoom]);

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    const wrap = wrapRef.current;
    if (!canvas || !wrap) return;
    const W = wrap.clientWidth;
    const H = wrap.clientHeight;
    if (W <= 0 || H <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    metricsRef.current = null;

    const n = points.length;
    if (n === 0) return;

    const palette = readPalette(wrap);
    const compact = W < 460;
    const axisW = compact ? 72 : 92;
    const plotLeft = LEFT_PAD;
    const plotTop = TOP_PAD;
    const plotRight = W - axisW;
    const plotBottom = H - AXIS_HEIGHT;
    const plotW = plotRight - plotLeft;
    const plotH = plotBottom - plotTop;
    const count = Math.max(1, Math.min(view.count, n));
    const start = Math.max(0, Math.min(view.start, n - count));
    const slot = plotW / count;
    const visible = points.slice(start, start + count);
    const mono = `${compact ? 10 : 11}px "Cascadia Code", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
    const sans = `${compact ? 10 : 11}px "Segoe UI", system-ui, sans-serif`;

    // --- Price range: visible candles plus any levels near the action -----
    let min = Infinity;
    let max = -Infinity;
    for (const point of visible) {
      if (Number.isFinite(point.l) && point.l < min) min = point.l;
      if (Number.isFinite(point.h) && point.h > max) max = point.h;
    }
    if (!Number.isFinite(min) || !Number.isFinite(max)) return;
    if (min === max) {
      const pad = Math.abs(min) * 0.005 || 1;
      min -= pad;
      max += pad;
    }
    const baseRange = max - min;
    let lowWith = min;
    let highWith = max;
    for (const level of levels) {
      if (!Number.isFinite(level.price)) continue;
      if (level.price >= min - baseRange * 2 && level.price <= max + baseRange * 2) {
        lowWith = Math.min(lowWith, level.price);
        highWith = Math.max(highWith, level.price);
      }
    }
    const span = highWith - lowWith;
    const lo = lowWith - span * 0.07;
    const hi = highWith + span * 0.07;
    const priceToY = (price: number) => plotTop + ((hi - price) / (hi - lo)) * plotH;
    const yToPrice = (py: number) => hi - ((py - plotTop) / plotH) * (hi - lo);
    metricsRef.current = { plotLeft, plotTop, plotW, plotH, slot, start, count };

    // --- Grid + price axis ------------------------------------------------
    ctx.font = mono;
    ctx.textBaseline = "middle";
    const step = niceStep(hi - lo, compact ? 4 : 6);
    const firstTick = Math.ceil(lo / step) * step;
    ctx.lineWidth = 1;
    ctx.strokeStyle = palette.grid;
    ctx.fillStyle = palette.muted;
    ctx.textAlign = "left";
    for (let price = firstTick; price <= hi + step * 0.001; price += step) {
      const py = Math.round(priceToY(price)) + 0.5;
      if (py < plotTop + 6 || py > plotBottom - 6) continue;
      ctx.beginPath();
      ctx.moveTo(plotLeft, py);
      ctx.lineTo(plotRight, py);
      ctx.stroke();
      ctx.fillText(axisPrice(price, compact), plotRight + 6, py);
    }
    ctx.beginPath();
    ctx.moveTo(plotLeft, plotBottom + 0.5);
    ctx.lineTo(W, plotBottom + 0.5);
    ctx.moveTo(plotRight + 0.5, 0);
    ctx.lineTo(plotRight + 0.5, plotBottom);
    ctx.stroke();

    // --- Volume histogram (bottom of the pane) ---------------------------
    let maxVolume = 0;
    for (const point of visible) {
      if (Number.isFinite(point.v) && point.v > maxVolume) maxVolume = point.v;
    }
    const bodyWidth = Math.max(1, Math.min(slot * 0.62, 18));
    if (maxVolume > 0) {
      const volHeight = plotH * 0.16;
      for (let i = 0; i < visible.length; i += 1) {
        const point = visible[i];
        if (!Number.isFinite(point.v) || point.v <= 0) continue;
        const x = plotLeft + (i + 0.5) * slot;
        const barHeight = Math.max(1, (point.v / maxVolume) * volHeight);
        ctx.globalAlpha = 0.2;
        ctx.fillStyle = point.c >= point.o ? palette.up : palette.down;
        ctx.fillRect(x - bodyWidth / 2, plotBottom - 4 - barHeight, bodyWidth, barHeight);
      }
      ctx.globalAlpha = 1;
    }

    // --- Time axis ---------------------------------------------------------
    const tickEvery = Math.max(1, Math.ceil(64 / slot));
    const daily = isDaily(timeframe);
    ctx.fillStyle = palette.muted;
    ctx.textAlign = "center";
    const dayKeyOf = (ms: number) => {
      const date = new Date(ms);
      return date.getFullYear() * 400 + date.getMonth() * 32 + date.getDate();
    };
    // A clock label is dropped when a new day starts right after it; the date
    // label that follows takes its place instead of being squeezed out.
    const lookahead = Math.max(1, Math.ceil(46 / slot));
    let lastLabelX = -Infinity;
    let lastDay = dayKeyOf(visible[0].t);
    for (let i = 0; i < visible.length; i += 1) {
      const point = visible[i];
      const x = plotLeft + (i + 0.5) * slot;
      if (x < plotLeft + 24 || x > plotRight - 24) continue;
      const key = dayKeyOf(point.t);
      let label: string | null = null;
      if (daily) {
        if (i % tickEvery === 0) label = dayLabel(point.t, timeframe);
      } else if (i === 0 || key !== lastDay) {
        label = dayLabel(point.t, timeframe);
        lastDay = key;
      } else if (i % tickEvery === 0) {
        let boundarySoon = false;
        for (let j = i + 1; j <= Math.min(visible.length - 1, i + lookahead); j += 1) {
          if (dayKeyOf(visible[j].t) !== lastDay) {
            boundarySoon = true;
            break;
          }
        }
        if (!boundarySoon) label = clockLabel(point.t);
      }
      if (label === null) continue;
      if (x - lastLabelX < 44) continue;
      ctx.fillText(label, x, plotBottom + AXIS_HEIGHT / 2 + 1);
      lastLabelX = x;
    }

    // --- Candles -----------------------------------------------------------
    for (let i = 0; i < visible.length; i += 1) {
      const point = visible[i];
      if (![point.o, point.h, point.l, point.c].every(Number.isFinite)) continue;
      const x = plotLeft + (i + 0.5) * slot;
      const up = point.c >= point.o;
      const color = up ? palette.up : palette.down;
      const yOpen = priceToY(point.o);
      const yClose = priceToY(point.c);
      const cx = Math.round(x) + 0.5;

      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(cx, priceToY(point.h));
      ctx.lineTo(cx, priceToY(point.l));
      ctx.stroke();
      const top = Math.min(yOpen, yClose);
      const bodyHeight = Math.max(1, Math.abs(yClose - yOpen));
      ctx.fillRect(x - bodyWidth / 2, top, bodyWidth, bodyHeight);
    }
    ctx.lineWidth = 1;

    // --- Horizontal price lines: position entry, orders, last price ------
    const rows: Row[] = [];
    const lastPrice = points[n - 1].c;
    if (start + count >= n && Number.isFinite(lastPrice)) {
      const lastPoint = points[n - 1];
      const rawY = priceToY(lastPrice);
      if (rawY >= plotTop && rawY <= plotBottom) {
        rows.push({
          y: rawY,
          price: lastPrice,
          color: lastPoint.c >= lastPoint.o ? palette.up : palette.down,
          axis: "last",
          label: "last",
          text: axisPrice(lastPrice, compact),
          pill: null,
          dir: 0,
        });
      }
    }
    for (const level of levels) {
      if (!Number.isFinite(level.price) || level.price <= 0) continue;
      const rawY = priceToY(level.price);
      const edgeTop = plotTop + 8;
      const edgeBottom = plotBottom - 8;
      const dir: 0 | 1 | -1 = rawY < edgeTop ? 1 : rawY > edgeBottom ? -1 : 0;
      rows.push({
        y: clamp(rawY, edgeTop, edgeBottom),
        price: level.price,
        color: palette[level.tone],
        axis: level.label,
        label: level.label,
        text: axisPrice(level.price, compact),
        pill: level.label,
        dir,
      });
    }
    if (rows.length === 0) return;

    const axisRows = spreadRows(rows.map((row) => ({ ...row })), plotTop, plotBottom, 21);
    const pillRows = spreadRows(
      rows.filter((row) => row.pill !== null).map((row) => ({ ...row })),
      plotTop,
      plotBottom,
      21,
    );

    // Lines first, so the tags sit on top.
    for (const row of rows) {
      ctx.save();
      ctx.strokeStyle = row.color;
      ctx.lineWidth = row.axis === "last" ? 1 : 1.25;
      ctx.globalAlpha = 0.85;
      ctx.setLineDash(row.axis === "last" ? [] : [5, 4]);
      ctx.beginPath();
      ctx.moveTo(plotLeft, Math.round(row.y) + 0.5);
      ctx.lineTo(plotRight, Math.round(row.y) + 0.5);
      ctx.stroke();
      ctx.restore();
    }

    // Left pills: "TP · Sell limit 0.5" and friends.
    for (const row of pillRows) {
      const arrow = row.dir === 1 ? " ↑" : row.dir === -1 ? " ↓" : "";
      const text = `${row.pill}${arrow}`;
      ctx.font = `600 ${compact ? 10 : 11}px "Segoe UI", system-ui, sans-serif`;
      const boxW = Math.min(plotW - 12, ctx.measureText(text).width + 14);
      const x = plotLeft + 4;
      ctx.fillStyle = row.color;
      roundRect(ctx, x, row.y - 8, boxW, 16, 4);
      ctx.fill();
      ctx.fillStyle = palette.panel;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(text, x + 7, row.y + 0.5, boxW - 12);
    }

    // Right axis tags: price of each level and the last price.
    for (const row of axisRows) {
      const priceText = `${row.dir === 1 ? "↑ " : row.dir === -1 ? "↓ " : ""}${row.text}`;
      const prefixed = row.axis === "last" ? priceText : `${row.axis} ${priceText}`;
      const weight = row.axis === "last" ? 500 : 600;
      ctx.font = `${weight} ${compact ? 10 : 11}px "Cascadia Code", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
      const maxW = axisW - 14;
      const text = ctx.measureText(prefixed).width <= maxW ? prefixed : priceText;
      const boxH = 17;
      ctx.fillStyle = row.color;
      roundRect(ctx, plotRight + 3, row.y - boxH / 2, axisW - 6, boxH, 3);
      ctx.fill();
      ctx.fillStyle = palette.panel;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(text, plotRight + 7, row.y + 0.5, maxW);
    }

    // --- Crosshair ----------------------------------------------------------
    if (hover && hover.x >= plotLeft && hover.x <= plotRight && hover.y >= plotTop && hover.y <= plotBottom) {
      const index = clamp(hover.index, start, start + count - 1);
      const cx = plotLeft + (index - start + 0.5) * slot;
      ctx.save();
      ctx.strokeStyle = palette.crosshair;
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(Math.round(cx) + 0.5, plotTop);
      ctx.lineTo(Math.round(cx) + 0.5, plotBottom);
      ctx.moveTo(plotLeft, Math.round(hover.y) + 0.5);
      ctx.lineTo(plotRight, Math.round(hover.y) + 0.5);
      ctx.stroke();
      ctx.restore();

      const price = yToPrice(hover.y);
      ctx.font = `600 ${compact ? 10 : 11}px "Cascadia Code", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
      ctx.fillStyle = palette.text;
      roundRect(ctx, plotRight + 3, hover.y - 9, axisW - 6, 18, 3);
      ctx.fill();
      ctx.fillStyle = palette.panel;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(axisPrice(price, compact), plotRight + 7, hover.y + 0.5, axisW - 14);

      const point = points[index];
      if (point) {
        const label = tooltipTime(point.t, timeframe);
        ctx.font = `${compact ? 10 : 11}px "Segoe UI", system-ui, sans-serif`;
        const boxW = ctx.measureText(label).width + 14;
        const bx = clamp(cx - boxW / 2, plotLeft, plotRight - boxW);
        ctx.fillStyle = palette.text;
        roundRect(ctx, bx, plotBottom + 3, boxW, 18, 3);
        ctx.fill();
        ctx.fillStyle = palette.panel;
        ctx.textAlign = "center";
        ctx.fillText(label, bx + boxW / 2, plotBottom + 12.5);
      }
    }
  }, [points, levels, view, hover, size, themeTick, timeframe]);

  useEffect(() => {
    draw();
  }, [draw]);

  const legendIndex = useMemo(() => {
    if (points.length === 0) return -1;
    if (hover) return clamp(hover.index, 0, points.length - 1);
    return points.length - 1;
  }, [hover, points]);
  const legendPoint = legendIndex >= 0 ? points[legendIndex] : null;
  const legendUp = legendPoint ? legendPoint.c >= legendPoint.o : true;
  const legendChange = useMemo(() => {
    if (legendIndex <= 0) return null;
    const prev = points[legendIndex - 1]?.c;
    const current = points[legendIndex]?.c;
    if (!prev || current === undefined || !Number.isFinite(prev) || !Number.isFinite(current)) return null;
    return ((current - prev) / prev) * 100;
  }, [legendIndex, points]);

  function localPoint(event: ReactPointerEvent<HTMLCanvasElement>) {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }

  function handlePointerDown(event: ReactPointerEvent<HTMLCanvasElement>) {
    const metrics = metricsRef.current;
    const local = localPoint(event);
    if (!metrics || !local) return;
    if (local.x < metrics.plotLeft || local.x > metrics.plotLeft + metrics.plotW) return;
    if (local.y < metrics.plotTop || local.y > metrics.plotTop + metrics.plotH) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      pointerId: event.pointerId,
      x: event.clientX,
      start: metrics.start,
      count: metrics.count,
      moved: false,
    };
    setDragging(true);
  }

  function handlePointerMove(event: ReactPointerEvent<HTMLCanvasElement>) {
    const metrics = metricsRef.current;
    const local = localPoint(event);
    if (!metrics || !local) return;
    const drag = dragRef.current;
    if (drag && drag.pointerId === event.pointerId) {
      const dx = event.clientX - drag.x;
      if (!drag.moved && Math.abs(dx) > 3) drag.moved = true;
      if (drag.moved) {
        const shift = Math.round((-dx / Math.max(1, metrics.plotW)) * drag.count);
        const nextStart = clamp(drag.start + shift, 0, Math.max(0, points.length - drag.count));
        setView((prev) =>
          prev.start === nextStart && prev.count === drag.count
            ? prev
            : { start: nextStart, count: drag.count },
        );
        setHover((prev) => (prev === null ? prev : null));
        return;
      }
    }
    const inside =
      local.x >= metrics.plotLeft &&
      local.x <= metrics.plotLeft + metrics.plotW &&
      local.y >= metrics.plotTop &&
      local.y <= metrics.plotTop + metrics.plotH;
    if (!inside) {
      setHover((prev) => (prev === null ? prev : null));
      return;
    }
    const index = clamp(
      metrics.start + Math.floor((local.x - metrics.plotLeft) / metrics.slot),
      metrics.start,
      metrics.start + metrics.count - 1,
    );
    const nextX = Math.round(local.x * 2) / 2;
    const nextY = Math.round(local.y * 2) / 2;
    setHover((prev) => {
      if (prev && prev.index === index && prev.x === nextX && prev.y === nextY) return prev;
      return { index, x: nextX, y: nextY };
    });
  }

  function endDrag(event: ReactPointerEvent<HTMLCanvasElement>) {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    dragRef.current = null;
    setDragging(false);
    try {
      event.currentTarget.releasePointerCapture(event.pointerId);
    } catch {
      // Pointer capture may already be gone after a cancellation.
    }
  }

  const total = points.length;
  const visibleCount = Math.min(view.count, total || view.count);
  const minCount = Math.min(MIN_VISIBLE, total);
  const canZoomIn = total > 0 && visibleCount > minCount;
  const canZoomOut = total > 0 && visibleCount < total;

  return (
    <div className="pchart">
      <div className="pchart-bar">
        <div className="pchart-legend">
          <strong>{symbol || "—"}</strong>
          <span className="pchart-tf">{timeframe}</span>
          {legendPoint ? (
            <>
              <span className="pchart-time">{tooltipTime(legendPoint.t, timeframe)}</span>
              <span>
                O <b className={legendUp ? "pchart-up" : "pchart-down"}>{formatPrice(legendPoint.o)}</b>
              </span>
              <span>
                H <b className={legendUp ? "pchart-up" : "pchart-down"}>{formatPrice(legendPoint.h)}</b>
              </span>
              <span>
                L <b className={legendUp ? "pchart-up" : "pchart-down"}>{formatPrice(legendPoint.l)}</b>
              </span>
              <span>
                C <b className={legendUp ? "pchart-up" : "pchart-down"}>{formatPrice(legendPoint.c)}</b>
              </span>
              {legendChange !== null ? (
                <b className={legendChange >= 0 ? "pchart-up" : "pchart-down"}>
                  {legendChange >= 0 ? "+" : ""}
                  {legendChange.toFixed(2)}%
                </b>
              ) : null}
            </>
          ) : (
            <span className="pchart-time">{loading ? "Loading…" : "No data"}</span>
          )}
        </div>
        <div className="pchart-tools">
          <button type="button" onClick={() => zoom(1.25, null)} disabled={!canZoomIn} aria-label="Zoom out" title="Zoom out">
            −
          </button>
          <button type="button" onClick={() => zoom(0.8, null)} disabled={!canZoomOut} aria-label="Zoom in" title="Zoom in">
            +
          </button>
          <button type="button" onClick={resetView} disabled={total === 0} title="Show the latest bars">
            Reset
          </button>
        </div>
      </div>
      <div className="pchart-canvas-wrap" ref={wrapRef}>
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={`${symbol} ${timeframe} candlestick price chart`}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          onPointerLeave={() => {
            if (!dragRef.current) setHover(null);
          }}
          onDoubleClick={resetView}
          style={{ cursor: dragging ? "grabbing" : "crosshair" }}
        />
        {loading && total === 0 ? <div className="pchart-empty">Loading candles…</div> : null}
        {!loading && total === 0 ? <div className="pchart-empty">{emptyMessage}</div> : null}
      </div>
      <div className="pchart-hint" aria-hidden="true">
        Scroll to zoom · drag to pan · double-click to reset
      </div>
    </div>
  );
}
