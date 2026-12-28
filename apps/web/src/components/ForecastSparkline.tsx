"use client";

import { normalizeForecastBars } from "@/lib/dashboard/helpers";
import { formatQuantity } from "@/lib/format";

interface ForecastSparklineProps {
  values: readonly number[];
  unit?: string | null;
  productName?: string;
}

const MAX_DAYS = 7;
const SVG_WIDTH = 168;
const SVG_HEIGHT = 48;
const PLOT_TOP = 4;
const PLOT_HEIGHT = 30;
const LABEL_Y = 45;

export function ForecastSparkline({
  values,
  unit,
  productName,
}: ForecastSparklineProps) {
  const windowValues = values.slice(0, MAX_DAYS);
  const heights = normalizeForecastBars(windowValues);

  if (heights.length === 0) {
    return null;
  }

  const barCount = heights.length;
  const gap = 6;
  const totalGap = gap * Math.max(0, barCount - 1);
  const barWidth = Math.max(8, (SVG_WIDTH - totalGap) / barCount);

  const summaryValues = windowValues
    .map((val) => formatQuantity(val))
    .join(", ");
  const ariaLabel = `Next ${String(barCount)}-day forecast${productName ? ` for ${productName}` : ""}: ${summaryValues}${unit ? ` ${unit}` : ""}`;

  return (
    <div className="forecast-sparkline-wrap">
      <svg
        className="forecast-svg"
        viewBox={`0 0 ${String(SVG_WIDTH)} ${String(SVG_HEIGHT)}`}
        role="img"
        aria-label={ariaLabel}
        preserveAspectRatio="none"
      >
        <line
          x1="0"
          y1={PLOT_TOP + PLOT_HEIGHT}
          x2={SVG_WIDTH}
          y2={PLOT_TOP + PLOT_HEIGHT}
          className="forecast-baseline"
        />
        {heights.map((pct, index) => {
          const rawValue = windowValues[index] ?? 0;
          const isZero = pct <= 0;
          const barHeight = isZero
            ? 3
            : Math.max(4, Math.round((pct / 100) * PLOT_HEIGHT));
          const x = index * (barWidth + gap);
          const y = PLOT_TOP + PLOT_HEIGHT - barHeight;
          const labelX = x + barWidth / 2;

          return (
            <g key={index}>
              <rect
                x={x}
                y={y}
                width={barWidth}
                height={barHeight}
                rx="2"
                className={
                  isZero
                    ? "forecast-bar forecast-bar--zero"
                    : "forecast-bar"
                }
              >
                <title>
                  Day {index + 1}: {formatQuantity(rawValue, unit)}
                </title>
              </rect>
              <text
                x={labelX}
                y={LABEL_Y}
                textAnchor="middle"
                className="forecast-day-label"
              >
                D{index + 1}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
