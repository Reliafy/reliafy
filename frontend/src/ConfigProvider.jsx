import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { getAppConfig } from "./api.js";
import { DEFAULT_CONFIG, settledConfig } from "./appConfig.js";
import { workManagementOn } from "./workManagement.js";

// Deployment capabilities, fetched once from the public /api/config endpoint
// (defaults and the `loaded` flag: appConfig.js).
const ConfigContext = createContext(DEFAULT_CONFIG);

export function ConfigProvider({ children }) {
  const [config, setConfig] = useState(DEFAULT_CONFIG);

  useEffect(() => {
    let cancelled = false;
    const load = (retry) =>
      getAppConfig()
        .then((c) => { if (!cancelled) setConfig(settledConfig(c)); })
        .catch(() => {
          if (cancelled) return;
          // One retry; after that settle on the defaults so routing unblocks.
          if (retry) setTimeout(() => load(false), 1500);
          else setConfig(settledConfig(null));
        });
    load(true);
    return () => { cancelled = true; };
  }, []);

  return <ConfigContext.Provider value={config}>{children}</ConfigContext.Provider>;
}

export function useAppConfig() {
  return useContext(ConfigContext);
}

// Under it the config is the active workspace's: with its own work orders turned off (`on` false),
// everything that asks useWorkManagementOn() reads them as off, as where the deployment has none.
export function WorkspaceWorkOrders({ on, children }) {
  const config = useContext(ConfigContext);
  const here = useMemo(() => (on ? config : { ...config, work_management: false }), [config, on]);
  return <ConfigContext.Provider value={here}>{children}</ConfigContext.Provider>;
}

// Whether work orders are used: this deployment has them (on unless turned off: workManagement.js)
// and, inside the app, the active workspace does (RolesProvider).
export function useWorkManagementOn() {
  return workManagementOn(useContext(ConfigContext));
}
