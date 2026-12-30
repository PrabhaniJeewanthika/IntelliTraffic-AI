const zone = "Asia/Colombo";
const dateTime = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: zone,
});
const date = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: zone });
const money = new Intl.NumberFormat("en-LK", { minimumFractionDigits: 2 });

export const formatDateTime = (value: string) => dateTime.format(new Date(value));
export const formatDate = (value: string) => date.format(new Date(value));
export const formatMoney = (value: string | number) => `Rs. ${money.format(Number(value))}`;
export const formatPercent = (value: number) => `${Math.round(value * 100)}%`;

/** THREE_WHEELER -> Three wheeler */
export function humanise(code: string): string {
  const text = code.toLowerCase().replaceAll(/[_.]/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
