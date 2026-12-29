// Capture just the requested Explore subtree, including local plot images and legends.
function copyView(source:Element):Element {
  const style=getComputedStyle(source);
  if(style.display==="none" || style.visibility==="hidden") {
    const empty=document.createElement("span");
    empty.style.display="none";
    return empty;
  }
  const node=source instanceof HTMLCanvasElement ? new Image() : source.cloneNode(false) as HTMLElement|SVGElement;
  if(source instanceof HTMLCanvasElement && node instanceof HTMLImageElement) {
    node.src=source.toDataURL();
    if(node.src==="data:,") throw Error("The view is too large or has no image yet.");
  } else {
    for(const child of source.childNodes) {
      if(child instanceof Element) node.append(copyView(child));
      else if(child.nodeType===Node.TEXT_NODE) node.append(child.cloneNode());
    }
  }
  if(style.cssText && !style.cssText.includes("url(")) node.style.cssText=style.cssText;
  else for(const key of style) {
    const value=style.getPropertyValue(key);
    if(!key.startsWith("--") && !value.includes("url(")) node.style.setProperty(key,value);
  }
  // A serialized element starts at scroll position zero.
  if(source.scrollTop || source.scrollLeft) for(const child of node.children) {
    if(child instanceof HTMLElement) child.style.translate=(-source.scrollLeft)+"px "+(-source.scrollTop)+"px";
  }
  node.style.animation="none";
  node.style.transition="none";
  if(source instanceof HTMLSelectElement && node instanceof HTMLSelectElement)
    node.options[source.selectedIndex]?.setAttribute("selected","");
  if(source instanceof HTMLInputElement && source.checked) node.setAttribute("checked","");
  return node;
}

export async function snapshot(source:HTMLElement) {
  const {width,height}=source.getBoundingClientRect();
  if(!width || !height || !source.getClientRects().length) throw Error("Open the view before capturing it.");
  const copy=copyView(source) as HTMLElement;
  Object.assign(copy.style,{position:"relative",inset:"auto",margin:"0",transform:"none"});
  const xml=new XMLSerializer().serializeToString(copy);
  const scale=Math.max(1,devicePixelRatio);
  const canvas=document.createElement("canvas");
  canvas.width=Math.ceil(width*scale);
  canvas.height=Math.ceil(height*scale);
  const image=new Image();
  image.src="data:image/svg+xml;charset=utf-8,"+encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${canvas.width}" height="${canvas.height}" viewBox="0 0 ${width} ${height}"><foreignObject width="100%" height="100%">${xml}</foreignObject></svg>`);
  await image.decode();
  const ctx=canvas.getContext("2d")!;
  ctx.fillStyle="#101826";
  ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.drawImage(image,0,0);
  return new Promise<Blob>((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(Error("PNG encoding failed."))));
}
