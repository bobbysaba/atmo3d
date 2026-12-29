import { useEffect, useRef, useState } from "react";
import type { MapQuery, RunInfo } from "../shared/api";
import type { Camera } from "./explore";

/** The 3D view: its canvas and renderer, what is drawn in it, and its camera.  The renderer goes when
 * the view closes, moves to another panel or shows another area. */
export function useSceneState(q:MapQuery,tile:string|undefined,source:string) {
  const deferredCamera=useRef<Camera|undefined>(undefined);
  const [sceneFrame,setSceneFrame]=useState<MapQuery>();
  const sceneStorm=useRef<RunInfo["extent"]>(undefined); // (where the drawn 3D surfaces are)
  const [surface, setSurface] = useState("");
  const [camera,setCamera]=useState<Camera>(); // (the 3D camera at rest, for undo)
  const sceneCanvas = useRef<HTMLCanvasElement>(null);
  const scene = useRef<ReturnType<typeof import("./scene").scene> | null>(null);
  useEffect(() => {
    return () => {
      scene.current?.dispose();
      scene.current = null;
    };
  }, [q.scene, q.sceneBox, tile, source]);

  return {deferredCamera,sceneFrame,setSceneFrame,sceneStorm,surface,setSurface,camera,setCamera,sceneCanvas,scene};
}
export type SceneState=ReturnType<typeof useSceneState>;
