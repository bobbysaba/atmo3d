import { Grip } from "./Shell";
import { SECTIONS, sectionOf, type Part } from "./inspectorCards";

export type ViewButton = { key: string; label: string; on: boolean; choose: () => void };

/** The inspector's sticky head: Export, Settings and placement, one button per view on
 * screen, then the shown view's tabs or the name of the tool the rail opened. choose(card)
 * is App's reveal. */
export function InspectorHead({ shown, toolName, choose, views, parts, part, setPart, pinned, left, dock, pin, close }: {
  shown: string; toolName?: string; choose: (card: string) => void;
  views: ViewButton[]; parts: Part[]; part: string; setPart: (key: string) => void;
  pinned: boolean; left: boolean; dock: () => void; pin: () => void; close: () => void;
}) {
  const section = sectionOf(shown);
  return <div className="side-head">
    {!pinned && <Grip />}
    <div className="side-cards" role="group" aria-label="Export and settings">
      {SECTIONS.map(([card, label]) => <button key={card} aria-pressed={shown === card} onClick={() => choose(card)}>{label}</button>)}
    </div>
    <button title={"Move the inspector to the " + (left ? "right" : "left")} onClick={dock}>{left ? "Right" : "Left"}</button>
    <button onClick={pin}>{pinned ? "Float" : "Pin"}</button>
    <button aria-label="Close inspector" onClick={close}>×</button>
    <div className="sections views-row" role="group" aria-label="View to edit">
      {views.map(v => <button key={v.key} aria-pressed={section === "views" && v.on} onClick={v.choose}>{v.label}</button>)}
    </div>
    {section === "views" && <div className="parts" role="group" aria-label="View settings">
      {parts.map(p => <button key={p.key} aria-pressed={part === p.key} onClick={() => setPart(p.key)}>
        {p.label}{!!p.note && <small> {p.note}</small>}</button>)}
    </div>}
    {section === "tools" && <strong className="tool-name">{toolName}</strong>}
  </div>;
}
