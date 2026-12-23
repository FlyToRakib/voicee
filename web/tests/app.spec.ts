import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { type Page, expect, test } from "@playwright/test";

const script = (page: Page) => page.getByRole("textbox", { name: "Script" });
const generate = (page: Page) => page.getByRole("button", { name: "Generate", exact: true });
const player = (page: Page) => page.getByRole("region", { name: "Player" });

test.beforeEach(async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) problems.push(message.text());
  });
  (page as Page & { problems: string[] }).problems = problems;
});
test.afterEach(({ page }) => {
  expect((page as Page & { problems: string[] }).problems).toEqual([]);
});

test("write, generate, play, download, then find it in History", async ({ page }) => {
  await page.goto("/");
  await expect(generate(page)).toBeDisabled();
  await script(page).fill("A story about a lighthouse. It was tall.");
  await script(page).press("Control+Enter");
  await expect(player(page).getByText("A story about a lighthouse")).toBeVisible();
  await expect(player(page).getByRole("button", { name: "Pause" })).toBeVisible();
  await expect(page.getByText(/^Generated in \d+\.\d s$/)).toBeVisible();
  const saving = page.waitForEvent("download");
  await player(page).getByRole("button", { name: "Download" }).click();
  expect((await saving).suggestedFilename()).toBe("A story about a lighthouse. It was tall.mp3");

  await page.getByRole("link", { name: "History" }).click();
  await page.getByRole("searchbox").fill("lighthouse");
  const item = page.getByRole("listitem").filter({ hasText: "lighthouse" });
  await expect(item).toHaveCount(1);
  await expect(item.getByText(/audio\s+·\s+made in \d+\.\d s/)).toBeVisible();
  await item.getByRole("button", { name: "Rename" }).click();
  await page.getByRole("textbox", { name: "Title" }).fill("Lighthouse intro");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(item.getByText("Lighthouse intro")).toBeVisible();
  await item.getByRole("button", { name: "Edit in Studio" }).click();
  await expect(script(page)).toHaveValue("A story about a lighthouse. It was tall.");

  await page.getByRole("link", { name: "History" }).click();
  await page.getByRole("searchbox").fill("lighthouse");
  await item.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
  await expect(item).toHaveCount(0);
});

test("a long script plays early, survives a page change, then becomes a file", async ({ page }) => {
  await page.goto("/");
  await script(page).fill(Array(12).fill("SLOW line of a long script.").join("\n"));
  await generate(page).click();
  await expect(player(page).getByText("Playing while the rest is generated")).toBeVisible();
  await page.getByRole("link", { name: "Voices" }).click();
  await page.getByRole("link", { name: "Studio" }).click();
  await expect(page.getByRole("progressbar", { name: "Voiceover progress" })).toBeVisible();
  await expect(player(page).getByRole("slider", { name: "Position" })).toBeVisible();
  await expect(player(page).getByRole("button", { name: "Pause" })).toBeVisible();
});

test("cancel and failure are clear", async ({ page }) => {
  await page.goto("/");
  await script(page).fill(Array(30).fill("SLOW line.").join("\n"));
  await generate(page).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(generate(page)).toBeVisible();
  await expect(player(page)).toHaveCount(0);
  await script(page).fill("BROKEN");
  await generate(page).click();
  await expect(page.getByText("Bad")).toBeVisible({ timeout: 15_000 });
});

test("choose, favorite and mix voices", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Change voice/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("combobox", { name: "Language" }).click();
  await page.getByRole("option", { name: "British English" }).click();
  await dialog.getByRole("radio", { name: "Male", exact: true }).click();
  await expect(dialog.getByRole("listitem")).toHaveCount(4);
  await dialog.getByRole("button", { name: "Add to favorites" }).first().click();
  await dialog.getByRole("button", { name: /Use George/ }).click();
  await expect(page.getByRole("button", { name: "Change voice. Current voice: George" })).toBeVisible();

  await page.getByRole("link", { name: "Voices" }).click();
  await page.getByRole("button", { name: "Favorites", exact: true }).click();
  await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(1);
  await page.getByRole("radio", { name: "Mix two voices" }).click();
  await page.getByRole("button", { name: "Hear the mixed voice" }).click();
  await expect(page.getByRole("button", { name: "Stop the mixed voice" })).toBeVisible();
  await page.getByRole("button", { name: "Use this mix" }).click();
  await page.getByRole("link", { name: "Studio" }).click();
  await expect(page.getByRole("button", { name: /Current voice: George 50% \+ Bella 50%/ })).toBeVisible();
});

