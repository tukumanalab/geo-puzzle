export const BASE_PATH = process.env.NODE_ENV === 'production' ? '/geo-puzzle' : '';

// ピースの表示色パレット（コード順に循環して割り当てる）
export const COLOR_PALETTE = [
  '#ef4444', '#f97316', '#f59e0b', '#eab308', '#84cc16', '#22c55e',
  '#10b981', '#06b6d4', '#3b82f6', '#6366f1', '#a855f7', '#ec4899',
  '#f43f5e', '#fb923c', '#fbbf24', '#a3e635', '#34d399', '#22d3ee',
  '#60a5fa', '#818cf8', '#c084fc', '#f472b6', '#0ea5e9', '#14b8a6',
];

export function colorForIndex(i: number): string {
  return COLOR_PALETTE[i % COLOR_PALETTE.length];
}
