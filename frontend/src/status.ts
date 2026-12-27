export type Health = Record<string, string>;

export const summarize = (h: Health) =>
  Object.values(h).every((v) => v === "ok") ? "All services are running" : "Some services are down";
