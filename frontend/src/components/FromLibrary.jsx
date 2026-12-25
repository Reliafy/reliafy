import { Link } from "react-router-dom";
import { libraryPath } from "../libraries.js";

// A copy made from a library (Use this data / Use this model) says where it came from, quietly:
// "From the library <name> (version n)". ``from``: the item's ``from_library``. ``open``: the item's
// ``library_open``, whether this reader can open that library: no link when they can't. A copy in a team often
// comes from one member's private library, and its name can be another client's: the server sends it only to
// those who can open the library, and ``private`` or ``deleted`` to the rest.
export default function FromLibrary({ from, open = false, className = "" }) {
  if (!from) return null;
  const said = from.private ? "From a private library" : from.deleted ? "From a library that was deleted" : null;
  const name = from.library_name || "a library";
  return (
    <p className={"from-library text-muted sm" + (className ? ` ${className}` : "")}>
      {said || <>From the library {open ? <Link to={libraryPath(from.library_id)}>{name}</Link> : name}{from.version ? ` (version ${from.version})` : ""}</>}
    </p>
  );
}
