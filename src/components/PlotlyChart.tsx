import { useEffect, useRef } from 'react';
import Plotly from 'plotly.js-dist-min';

interface PlotlyChartProps {
  figure: { data?: Plotly.Data[]; layout?: Partial<Plotly.Layout> } | null | undefined;
  height?: number;
  darkMode?: boolean;
}

export function PlotlyChart({ figure, height = 320, darkMode = false }: PlotlyChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !figure || !figure.data) return;

    const textColor = darkMode ? '#E2E8F0' : '#1E293B';
    const gridColor = darkMode ? 'rgba(148,163,184,0.14)' : 'rgba(15,23,42,0.08)';

    const layout: Partial<Plotly.Layout> = {
      ...(figure.layout || {}),
      height,
      autosize: true,
      paper_bgcolor: 'rgba(0,0,0,0)',
      plot_bgcolor: 'rgba(0,0,0,0)',
      font: {
        family: 'DM Sans, sans-serif',
        size: 12,
        color: textColor,
      },
      xaxis: {
        ...(figure.layout?.xaxis || {}),
        gridcolor: gridColor,
        zerolinecolor: gridColor,
      },
      yaxis: {
        ...(figure.layout?.yaxis || {}),
        gridcolor: gridColor,
        zerolinecolor: gridColor,
      },
    };

    Plotly.newPlot(el, figure.data, layout, { responsive: true, displaylogo: false });

    const onResize = () => {
      if (containerRef.current) {
        Plotly.Plots.resize(containerRef.current);
      }
    };
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      if (containerRef.current) {
        Plotly.purge(containerRef.current);
      }
    };
  }, [figure, height, darkMode]);

  return <div ref={containerRef} className="w-full" style={{ minHeight: height }} />;
}
