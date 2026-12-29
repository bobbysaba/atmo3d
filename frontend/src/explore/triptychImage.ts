/** A, B and their difference side by side, each under its title, caption and palette strip:
 * the three-map PNG. Every pane is drawn at the first one's size. */
export function triptychImage(panes: {image:HTMLCanvasElement; title:string; caption:string; palette?:string[]}[]) {
  const {width,height}=panes[0].image;
  const result=document.createElement("canvas");
  const header=60;
  result.width=width*panes.length;
  result.height=height+header;
  const ctx=result.getContext("2d")!;
  ctx.fillStyle="#101826";ctx.fillRect(0,0,result.width,result.height);
  ctx.fillStyle="white";ctx.font="16px sans-serif";
  panes.forEach(({image,title,caption,palette},i)=>{
    const x=i*width;
    ctx.drawImage(image,x,header,width,height);
    ctx.fillStyle="white";
    ctx.fillText(title,x+6,20,width-12);
    ctx.fillText(caption,x+6,41,width-12);
    palette?.forEach((color,j)=>{
      const w=(width-12)/palette.length;
      ctx.fillStyle=color;
      ctx.fillRect(x+6+j*w,48,Math.ceil(w),7);
    });
  });
  return result;
}
