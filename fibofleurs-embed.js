/* FiboFLEURS embed - one line for a florist's website:
   <script src="https://YOUR-HOST/fibofleurs-embed.js" data-shop="your-shop-id"></script> */
(function(){
  var s=document.currentScript; if(!s) return;
  var shop=s.getAttribute("data-shop")||"", label=s.getAttribute("data-label")||"Design your bouquet", color=s.getAttribute("data-color")||"#b13f5a";
  var base=s.src.replace(/fibofleurs-embed\.js.*$/,"");
  var b=document.createElement("button"); b.textContent="✿ "+label;
  b.setAttribute("style","position:fixed;right:18px;bottom:18px;z-index:2147483000;background:"+color+";color:#fff;border:0;border-radius:99px;padding:13px 20px;font:600 15px system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.25);cursor:pointer");
  var o=document.createElement("div"); o.setAttribute("style","position:fixed;inset:0;z-index:2147483001;background:rgba(0,0,0,.55);display:none;align-items:center;justify-content:center;padding:2vh 2vw");
  var f=document.createElement("iframe"); f.setAttribute("style","width:100%;height:100%;max-width:1500px;border:0;border-radius:14px;background:#fff"); f.setAttribute("title","FiboFLEURS bouquet studio");
  var x=document.createElement("button"); x.textContent="✕"; x.setAttribute("aria-label","Close"); x.setAttribute("style","position:absolute;top:10px;right:14px;z-index:2;width:36px;height:36px;border-radius:50%;border:0;background:#fff;font-size:18px;cursor:pointer");
  o.appendChild(f); o.appendChild(x);
  b.onclick=function(){ if(!f.src) f.src=base+"fibofleurs-studio.html?embed=1&shop="+encodeURIComponent(shop); o.style.display="flex"; };
  x.onclick=function(){ o.style.display="none"; };
  document.addEventListener("keydown",function(e){ if(e.key==="Escape") o.style.display="none"; });
  document.body.appendChild(b); document.body.appendChild(o);
})();
