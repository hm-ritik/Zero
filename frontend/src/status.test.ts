import { expect, test } from "vitest";
import { summarize } from "./status";

test("reports a failed service", () => {
  expect(summarize({ database: "ok", redis: "down" })).toBe("Some services are down");
});
