import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { checkSheet, family, panelFamilies, parseEntry, parseSheet } from "../skills/setup-research/scripts/t3-sheet.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const MODELS_JSON = JSON.parse(readFileSync(join(ROOT, "models.json"), "utf8"));
const T3_SHEET_MJS = join(ROOT, "skills/setup-research/scripts/t3-sheet.mjs");
const READ_SHEET_SH = join(ROOT, "skills/setup-research/scripts/read-sheet.sh");
const SESSION_START_SH = join(ROOT, "hooks/session-start.sh");
const SESSION_CONTEXT = readFileSync(join(ROOT, "hooks/session-start-context.md"), "utf8").trimEnd();

const CATALOG = {
  providers: [
    {
      providerInstanceId: "claudeAgent",
      canRunChildTask: true,
      models: [
        { id: "claude-opus-5-5", options: [{ id: "effort", values: ["low", "medium", "high", "xhigh"] }] },
        { id: "claude-fable-5-2", options: [{ id: "effort", values: ["low", "medium", "high", "xhigh"] }] },
        { id: "claude-sonnet-5-5", options: [{ id: "effort", values: ["low", "medium", "high", "xhigh"] }] },
      ],
    },
    {
      providerInstanceId: "antigravity",
      canRunChildTask: true,
      models: [
        { id: "gemini-4-neon", options: [{ id: "thought_level", values: ["low", "medium", "high", "xhigh"] }] },
      ],
    },
    {
      providerInstanceId: "opencode",
      canRunChildTask: true,
      models: [
        { id: "openrouter/gpt-6-1", options: [{ id: "reasoningEffort", values: ["low", "medium", "high", "xhigh"] }] },
      ],
    },
    {
      providerInstanceId: "blocked",
      canRunChildTask: false,
      constraints: ["cannot spawn"],
      models: [{ id: "claude-opus-5-5", options: [] }],
    },
  ],
};

const VALID_SHEET = `# rstack model configuration (T3).
# defaults: 1
# budget: large (xhigh)
analysis and code: claudeAgent/claude-opus-5-5 effort=high
hardest analysis: claudeAgent/claude-opus-5-5 effort=xhigh
judgment and prose: claudeAgent/claude-opus-5-5 effort=xhigh
critics: claudeAgent/claude-opus-5-5 effort=xhigh
literature workers: claudeAgent/claude-opus-5-5 effort=high
routine: claudeAgent/claude-sonnet-5-5 effort=medium
swarm workers: claudeAgent/claude-opus-5-5 effort=high
arena runners: claudeAgent/claude-fable-5-2 effort=high, claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh
arena cross-judge pool: claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh
interrogate reviewers: claudeAgent/claude-fable-5-2 effort=high, claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh
session hook: on
`;

