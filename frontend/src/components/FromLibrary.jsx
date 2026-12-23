import { Link } from "react-router-dom";
import { libraryPath } from "../libraries.js";

// A copy made from a library (Use this data / Use this model) says where it came from, quietly:
// "From the library <name> (version n)". ``from``: the item's ``from_library``. ``open``: the item's
// ``library_open``, whether this reader can open that library (a copy in a team often comes from one member's
// private one): no link when they can't.
export default function FromLibrary({ from, open = false, className = "" }) {
  if (!from?.library_id) return null;
  return (
    <p className={"from-library text-muted sm" + (className ? ` ${className}` : "")}>
      From the library {open ? <Link to={libraryPath(from.library_id)}>{from.library_name || "a library"}</Link> : from.library_name || "a library"}
      {from.version ? ` (version ${from.version})` : ""}
    </p>
  );
}
