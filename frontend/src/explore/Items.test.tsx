import { Children, isValidElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { Items } from "./Items";

it("renders a labelled list and only offers supported transfers", () => {
  const actions = {focus:vi.fn(),remove:vi.fn()};
  const items = [
    {kind:"Sounding",key:"1",label:"#1",color:"#38bdf8",...actions},
    {kind:"Parcels",key:"1",label:"Core",color:"#ed5e35",...actions,figure:vi.fn()},
  ];
  expect(renderToStaticMarkup(<Items items={[]}/>)).toBe("");
  const html = renderToStaticMarkup(<Items items={items}/>);
  expect(html).toContain('<ul class="explore-items" aria-label="Explore items">');
  expect(html).toContain("background-color:#38bdf8");
  expect(html).toContain("Focus Sounding #1");
  expect(html).toContain("Remove Parcels Core");
  expect(html.match(/To Figures/g)).toHaveLength(1);
});

it("routes each labelled action to the right item", () => {
  const first = {kind:"Plot",key:"0",label:"Mean",color:"blue",focus:vi.fn(),remove:vi.fn()};
  const second = {...first,key:"1",label:"Max",actions:[{label:"CSV",run:vi.fn()}],focus:vi.fn(),remove:vi.fn(),figure:vi.fn()};
  const buttons = new Map<string,()=>void>();
  function collect(node:ReactNode) {
    Children.forEach(node, child=>{
      if (!isValidElement<{children?:ReactNode; "aria-label":string; onClick:()=>void}>(child)) return;
      if (child.type==="button") buttons.set(child.props["aria-label"],child.props.onClick);
      else collect(child.props.children);
    });
  }
  collect(Items({items:[first,second]}));
  buttons.get("Focus Plot Max")!();
  buttons.get("CSV · Plot Max")!();
  expect(second.actions[0].run).toHaveBeenCalledOnce();
  buttons.get("Remove Plot Mean")!();
  buttons.get("Send Plot Max to Figures")!();
  expect(second.focus).toHaveBeenCalledOnce();
  expect(first.remove).toHaveBeenCalledOnce();
  expect(second.figure).toHaveBeenCalledOnce();
  expect(first.focus).not.toHaveBeenCalled();
  expect(second.remove).not.toHaveBeenCalled();
});
