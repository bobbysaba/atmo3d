import type { Field } from "./api";
import { FieldPicker } from "./FieldPicker";
import { Level } from "./Level";
import { OPS, maskText, type FillMask } from "./masks";

/** One overlay's mask: off, or field / level / comparison / threshold. Independent per overlay. */
export function MaskEditor({ mask, fields, z, nk = 1, terrain, label = "Overlay mask", change }: {
  mask?: FillMask; fields: Field[]; z?: number[]; nk?: number; terrain?: boolean; label?: string; change: (mask?: FillMask) => void;
}) {
  const f = mask && fields.find(x => x.name === mask.field);
  return <fieldset className="stack" aria-label={label}>
    <legend>Mask {mask ? "· " + maskText(mask, fields, z, nk) : "· off"}</legend>
    <div className="picked">Show only where <FieldPicker fields={fields} title={label} value={mask?.field ?? ""} off choose={field => change(field ?
      { field, k: mask?.k ?? 0, op: mask?.op ?? ">=", value: mask?.value ?? 0 } : undefined)} /></div>
    {mask && <>
      {(z ? f?.ndim === 3 : nk > 1) && <Level run={{ z, nk, terrain }} k={mask.k} name={label} set={k => change({ ...mask, k })} />}
      <label>Is
        <select value={mask.op} onChange={e => change({ ...mask, op: e.target.value as FillMask["op"] })}>
          {OPS.map(op => <option key={op} value={op}>{op}</option>)}
        </select></label>
      <label>Threshold ({f?.units || "field units"})
        <input type="number" step="any" required value={mask.value}
          onChange={e => { const v = e.target.valueAsNumber; if (Number.isFinite(v)) change({ ...mask, value: v }); }} /></label>
      <small>Hidden cells count as missing. Cells where the mask field is missing are hidden too. The colour range is unchanged.</small>
    </>}
  </fieldset>;
}
