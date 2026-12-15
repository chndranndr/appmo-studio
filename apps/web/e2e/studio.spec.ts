import { expect, test } from "@playwright/test";

const MOCK_BLUEPRINT = {
  schema_version: "1.1",
  meta: {
    prompt: "mysterious forest ruin, indie game vibe, slightly melancholic",
    mood_tags: ["mysterious", "melancholic"],
    genre: "indie_vgm",
  },
  global: {
    key_root: "D",
    mode: "dorian",
    time_signature: { numerator: 7, denominator: 8, grouping: [2, 2, 3] },
    tempo_bpm: 108,
    num_bars: 4,
    seamless_loop: true,
    swing: 0.08,
    harmonic_spice: 0.75,
  },
  tracks: [
    {
      id: "tr_melody",
      name: "Lead Flute",
      role: "melody",
      gm_program: 73,
      channel: 0,
      polyphony: "monophonic",
      density: 0.55,
      locked: false,
      active_layers: ["exploration", "combat"],
    },
    {
      id: "tr_chords",
      name: "Rhodes Pad",
      role: "chords",
      gm_program: 4,
      channel: 1,
      polyphony: "polyphonic",
      density: 0.45,
      locked: true,
      active_layers: ["calm", "exploration", "combat"],
    },
  ],
  bars: [
    {
      bar_index: 0,
      section: "A",
      chords: [{ beat: 0, symbol: "Dm9", duration_beats: 3.5 }],
    },
    {
      bar_index: 1,
      section: "A",
      chords: [{ beat: 0, symbol: "G13", duration_beats: 3.5 }],
    },
    {
      bar_index: 2,
      section: "A",
      chords: [{ beat: 0, symbol: "Bbmaj7#11", duration_beats: 3.5 }],
    },
    {
      bar_index: 3,
      section: "A",
      chords: [{ beat: 0, symbol: "A7alt", duration_beats: 3.5 }],
    },
  ],
  mutation: null,
};

const MOCK_CANDIDATE = {
  generation_id: "gen_e2e_001",
  parent_generation_id: null,
  engine_used: "theory_symbolic_v1",
  seed: 42091,
  ppq: 480,
  total_ticks: 6720,
  scores: {
    harmony_adherence: 0.96,
    meter_adherence: 0.98,
    loop_closure: 0.95,
    anti_cliche_score: 0.88,
    overall: 0.94,
  },
  midi_url: "/v1/generations/gen_e2e_001/midi",
  tracks: [
    {
      track_id: "tr_melody",
      name: "Lead Flute",
      role: "melody",
      gm_program: 73,
      channel: 0,
      notes: [
        { pitch: 69, start_tick: 0, duration_tick: 480, velocity: 92 },
        { pitch: 72, start_tick: 480, duration_tick: 480, velocity: 88 },
      ],
    },
    {
      track_id: "tr_chords",
      name: "Rhodes Pad",
      role: "chords",
      gm_program: 4,
      channel: 1,
      notes: [
        { pitch: 50, start_tick: 0, duration_tick: 1680, velocity: 72 },
        { pitch: 57, start_tick: 0, duration_tick: 1680, velocity: 70 },
      ],
    },
  ],
};