function withTempDir(fn) {
  const dir = mkdtempSync(join(tmpdir(), "rstack-t3-test-"));
  try {
    return fn(dir);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

function cleanHookEnv(overrides = {}) {
  const env = { ...process.env };
  for (const key of [
    "T3CODE_THREAD_ID",
    "T3_ACP_MCP_ENDPOINT",
    "CLAUDE_CODE_ENTRYPOINT",
    "CODEX_INTERNAL_ORIGINATOR_OVERRIDE",
    "GEMINI_HOME",
    "XDG_CONFIG_HOME",
    "CLAUDE_CONFIG_DIR",
    "CODEX_HOME",
    "CLAUDE_PLUGIN_ROOT",
    "PLUGIN_ROOT",
  ]) {
    delete env[key];
  }
  return { ...env, ...overrides };
}

test("models.json structure and self-consistency with t3-sheet.mjs", () => {
  assert.deepEqual(
    MODELS_JSON.roles.map((r) => r.role),
    [
      "analysis and code",
      "hardest analysis",
      "judgment and prose",
      "critics",
      "literature workers",
      "routine",
      "swarm workers",
      "arena runners",
      "arena cross-judge pool",
      "interrogate reviewers",
    ],
  );
  assert.deepEqual(MODELS_JSON.retired, []);
  for (const role of MODELS_JSON.roles) {
    assert.ok(role.tier in MODELS_JSON.tiers, `missing tier ${role.tier}`);
    const entries = [MODELS_JSON.tiers[role.tier]].flat().map(parseEntry);
    if (Array.isArray(MODELS_JSON.tiers[role.tier])) {
      assert.ok(panelFamilies(entries).size >= 2, `tier ${role.tier} needs >=2 families`);
    }
  }
  // Empty sheet validates every omitted role against tier defaults.
  const problems = checkSheet([], {
    roles: MODELS_JSON.roles,
    defaults: MODELS_JSON.tiers,
    catalog: CATALOG,
    retired: MODELS_JSON.retired,
  });
  assert.deepEqual(problems, []);
});

test("t3-sheet.mjs parses entries, families, and validates sheets", () => {
  assert.deepEqual(parseEntry("opencode/openrouter/gpt-6-1 reasoningEffort=high"), {
    providerInstanceId: "opencode",
    model: "openrouter/gpt-6-1",
    options: Object.assign(Object.create(null), { reasoningEffort: "high" }),
  });
  assert.equal(parseEntry("inherit-parent"), null);
  assert.equal(parseEntry("auto"), null);
  assert.throws(() => parseEntry("auto effort=high"), /takes no options/);
  assert.equal(family("claude-fable-5-2"), "claude-fable");
  assert.equal(family("openrouter/gpt-6-1"), "gpt");

  const check = (md, catalog = CATALOG) =>
    checkSheet(parseSheet(md), {
      roles: MODELS_JSON.roles,
      defaults: MODELS_JSON.tiers,
      catalog,
      retired: MODELS_JSON.retired,
    });

  assert.deepEqual(check(VALID_SHEET), []);
  assert.deepEqual(
    check(`
analysis and code: inherit-parent
swarm workers: auto
arena runners: inherit-parent, claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh
session hook: off
`),
    [],
  );

  // Unknown role reports rstack-specific error.
  assert.match(check("unknown role: auto")[0], /"unknown role" is not an rstack role/);
  assert.match(check("session hook: maybe")[0], /session hook: "maybe" is not on or off/);

  // Invalid provider, model, option, and value.
  assert.match(check("critics: missing/claude-opus-5-5")[0], /no provider instance "missing"/);
  assert.match(check("critics: blocked/claude-opus-5-5")[0], /cannot run child tasks/);
  assert.match(check("critics: claudeAgent/no-such-model")[0], /does not list model "no-such-model"/);
  assert.match(check("critics: claudeAgent/claude-opus-5-5 bogus=high")[0], /no option "bogus"/);
  assert.match(check("critics: claudeAgent/claude-opus-5-5 effort=max")[0], /effort=max is not one of/);

  // Duplicate targets, single-entry role given a list, and <2 panel families.
  assert.match(
    check("arena runners: claudeAgent/claude-opus-5-5 effort=high, claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh")[0],
    /lists the same target twice/,
  );
  assert.match(
    check("critics: claudeAgent/claude-opus-5-5 effort=high, antigravity/gemini-4-neon thought_level=xhigh")[0],
    /takes one entry, not a list/,
  );
  assert.match(
    check("arena runners: claudeAgent/claude-opus-5-5 effort=high, claudeAgent/claude-sonnet-5-5 effort=high")[0],
    /at least two model families.*got claude/,
  );
  assert.match(
    check("arena runners: inherit-parent, claudeAgent/claude-opus-5-5 effort=high")[0],
    /at least two model families/,
  );

  // Omitted role validated against tier default fails when catalog lacks default.
  const claudeOnlyCatalog = { providers: [CATALOG.providers[0]] };
  const omittedErrors = check("analysis and code: claudeAgent/claude-opus-5-5 effort=high\n", claudeOnlyCatalog);
  assert.ok(omittedErrors.some((e) => e.includes("arena runners (no line, tier default)") && e.includes('no provider instance "antigravity"')));
});

test("t3-sheet.mjs CLI exit codes 0 and 1", () => {
  withTempDir((dir) => {
    const catPath = join(dir, "catalog.json");
    const goodPath = join(dir, "good.md");
    const badPath = join(dir, "bad.md");
    writeFileSync(catPath, JSON.stringify(CATALOG));
    writeFileSync(goodPath, VALID_SHEET);
    writeFileSync(badPath, "not a role line\n");

    const ok = spawnSync(process.execPath, [T3_SHEET_MJS, goodPath, catPath], { encoding: "utf8" });
    assert.equal(ok.status, 0, ok.stderr);
    assert.match(ok.stdout, /^ok:/);

    const fail = spawnSync(process.execPath, [T3_SHEET_MJS, badPath, catPath], { encoding: "utf8" });
    assert.equal(fail.status, 1);
    assert.match(fail.stdout, /line 1: not a "<role>: <value>" line/);
  });
});

test("read-sheet.sh decodes UTF-8, UTF-8 BOM, CRLF, and UTF-16LE", () => {
  withTempDir((dir) => {
    const sample = "# budget: large (xhigh)\ncritics: claudeAgent/claude-opus-5-5 effort=high";
    const expected = `${sample}\n`;

    const utf8Path = join(dir, "utf8.md");
    writeFileSync(utf8Path, sample, "utf8");
    assert.equal(spawnSync("sh", [READ_SHEET_SH, utf8Path], { encoding: "utf8" }).stdout, expected);

    const bomCrlfPath = join(dir, "bom-crlf.md");
    const bom = Buffer.from([0xef, 0xbb, 0xbf]);
    writeFileSync(bomCrlfPath, Buffer.concat([bom, Buffer.from(sample.replace(/\n/g, "\r\n"), "utf8")]));
    assert.equal(spawnSync("sh", [READ_SHEET_SH, bomCrlfPath], { encoding: "utf8" }).stdout, expected);

    const utf16Path = join(dir, "utf16le.md");
    const u16bom = Buffer.from([0xff, 0xfe]);
    const u16body = Buffer.from(sample.replace(/\n/g, "\r\n"), "utf16le");
    writeFileSync(utf16Path, Buffer.concat([u16bom, u16body]));
    assert.equal(spawnSync("sh", [READ_SHEET_SH, utf16Path], { encoding: "utf8" }).stdout, expected);
  });
});

test("hooks/session-start.sh handles non-T3, T3 runtimes, off flag, and sheet precedence", () => {
  withTempDir((dir) => {
    const home = join(dir, "home");
    const xdg = join(dir, "xdg");
    const claudeDir = join(dir, "claude");
    const codexDir = join(dir, "codex");
    mkdirSync(home, { recursive: true });
    mkdirSync(join(xdg, "t3-rstack"), { recursive: true });
    mkdirSync(join(claudeDir, "rules"), { recursive: true });
    mkdirSync(codexDir, { recursive: true });

    const run = (runtime, extraEnv = {}, extraArgs = []) =>
      spawnSync("sh", [SESSION_START_SH, runtime, ...extraArgs], {
        encoding: "utf8",
        env: cleanHookEnv({
          HOME: home,
          XDG_CONFIG_HOME: xdg,
          CLAUDE_CONFIG_DIR: claudeDir,
          CODEX_HOME: codexDir,
          CLAUDE_PLUGIN_ROOT: ROOT,
          PLUGIN_ROOT: ROOT,
          ...extraEnv,
        }),
      });

    // Non-T3: silent for claude/codex, {} for antigravity/devin.
    assert.equal(run("claude").stdout, "");
    assert.equal(run("codex").stdout, "");
    assert.equal(run("antigravity").stdout.trim(), "{}");
    assert.equal(run("devin").stdout.trim(), "{}");

    // Fallback to $CLAUDE_CONFIG_DIR/rules/t3-rstack-models.md when XDG sheet is missing.
    const claudeSheet = join(claudeDir, "rules/t3-rstack-models.md");
    writeFileSync(
      claudeSheet,
      "# budget: medium (high)\n# extra comment omitted\n\ncritics: claudeAgent/claude-opus-5-5 effort=high\nsession hook: on\n",
    );

    const claudeFallback = run("claude", { T3CODE_THREAD_ID: "thread-1", CLAUDE_CODE_ENTRYPOINT: "t3-code" });
    assert.equal(claudeFallback.status, 0, claudeFallback.stderr);
    assert.ok(claudeFallback.stdout.startsWith(SESSION_CONTEXT));
    assert.match(claudeFallback.stdout, new RegExp(`Model sheet \\(${claudeSheet.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\):`));
    assert.match(claudeFallback.stdout, /# budget: medium \(high\)/);
    assert.match(claudeFallback.stdout, /critics: claudeAgent\/claude-opus-5-5 effort=high/);
    assert.doesNotMatch(claudeFallback.stdout, /extra comment omitted/);
    assert.doesNotMatch(claudeFallback.stdout, /session hook:/);

    // $XDG_CONFIG_HOME/t3-rstack/models.md takes precedence over host fallback.
    const xdgSheet = join(xdg, "t3-rstack/models.md");
    writeFileSync(xdgSheet, VALID_SHEET);

    const codexOut = run("codex", { CODEX_INTERNAL_ORIGINATOR_OVERRIDE: "T3 Code" });
    assert.equal(codexOut.status, 0, codexOut.stderr);
    assert.ok(codexOut.stdout.startsWith(SESSION_CONTEXT));
    assert.match(codexOut.stdout, new RegExp(`Model sheet \\(${xdgSheet.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\):`));
    assert.match(codexOut.stdout, /# defaults: 1/);

    // Antigravity returns valid JSON with injectSteps[0].systemMessage.systemMessage.
    const agOut = run("antigravity", { GEMINI_HOME: "/tmp/t3/providers/antigravity/default" });
    assert.equal(agOut.status, 0, agOut.stderr);
    const agJson = JSON.parse(agOut.stdout);
    const agMsg = agJson.injectSteps[0].systemMessage.systemMessage;
    assert.ok(agMsg.includes("You have `t3-rstack`, `rstack` for T3 Code."));
    assert.ok(agMsg.includes("more than 2 independent works"));
    assert.ok(agMsg.includes(`Model sheet (${xdgSheet}):`));
    assert.ok(agMsg.includes("routine: claudeAgent/claude-sonnet-5-5 effort=medium"));
    assert.ok(agMsg.includes("critics: claudeAgent/claude-opus-5-5 effort=xhigh"));

    // Devin returns valid JSON with hookSpecificOutput.additionalContext.
    const devinOut = run("devin", { T3_ACP_MCP_ENDPOINT: "http://127.0.0.1:9999" });
    assert.equal(devinOut.status, 0, devinOut.stderr);
    const devinJson = JSON.parse(devinOut.stdout);
    assert.equal(devinJson.hookSpecificOutput.hookEventName, "SessionStart");
    assert.ok(devinJson.hookSpecificOutput.additionalContext.includes(`Model sheet (${xdgSheet}):`));

    // session hook: off suppresses injection.
    writeFileSync(xdgSheet, VALID_SHEET.replace("session hook: on", "session hook: off"));
    assert.equal(run("claude", { T3CODE_THREAD_ID: "thread-1" }).stdout, "");
    assert.equal(run("antigravity", { GEMINI_HOME: "/tmp/t3/providers/antigravity/default" }).stdout.trim(), "{}");
    assert.equal(run("devin", { T3_ACP_MCP_ENDPOINT: "http://127.0.0.1:9999" }).stdout.trim(), "{}");
  });
});
