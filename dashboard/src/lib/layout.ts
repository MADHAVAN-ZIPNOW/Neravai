/** Fixed row sizes the paged tables and lists are fitted with. */
export const ROW_HEIGHT = 56;
export const TABLE_HEAD_HEIGHT = 40;
/** Room kept for a horizontal scrollbar under a wide table. */
export const SCROLLBAR_ALLOWANCE = 16;

/** How many items of itemHeight fit in `available` px (0 until the area has been measured). */
export function fitCount(available: number, itemHeight: number, reserved = 0): number {
  if (available <= 0) return 0;
  return Math.max(1, Math.floor((available - reserved) / itemHeight));
}