test.describe("APPMO Studio E2E", () => {
  test("plans blueprint, generates via async SSE, and mutates unlocked track", async ({ page }) => {
    await page.route("**/health", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "ok",
          version: "1.1.0",
          planner: { provider: "openai", openai_configured: false, model: "gpt-4o-mini" },
          engines: { theory_symbolic_v1: true },
        }),
      });
    });

    await page.route("**/v1/feedback/stats", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ total_preference_pairs: 2 }),
      });
    });

    await page.route("**/v1/feedback", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ feedback_id: "fb_e2e", total_preference_pairs: 3 }),
      });
    });

    await page.route("**/v1/plan", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          blueprint: MOCK_BLUEPRINT,
          planner_source: "theory_fallback",
          anti_cliche: { passed: true, reasons: [], score: 0.91 },
        }),
      });
    });

    await page.route("**/v1/generate/async", async (route) => {
      await route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({
          job_id: "job_e2e_1",
          status: "queued",
          events_url: "/v1/jobs/job_e2e_1/events",
        }),
      });
    });

    await page.route("**/v1/jobs/job_e2e_1/events", async (route) => {
      const completedPayload = {
        job_id: "job_e2e_1",
        stage: "completed",
        progress: 1.0,
        detail: "Ready (1 candidates)",
        result: {
          job_id: "job_e2e_1",
          blueprint_id: "bp_e2e_1",
          candidates: [MOCK_CANDIDATE],
        },
      };
      const sseBody = [
        `event: generating\ndata: ${JSON.stringify({ job_id: "job_e2e_1", stage: "generating", progress: 0.5, detail: "Generating..." })}\n\n`,
        `event: completed\ndata: ${JSON.stringify(completedPayload)}\n\n`,
      ].join("");
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: sseBody,
      });
    });

    await page.route("**/v1/mutate", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...MOCK_CANDIDATE,
          generation_id: "gen_e2e_002",
          parent_generation_id: "gen_e2e_001",
          seed: 99999,
        }),
      });
    });

    await page.goto("/");

    // Header and API health badge
    await expect(page.getByText("APPMO Studio")).toBeVisible();
    await expect(page.getByText("API Online")).toBeVisible();
    await expect(page.getByText("DPO Pairs: 2")).toBeVisible();

    // Step 1: Plan Blueprint
    await page.getByRole("button", { name: "Plan Blueprint" }).click();
    await expect(page.getByText(/Blueprint ready/)).toBeVisible();
    await expect(page.locator('input[value="Dm9"]')).toBeVisible();

    // Step 2: Generate via SSE
    await page.getByRole("button", { name: /Generate/i }).click();
    await expect(page.getByText(/Generated 1 ranked multi-track candidates/)).toBeVisible();
    await expect(page.locator("canvas")).toBeVisible();

    // Step 3: Mutate unlocked track while locked track stays intact
    await page.getByRole("button", { name: /Mutate/i }).click();
    await expect(page.getByText(/locked tracks preserved 100%/)).toBeVisible();
  });

  test("allows editing chord symbol before generating and switching vertical layers", async ({ page }) => {
    await page.route("**/health", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "ok",
          version: "1.1.0",
          planner: { provider: "openai", openai_configured: false, model: "gpt-4o-mini" },
          engines: { theory_symbolic_v1: true },
        }),
      });
    });

    await page.route("**/v1/feedback/stats", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ total_preference_pairs: 0 }),
      });
    });

    await page.route("**/v1/plan", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          blueprint: MOCK_BLUEPRINT,
          planner_source: "theory_fallback",
          anti_cliche: { passed: true, reasons: [], score: 0.91 },
        }),
      });
    });

    let capturedChordSymbol: string | null = null;
    await page.route("**/v1/generate/async", async (route) => {
      const body = route.request().postDataJSON();
      capturedChordSymbol = body?.blueprint?.bars?.[0]?.chords?.[0]?.symbol ?? null;
      await route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({
          job_id: "job_e2e_2",
          status: "queued",
          events_url: "/v1/jobs/job_e2e_2/events",
        }),
      });
    });

    await page.route("**/v1/jobs/job_e2e_2/events", async (route) => {
      const completedPayload = {
        job_id: "job_e2e_2",
        stage: "completed",
        progress: 1.0,
        detail: "Ready (1 candidates)",
        result: {
          job_id: "job_e2e_2",
          blueprint_id: "bp_e2e_2",
          candidates: [MOCK_CANDIDATE],
        },
      };
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: `event: completed\ndata: ${JSON.stringify(completedPayload)}\n\n`,
      });
    });

    await page.goto("/");
    await page.getByRole("button", { name: "Plan Blueprint" }).click();

    const firstChord = page.locator('input[value="Dm9"]');
    await expect(firstChord).toBeVisible();
    await firstChord.fill("Dm11");

    await page.getByRole("button", { name: /Generate/i }).click();
    await expect(page.getByText(/Generated 1 ranked multi-track candidates/)).toBeVisible();
    expect(capturedChordSymbol).toBe("Dm11");

    // Switch vertical intensity layer to Calm
    await page.getByRole("button", { name: "Calm" }).click();
    await expect(page.getByRole("button", { name: "Calm" })).toBeVisible();
  });
});
