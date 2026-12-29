import { describe, expect, it } from "vitest";
import { bootState } from "./Welcome";

const reply = (status: number, body: object) => new Response(JSON.stringify(body), { status });

describe("bootState", () => {
  it("opens Explore when a dataset is open", async () => {
    expect(await bootState(reply(200, { source: "a" }))).toBe("open");
  });
  it("shows the welcome browser when the service has no dataset", async () => {
    expect(await bootState(reply(409, { detail: "Open a dataset first", welcome: true }))).toBe("welcome");
  });
  it("reports other failures", async () => {
    await expect(bootState(reply(409, { detail: "busy" }))).rejects.toThrow("busy");
    await expect(bootState(reply(500, {}))).rejects.toThrow();
  });
});
