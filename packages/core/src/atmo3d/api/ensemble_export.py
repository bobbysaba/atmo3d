"""Native-resolution ensemble map downloads."""
import json

import numpy as np


def netcdf(head, arrays, members, outputs, matched, options, events, subset, region_box, minimum_percent):
    import xarray as xr

    layer = head["layers"][0]
    data = dict(arrays)
    offsets = options["offsets"]
    samples = {m.run.path: indices for m, indices in matched}
    records = []
    for i, (member, mt) in enumerate(zip(members, outputs)):
        run = member.run
        indices = samples.get(run.path, ())
        record = dict(path=run.path, matched_seconds=None if mt is None else float(run.times[mt]),
                      sample_seconds=[float(run.times[j]) for j in indices])
        if events is not None:
            record["event_seconds"] = float(run.times[events[i]])
        if offsets is not None:
            record["source_offsets_ij"] = [offsets[run.path][j] for j in indices]
        if options["decisions"] is not None:
            record.update(options["decisions"][i])
        records.append(record)

    attrs = dict(model=members[0].run.model, field=layer["field"], statistic=options["stat"],
                 model_time_seconds=head["time"], minimum_members=options["minimum"],
                 alignment="storm-centered" if offsets is not None else "model grid",
                 members_json=json.dumps(records, allow_nan=False))
    if isinstance(layer["k"], str) and layer.get("level_text"):
        attrs["level"] = layer["level_text"]
    elif layer["z"] is not None:
        attrs.update(level_index=layer["k"], level_km=layer["z"])
    if minimum_percent is not None:
        attrs["minimum_percent"] = minimum_percent
    if subset:
        attrs["subset_json"] = json.dumps(json.loads(subset), ensure_ascii=True)
    if options["stat"] == "prob":
        attrs.update(threshold=options["threshold"], operator=">" if options["above"] else "<",
                     threshold_units=members[0].fields[layer["field"]].units,
                     radius_km=options["radius"], past_minutes=options["minutes"])
        if region_box:
            attrs["region_xmin_xmax_ymin_ymax_km"] = np.fromstring(region_box, sep=",")
    if options["stat"] == "percentile":
        attrs["percentile"] = options["percentile"]
    ds = xr.Dataset(
        data_vars=dict(product=(("y", "x"), data["fill:values"], dict(units=layer["units"])),
                       valid_count=(("y", "x"), data["fill:counts"])),
        attrs=attrs)
    for axis in ("x", "y"):
        edges = np.asarray(data[axis + "f"], dtype=float)
        bounds = axis + "_bounds"
        ds.coords[axis] = (axis, np.asarray(data[axis + "c"], dtype=float), dict(units="km", bounds=bounds))
        ds[bounds] = ((axis, "bounds"), np.column_stack((edges[:-1], edges[1:])))
    return bytes(ds.to_netcdf(engine="scipy"))
