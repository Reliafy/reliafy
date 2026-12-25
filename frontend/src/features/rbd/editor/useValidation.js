// The diagram's check against the backend: run a moment after each change, the latest wins.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { validateRbd } from "../../../api.js";
import { graphSignature } from "../../../components/RbdValidation.jsx";

// ``rebasing``: a diagram just loaded is waiting for its snapshot (useDiagramHistory).
export default function useValidation({ calcNodes, edges, rbdUnit, repairable, ccfGroups, costsField, rebasing }) {
  const [validation, setValidation] = useState(null);
  const [validating, setValidating] = useState(false);
  const [checkedSig, setCheckedSig] = useState(null);
  // Validate the current diagram against the backend (RePyability). A
  // position-independent signature lets us flag the result as stale once the
  // diagram changes.
  const sig = useMemo(
    () => graphSignature({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }),
    [calcNodes, edges, rbdUnit, repairable, ccfGroups, costsField]
  );
  const validationStale = validation != null && sig !== checkedSig;
  // Validation: one check at a time, the latest wins (an answer for an older diagram that comes
  // back late is dropped).
  const checkSeq = useRef(0);
  const runValidate = useCallback(async () => {
    checkSeq.current += 1;
    const mine = checkSeq.current;
    setValidating(true);
    try {
      const v = await validateRbd({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField });
      if (mine !== checkSeq.current) return v;
      setValidation(v);
      setCheckedSig(graphSignature({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }));
      return v;
    } catch (err) {
      if (mine !== checkSeq.current) return null;
      const v = {
        valid: false,
        analytic: false,
        can_calculate: false,
        errors: [err.message],
        warnings: [],
        non_analytic_nodes: {},
      };
      setValidation(v);
      setCheckedSig(graphSignature({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }));
      return v;
    } finally {
      if (mine === checkSeq.current) setValidating(false);
    }
  }, [calcNodes, edges, rbdUnit, repairable, ccfGroups, costsField]);
  // The check runs by itself a moment after each change (there's no Validate button).
  const runValidateRef = useRef(runValidate);
  runValidateRef.current = runValidate;
  useEffect(() => {
    if (rebasing || (validation != null && sig === checkedSig)) return undefined;
    const t = setTimeout(() => runValidateRef.current(), 800);
    return () => clearTimeout(t);
  }, [sig, checkedSig, rebasing]); // eslint-disable-line react-hooks/exhaustive-deps

  return { validation, validating, validationStale, runValidate };
}
