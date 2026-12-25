import { isDark } from './theme.js';

// Plotly and the SVG renderer both need literal colors for standalone exports.
const light = {
  background: '#ffffff', text: '#41516b', tick: '#57677e', grid: '#e5eaf2',
  axis: '#cbd5e3', zero: '#b1bfd3', hover: '#ffffff', border: '#ced8e9',
  cursors: ['#e44255', '#2467e7'],
  palette: ['#285deb', '#009987', '#e57022', '#9453d5', '#d84468', '#3286ba', '#897b16', '#324870'],
};
const dark = {
  background: '#171f2e', text: '#e4ebf6', tick: '#a5b4cc', grid: '#2c3a50',
  axis: '#485c78', zero: '#687f9c', hover: '#202b3e', border: '#485c78',
  cursors: ['#ff7081', '#75aaff'],
  palette: ['#82adff', '#40d8bf', '#ffa854', '#c798ff', '#ff7e9a', '#62c9fc', '#e6ce54', '#c1cee5'],
};

export const plotTheme = () => isDark() ? dark : light;

// Only automatic colors change with the theme. Explicit colors stay as entered.
export function lineColor({ color }: { color: number | string }) {
  return typeof color === 'number' ? plotTheme().palette[color] : color;
}
