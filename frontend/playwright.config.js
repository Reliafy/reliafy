// Browser smoke tests (#123): does every page open and draw? Run with
// `npm run smoke` (CONTRIBUTING.md, "Browser smoke tests"):
//
// - locally / in CI: against an auth-disabled build served by a local
//   backend (smoke/serve.mjs, started here) with the samples seeded;
// - with SMOKE_BASE_URL set: against a deployed site, read-only — the public
//   pages, the sign-in gate and the API's routes, nothing signed in.
import { defineConfig, devices } from "@playwright/test";

const deployed = process.env.SMOKE_BASE_URL?.replace(/\/+$/, "");
const port = process.env.SMOKE_PORT || "8765";
const baseURL = deployed || `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "smoke",
  // Local: the whole app. Deployed: only what works signed out.
  testMatch: deployed ? ["public.spec.js", "api.spec.js"] : ["pages.spec.js", "home.spec.js", "approvals.spec.js", "navigation.spec.js", "menuloading.spec.js", "rbd.spec.js", "firstsystem.spec.js", "actions.spec.js", "datasplit.spec.js", "uploadform.spec.js", "fitsetup.spec.js", "fieldrates.spec.js", "typedlives.spec.js", "lifetimes.spec.js", "assettree.spec.js", "assetisolation.spec.js", "assetmerge.spec.js", "treeonly.spec.js", "explorerclasses.spec.js", "exploreroverflow.spec.js", "explorerrcm.spec.js", "rcmworksheet.spec.js", "explorerfmea.spec.js", "explorerpin.spec.js", "explorerarrange.spec.js", "explorerisolate.spec.js", "explorertabfocus.spec.js", "explorerlevels.spec.js", "explorersteady.spec.js", "explorerquiet.spec.js", "explorerrowmenu.spec.js", "explorercontextmenu.spec.js", "explorerpositionmenu.spec.js", "explorertreesheet.spec.js", "explorerdelete.spec.js", "explorerreports.spec.js", "reporthandover.spec.js", "failureranking.spec.js", "explorerlsa.spec.js", "explorermaintenance.spec.js", "taskoptimise.spec.js", "explorertaskpackage.spec.js", "explorermaintenancetree.spec.js", "explorermeasurements.spec.js", "explorermodelling.spec.js", "overhaulreplace.spec.js", "modeladjust.spec.js", "modeleditfit.spec.js", "twoclocks.spec.js", "correlatedlives.spec.js", "softwaregrowth.spec.js", "trialsgrowth.spec.js", "growthtarget.spec.js", "showworking.spec.js", "rbdtreeplan.spec.js", "library.spec.js", "nswc.spec.js", "covariatebind.spec.js", "reccov.spec.js", "missions.spec.js", "missiontree.spec.js", "plainmissions.spec.js", "missionstab.spec.js", "tvc.spec.js", "rbdcalcquestions.spec.js", "rbdguarantee.spec.js", "rbdproduction.spec.js", "safetyfunction.spec.js", "deeplinks.spec.js", "workorderreadings.spec.js", "workorderneeds.spec.js", "packagepage.spec.js", "visitmoves.spec.js", "visitsmeet.spec.js", "countsfrom.spec.js", "operatingplan.spec.js", "exploreroperations.spec.js", "calendarschedules.spec.js", "nextdue.spec.js", "forecasttool.spec.js", "forecastlines.spec.js", "fleetforecast.spec.js", "explorerfit.spec.js", "explorerbasis.spec.js", "explorerrcmimport.spec.js", "explorerrcmpanel.spec.js", "explorerrcmtasks.spec.js", "pfsavedunit.spec.js", "explorersupport.spec.js", "explorerrcmstandards.spec.js", "explorerrcmstdtree.spec.js", "explorerrcmdrag.spec.js", "explorerrcmmeasure.spec.js", "explorersticky.spec.js", "signals.spec.js", "time-to-limit.spec.js", "degradation.spec.js", "joint.spec.js", "testplanning.spec.js", "modelframe.spec.js", "paramlabels.spec.js", "altextrapolation.spec.js", "notfound.spec.js", "datamodel.spec.js", "products.spec.js", "globalsearch.spec.js", "sharepage.spec.js", "maintainabilitylevels.spec.js", "phonewidth.spec.js", "typescale.spec.js", "standalonelinks.spec.js", "workspaceswitch.spec.js", "teamhandover.spec.js", "api.spec.js", "partslist.spec.js", "fleethours.spec.js", "rbdcrews.spec.js", "windowsregression.spec.js", "itemreadings.spec.js", "repairablefleet.spec.js", "reportissues.spec.js", "sheetimport.spec.js", "taskchange.spec.js", "maintenancestory.spec.js", "plans.spec.js", "maintenancecalendar.spec.js", "closeout.spec.js", "assignwork.spec.js", "jobsheets.spec.js", "stores.spec.js", "performance.spec.js", "datasetupload.spec.js", "forecastisolation.spec.js", "fracasplan.spec.js", "helplink.spec.js", "taskpanelback.spec.js", "requests.spec.js", "requestpaper.spec.js", "labels.spec.js", "whatfailed.spec.js", "jobrecord.spec.js", "legalwork.spec.js"],
  globalSetup: "./smoke/seed.js",
  fullyParallel: true,
  workers: process.env.CI ? 4 : undefined,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 10_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : [["list"], ["html", { open: "on-failure" }]],
  use: {
    baseURL,
    viewport: { width: 1280, height: 900 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } } }],
  webServer: deployed
    ? undefined
    : {
        command: "node smoke/serve.mjs",
        url: `${baseURL}/api/health`,
        timeout: 120_000,
        reuseExistingServer: !process.env.CI,
        stdout: process.env.SMOKE_SERVER_LOG ? "pipe" : "ignore",
        stderr: "pipe",
      },
});