test("settings are kept, and presets bring them back", async ({ page }) => {
  await page.goto("/");
  await script(page).fill("Kept draft");
  const speed = page.getByRole("slider", { name: "Speed" });
  await speed.press("Home");
  await expect(page.getByText("0.50x")).toBeVisible();
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("textbox", { name: "Preset name" }).fill("Slow read");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("button", { name: /^Slow read/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Reset to 1.04x" }).click();
  await page.reload();
  await expect(script(page)).toHaveValue("Kept draft");
  await expect(page.getByText("1.04x")).toBeVisible();
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("button", { name: /^Slow read/ }).click();
  await expect(page.getByText("0.50x")).toBeVisible();
});

test("warns when Kokoro cannot read the language", async ({ page }) => {
  await page.goto("/");
  await script(page).fill("আমি বাংলায় কথা বলি");
  await expect(page.getByText("Kokoro cannot read Bangla")).toBeVisible();
  await script(page).fill("नमस्ते, आप कैसे हैं");
  await expect(page.getByText("Choose a Hindi voice")).toBeVisible();
});

test("batch from a CSV, with download", async ({ page }) => {
  await page.goto("/batch");
  const csv =
    '\ufefftitle,text,voice,speed\nIntro,"Hello, and\nwelcome ""home""",am_puck,1.2\nOutro,Goodbye,,\n,,,\n';
  await page.getByLabel("Import a file").setInputFiles({
    name: "scripts.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(csv),
  });
  await expect(page.getByRole("textbox", { name: "Script of item 1" })).toHaveValue(
    'Hello, and\nwelcome "home"',
  );
  await expect(page.getByText("Puck, 1.2x")).toBeVisible();
  await page.getByRole("button", { name: "Generate 2 voiceovers" }).click();
  await expect(page.getByText("2 voiceovers ready")).toBeVisible();
  const saving = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download all" }).click();
  expect((await saving).suggestedFilename()).toBe("voicee-batch.zip");
  await page.getByRole("button", { name: "Play Intro" }).click();
  await expect(player(page).getByText("Intro")).toBeVisible();
});

test("realtime test speaks and can be interrupted", async ({ page }) => {
  await page.goto("/api");
  await page.getByRole("button", { name: "Speak live" }).click();
  await expect(page.getByText(/First audio arrived after \d+ ms/)).toBeVisible();
  await page.getByRole("button", { name: "Interrupt" }).click();
  await expect(page.getByRole("button", { name: "Speak live" })).toBeEnabled();
});

test("pronunciation and API keys", async ({ page }) => {
  await page.goto("/settings");
  await page.getByRole("textbox", { name: "Word" }).fill("GIF");
  await page.getByRole("textbox", { name: "Say it like" }).fill("jif");
  await page.getByRole("button", { name: "Add" }).click();
  await expect(page.getByText("GIF sounds like jif")).toBeVisible();
  await page.getByRole("button", { name: "Delete GIF" }).click();
  await expect(page.getByText("GIF sounds like jif")).toHaveCount(0);

  await page.getByRole("link", { name: "API" }).click();
  await page.getByRole("button", { name: "Create key" }).click();
  await page.getByRole("textbox", { name: "Name" }).fill("Caller");
  await page.getByRole("dialog").getByRole("button", { name: "Create key" }).click();
  await expect(page.getByRole("textbox", { name: "New API key" })).toHaveValue(/^vk_/);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Delete Caller" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("Speech only")).toHaveCount(0);
});

test("a protected server asks for a key, then everything works", async ({ page }) => {
  const python =
    process.platform === "win32" ? "../server/.venv/Scripts/python.exe" : "../server/.venv/bin/python";
  const env = { ...process.env, VOICEE_DATA_DIR: "test-results/data-8898" };
  const key = execFileSync(python, ["-m", "voicee", "create-key", "Test", "--role", "admin"], { env })
    .toString()
    .trim();
  await page.goto("http://127.0.0.1:8898/");
  await page.getByLabel("Admin key").fill("vk_wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("That key is not valid")).toBeVisible();
  await page.getByLabel("Admin key").fill(key);
  await page.getByRole("button", { name: "Sign in" }).click();
  await script(page).fill("Protected audio.");
  await generate(page).click();
  await expect(player(page).getByRole("button", { name: "Pause" })).toBeVisible();
  const saving = page.waitForEvent("download");
  await player(page).getByRole("button", { name: "Download" }).click();
  expect(readFileSync(await (await saving).path()).length).toBeGreaterThan(1000);
  await page.getByRole("link", { name: "API" }).click();
  await page.getByRole("button", { name: "Speak live" }).click();
  await expect(page.getByText(/First audio arrived/)).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`fits a phone, ${scheme}`, async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await page.emulateMedia({ colorScheme: scheme });
    for (const path of ["/", "/batch", "/voices", "/history", "/api", "/settings"]) {
      await page.goto(path);
      await page.waitForTimeout(250);
      const extra = await page
        .getByRole("main")
        .evaluate((el) => el.scrollWidth - el.clientWidth + document.body.scrollWidth - innerWidth);
      expect(extra, path).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `test-results/phone-${scheme}${path.replace("/", "-")}.png` });
    }
  });
}
