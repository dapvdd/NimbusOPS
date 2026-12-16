/**
 * WAI-ARIA tabs keyboard pattern: ArrowLeft/ArrowRight move between tabs
 * (wrapping), Home/End jump to first/last. Returns the target index, or
 * null when the key is not a tab-navigation key.
 */
export function nextTabIndex(key: string, current: number, count: number): number | null {
  if (count <= 0) return null;
  switch (key) {
    case "ArrowRight":
      return (current + 1) % count;
    case "ArrowLeft":
      return (current - 1 + count) % count;
    case "Home":
      return 0;
    case "End":
      return count - 1;
    default:
      return null;
  }
}
