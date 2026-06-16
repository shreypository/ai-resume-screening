import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, setAuthToken } from "./client.js";

/** Capture the last fetch call so we can assert URL + body shape. */
function mockFetch(responseBody = {}) {
  const fn = vi.fn(async () => ({
    ok: true,
    status: 200,
    json: async () => responseBody,
  }));
  global.fetch = fn;
  return fn;
}

const lastCall = (fn) => fn.mock.calls[fn.mock.calls.length - 1];

describe("phase 5 api client methods", () => {
  beforeEach(() => setAuthToken("tok"));
  afterEach(() => vi.restoreAllMocks());

  it("compareCandidates POSTs evaluation_ids", async () => {
    const fn = mockFetch({ count: 0 });
    await api.compareCandidates("job1", ["a", "b"]);
    const [url, opts] = lastCall(fn);
    expect(url).toContain("/jobs/job1/compare");
    expect(opts.method).toBe("POST");
    expect(JSON.parse(opts.body)).toEqual({ evaluation_ids: ["a", "b"] });
  });

  it("explainRanking POSTs both ids", async () => {
    const fn = mockFetch({});
    await api.explainRanking("job1", "a", "b");
    const [url, opts] = lastCall(fn);
    expect(url).toContain("/jobs/job1/explain-ranking");
    expect(JSON.parse(opts.body)).toEqual({ evaluation_id_a: "a", evaluation_id_b: "b" });
  });

  it("getAnalytics and getInsights GET the right urls", async () => {
    const fn = mockFetch({});
    await api.getAnalytics("job1");
    expect(lastCall(fn)[0]).toContain("/jobs/job1/analytics");
    await api.getInsights("job1");
    expect(lastCall(fn)[0]).toContain("/jobs/job1/insights");
  });

  it("getSkillGap GETs the evaluation skill-gap url", async () => {
    const fn = mockFetch({});
    await api.getSkillGap("ev1");
    expect(lastCall(fn)[0]).toContain("/evaluations/ev1/skill-gap");
  });

  it("askChat POSTs the question and sends auth header", async () => {
    const fn = mockFetch({ answer: { content: "hi" } });
    await api.askChat("ev1", "Summarize this candidate");
    const [url, opts] = lastCall(fn);
    expect(url).toContain("/evaluations/ev1/chat");
    expect(opts.method).toBe("POST");
    expect(JSON.parse(opts.body)).toEqual({ question: "Summarize this candidate" });
    expect(opts.headers.Authorization).toBe("Bearer tok");
  });

  it("getChat GETs the history url", async () => {
    const fn = mockFetch([]);
    await api.getChat("ev1");
    expect(lastCall(fn)[0]).toContain("/evaluations/ev1/chat");
    expect(lastCall(fn)[1].method ?? "GET").toBe("GET");
  });
});

describe("phase 6 api client methods", () => {
  beforeEach(() => setAuthToken("tok"));
  afterEach(() => vi.restoreAllMocks());

  it("searchCandidates encodes the query and pagination", async () => {
    const fn = mockFetch({ results: [] });
    await api.searchCandidates("fastapi & docker", { limit: 5, offset: 10 });
    const url = lastCall(fn)[0];
    expect(url).toContain("/candidates/search?q=fastapi%20%26%20docker");
    expect(url).toContain("limit=5");
    expect(url).toContain("offset=10");
  });

  it("similarCandidates GETs the similar url with limit", async () => {
    const fn = mockFetch({ results: [] });
    await api.similarCandidates("ev1", 7);
    expect(lastCall(fn)[0]).toContain("/evaluations/ev1/similar?limit=7");
  });

  it("globalChat POSTs the question", async () => {
    const fn = mockFetch({ answer: "x" });
    await api.globalChat("Who knows Kafka?");
    const [url, opts] = lastCall(fn);
    expect(url).toContain("/search/chat");
    expect(opts.method).toBe("POST");
    expect(JSON.parse(opts.body)).toEqual({ question: "Who knows Kafka?" });
  });

  it("createShortlist POSTs name and query", async () => {
    const fn = mockFetch({ id: "s1" });
    await api.createShortlist("Backend Engineers", "fastapi docker");
    const [url, opts] = lastCall(fn);
    expect(url).toContain("/shortlists");
    expect(JSON.parse(opts.body)).toEqual({ name: "Backend Engineers", query: "fastapi docker" });
  });

  it("getShortlist GETs with limit", async () => {
    const fn = mockFetch({ results: [] });
    await api.getShortlist("s1", 20);
    expect(lastCall(fn)[0]).toContain("/shortlists/s1?limit=20");
  });

  it("listShortlists GETs the collection", async () => {
    const fn = mockFetch([]);
    await api.listShortlists();
    expect(lastCall(fn)[0]).toContain("/shortlists");
  });

  it("deleteShortlist issues a DELETE", async () => {
    const fn = mockFetch(null);
    await api.deleteShortlist("s1");
    const [url, opts] = lastCall(fn);
    expect(url).toContain("/shortlists/s1");
    expect(opts.method).toBe("DELETE");
  });
});
