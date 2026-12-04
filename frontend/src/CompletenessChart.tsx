import PlotlyCore from 'plotly.js/lib/core'
import BarChart from 'plotly.js/lib/bar'
import createPlotlyComponent from 'react-plotly.js/factory'

PlotlyCore.register([BarChart])
const Plot = createPlotlyComponent(PlotlyCore)

type Props = {
  columns: Array<{
    name: string
    missing_percent: number
    missing_count: number
  }>
}

function CompletenessChart({ columns }: Props) {
  return (
    <Plot
      data={[{
        type: 'bar',
        orientation: 'h',
        x: columns.map((column) => Number((100 - column.missing_percent).toFixed(1))),
        y: columns.map((column) => column.name),
        marker: {
          color: columns.map((column) => column.missing_count ? '#9bb7a4' : '#2c6651'),
          line: { color: '#ffffff', width: 1 },
        },
        text: columns.map((column) => `${(100 - column.missing_percent).toFixed(0)}%`),
        textposition: 'outside',
        cliponaxis: false,
        hovertemplate: '%{y}: %{x:.1f}% complete<extra></extra>',
      }]}
      layout={{
        autosize: true,
        height: Math.max(220, Math.min(44 * columns.length + 56, 440)),
        margin: { l: 112, r: 42, t: 8, b: 34 },
        paper_bgcolor: 'rgba(0,0,0,0)',
        plot_bgcolor: 'rgba(0,0,0,0)',
        font: { family: 'Inter, sans-serif', size: 14, color: '#526459' },
        xaxis: { range: [0, 112], ticksuffix: '%', showgrid: true, gridcolor: '#edf1ee', zeroline: false, fixedrange: true },
        yaxis: { autorange: 'reversed', showgrid: false, fixedrange: true, automargin: true },
        showlegend: false,
      }}
      config={{ displayModeBar: false, responsive: true }}
      useResizeHandler
      className="completeness-chart"
    />
  )
}

export default CompletenessChart
