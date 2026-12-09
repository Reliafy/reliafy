import useMediaQuery from "./useMediaQuery.js";

// True while the window is phone-width (720 px and under), following it as
// it changes. Pages that lay out differently on a phone (the asset Explorer,
// the RCM worksheet) share it.
export const PHONE_QUERY = "(max-width: 720px)";

export default function usePhone() {
  return useMediaQuery(PHONE_QUERY);
}
