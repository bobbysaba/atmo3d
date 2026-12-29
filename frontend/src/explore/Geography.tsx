import type { GeoContext, GeoStyle } from "../shared/geoContext";

export function Geography({ geo, error, retry, style, change }: {
  geo: GeoContext | null; error?: string; retry?: () => void;
  style: GeoStyle | null; change: (style: GeoStyle) => void;
}) {
  if (error) return <div role="alert">Geography · {error} {retry && <button onClick={retry}>Retry</button>}</div>;
  if (!geo || !style) return <p role="status">Reading geography…</p>;
  const toggle = (kind: string, on: boolean) =>
    change({ ...style, shown: on ? [...style.shown, kind] : style.shown.filter(k => k !== kind) });
  return <fieldset className="stack" aria-label="Geography">
    <legend>Geography</legend>
    {geo.layers.filter(l=>l.available && !l.empty).map(l => <label key={l.kind}>
      <input type="checkbox" checked={style.shown.includes(l.kind)}
        onChange={e => toggle(l.kind, e.target.checked)} />
      {l.label}
    </label>)}
    {geo.supported && <>
      <label><input type="checkbox" checked={style.graticule}
        onChange={e => change({ ...style, graticule: e.target.checked })} />Lat/lon lines</label>
      <label>Line colour <input type="color" value={style.color}
        onChange={e => change({ ...style, color: e.target.value })} /></label>
      <label>Width <input type="number" min={0.5} max={4} step={0.5} value={style.width}
        onChange={e => { const w = Number(e.target.value); if (w >= 0.5 && w <= 4) change({ ...style, width: w }); }} /></label>
      {geo.misfit_km != null && <small>Projection checked against the file's lat/lon: within {geo.misfit_km.toFixed(2)} km.</small>}
    </>}
  </fieldset>;
}
