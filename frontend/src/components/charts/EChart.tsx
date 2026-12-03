import * as echarts from "echarts/core";
import { BarChart, LineChart, SankeyChart, TreemapChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import ReactEChartsCore from "echarts-for-react/lib/core";
import type { EChartsOption } from "echarts";
import { useMemo } from "react";
import { useIsDark } from "@/hooks/useTheme";

echarts.use([
  BarChart,
  LineChart,
  SankeyChart,
  TreemapChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  MarkLineComponent,
  SVGRenderer,
]);

export interface ChartTheme {
  text: string;
  muted: string;
  grid: string;
  card: string;
  tooltip: Record<string, unknown>;
}

export function useChartTheme(): ChartTheme {
  const dark = useIsDark();
  return useMemo(
    () => ({
      text: dark ? "#e4e4f0" : "#27273a",
      muted: dark ? "#9696ab" : "#7a7a90",
      grid: dark ? "rgba(255,255,255,0.07)" : "rgba(20,20,60,0.07)",
      card: dark ? "#22222e" : "#ffffff",
      tooltip: {
        backgroundColor: dark ? "#2a2a38" : "#ffffff",
        borderColor: dark ? "#3a3a4c" : "#e6e6ef",
        borderWidth: 1,
        padding: [8, 12],
        textStyle: {
          color: dark ? "#e4e4f0" : "#27273a",
          fontSize: 12,
          fontFamily: "Inter Variable",
        },
        extraCssText: "border-radius:12px;box-shadow:0 12px 32px -8px rgba(0,0,0,.25);",
      },
    }),
    [dark],
  );
}

export function EChart({
  option,
  height = 300,
  onClick,
  className,
}: {
  option: EChartsOption;
  height?: number | string;
  onClick?: (params: Record<string, unknown>) => void;
  className?: string;
}) {
  const events = useMemo(
    () => (onClick ? { click: (p: Record<string, unknown>) => onClick(p) } : undefined),
    [onClick],
  );
  return (
    <ReactEChartsCore
      echarts={echarts}
      option={{ animationDuration: 400, textStyle: { fontFamily: "Inter Variable" }, ...option }}
      notMerge
      lazyUpdate
      opts={{ renderer: "svg" }}
      style={{ height, width: "100%", cursor: onClick ? "pointer" : undefined }}
      onEvents={events}
      className={className}
    />
  );
}
