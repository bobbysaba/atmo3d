import { useState } from "react";
import type { MapLabel } from "../shared/map";
import type { Sample, SoundingOptions } from "./Soundings";
import type { StreamSelection } from "./StreamlineCard";
import { defaultSectionView } from "./workspace";

/** What you chose and placed, besides the query and the layout: what Undo, a saved Explore file and
 * "Resume last view" all put back (state), each with its setter. */
export function useInvestigation() {
  const [regionGroup,setRegionGroup]=useState<Sample["group"]>();
  const [region,setRegion]=useState<Sample["box"]>();
  const [sectionOwner,setSectionOwner]=useState("");
  const [sectionView,setSectionView]=useState(defaultSectionView);
  const [dockedLegends,setDockedLegends]=useState(false);
  const [separateLegends,setSeparateLegends]=useState(false);
  const [anchors,setAnchors]=useState<Sample[]>([]);
  const [soundings,setSoundings]=useState(false);
  const [soundingOptions,saveSoundingOptions]=useState<SoundingOptions>();
  const [labels,setLabels]=useState<MapLabel[]>([]);
  const [parcelIds,setParcelIds]=useState<(number|undefined)[]>([]);
  const [parcelField,setParcelField]=useState("w");
  const [streamSelection,setStreamSelection]=useState<StreamSelection>({pins:[],field:"_speed"});
  return {
    state:{sectionOwner,sectionView,dockedLegends,separateLegends,anchors,soundings,soundingOptions,region,regionGroup,
      labels,parcelIds,parcelField,streamSelection},
    setSectionOwner,setSectionView,setDockedLegends,setSeparateLegends,setAnchors,setSoundings,saveSoundingOptions,
    setRegion,setRegionGroup,setLabels,setParcelIds,setParcelField,setStreamSelection};
}
export type Investigation=ReturnType<typeof useInvestigation>;
