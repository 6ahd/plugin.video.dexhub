# -*- coding: utf-8 -*-
"""The phone remote's page (phone_remote.py serves it), v5.1.676: near black, warm white and one
warm light. Four places: what plays, the remote (a lit ring inside the volume's arc), the library
(the Home rows of the TV) and the sound with the subtitles; the TV's keyboard and a touch pad for a
dark room open over them. v5.10.680: Dex Hub's gold and violet, the power sheet, and the Picture sheet (what the
film has, what reaches the TV). Drawn for Dex Hub: no code or picture of another project is in it."""

PAGE = r'''<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="theme-color" content="#08090b"><title>Dex Remote</title>
<style>
@font-face{font-family:Dex;font-weight:400;src:url(font?w=400);font-display:swap}
@font-face{font-family:Dex;font-weight:600;src:url(font?w=600);font-display:swap}
@font-face{font-family:Dex;font-weight:700;src:url(font?w=700);font-display:swap}
:root{--bg:#08090b;--ink:#f7f5f0;--mut:#a3a5ad;--card:#18191d;--card2:#232429;--line:rgba(255,255,255,.08);--warm:#ffd98a;--gold:#ffc24d;--vio:#8f7bff;--ice:#c3b6ff;--r:26px}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{background:var(--bg)}html,body{margin:0;color:var(--ink);font:400 16px/1.5 Dex,-apple-system,system-ui,"Segoe UI",Tahoma,sans-serif;overscroll-behavior:none}
body{min-height:100vh;min-height:100dvh;max-width:560px;margin:auto;padding:calc(14px + env(safe-area-inset-top)) 20px calc(118px + env(safe-area-inset-bottom));user-select:none;-webkit-user-select:none}
button{font:inherit;color:inherit;border:0;background:none;padding:0;cursor:pointer;touch-action:manipulation;transition:transform .12s,background .15s}
button:active{transform:scale(.95)}button:focus-visible,input:focus-visible{outline:2px solid var(--warm);outline-offset:3px}button:disabled{opacity:.35}
svg{width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;display:block}.f{fill:currentColor;stroke:none}
h1{font-size:34px;line-height:1.25;font-weight:700;margin:0;overflow-wrap:anywhere}h2{font-size:21px;font-weight:600;margin:34px 0 14px}
.mut{color:var(--mut)}.num{direction:ltr;font-variant-numeric:tabular-nums}
#art{position:fixed;inset:0;background:center 20%/cover no-repeat;opacity:0;transition:opacity .6s;z-index:-1}#art.on{opacity:1}
#art:after{content:"";position:absolute;inset:0;background:linear-gradient(rgba(8,9,11,.55),rgba(8,9,11,.1) 22%,rgba(8,9,11,.72) 56%,var(--bg) 80%)}
header{display:flex;align-items:center;gap:12px;min-height:48px}
#mark{width:42px;height:42px;color:var(--ink);overflow:visible}#mark circle{fill:var(--warm);stroke:none;filter:drop-shadow(0 0 5px var(--warm))}
header.off #mark circle{fill:#ff6b5f;filter:none}
header b{display:block;font-weight:600;font-size:17px;line-height:1.25}header small{display:block;color:var(--mut);font-size:13.5px;line-height:1.3}header.off small{color:#ffb4ab}
header .sp{flex:1;min-width:0}.rb{flex:none;width:48px;height:48px;border-radius:50%;background:rgba(35,36,41,.72);display:grid;place-items:center}.rb svg{width:22px;height:22px}
main{display:none}main.on{display:block;animation:in .25s ease-out}@keyframes in{from{opacity:0;transform:translateY(8px)}}
/* what plays */
.gap{height:max(24px,calc(100dvh - 600px))}#sub{color:var(--mut);margin-top:4px;min-height:24px}
input[type=range]{direction:ltr;-webkit-appearance:none;appearance:none;width:100%;height:40px;margin:0;background:none;--p:0%;cursor:pointer}
input[type=range]::-webkit-slider-runnable-track{height:6px;border-radius:9px;background:linear-gradient(90deg,var(--ink) var(--p),rgba(255,255,255,.2) var(--p))}
input[type=range]::-moz-range-track{height:6px;border-radius:9px;background:linear-gradient(90deg,var(--ink) var(--p),rgba(255,255,255,.2) var(--p))}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:24px;height:24px;border-radius:50%;background:var(--warm);margin-top:-9px;box-shadow:0 0 16px rgba(255,217,138,.45)}
input[type=range]::-moz-range-thumb{width:24px;height:24px;border:0;border-radius:50%;background:var(--warm);box-shadow:0 0 16px rgba(255,217,138,.45)}
#seek{margin-top:14px}.t{direction:ltr;display:flex;justify-content:space-between;color:var(--mut);font-size:15px;font-variant-numeric:tabular-nums}.t span{unicode-bidi:plaintext}
.play{direction:ltr;display:flex;justify-content:space-between;align-items:center;max-width:400px;margin:20px auto 24px}
.c{flex:none;width:56px;height:56px;border-radius:50%;background:var(--card2);display:grid;place-items:center;position:relative}.c.big{width:86px;height:86px;background:var(--ink);color:#08090b}.c.big svg{width:36px;height:36px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}.b{background:var(--card);border-radius:var(--r);padding:13px 18px;display:flex;align-items:center;gap:13px;text-align:start;min-width:0}
.b svg{flex:none}.b span{min-width:0}.b small{display:block;color:var(--mut);font-size:13px;line-height:1.3}.b b{display:block;font-weight:600;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;unicode-bidi:isolate}
/* the remote */
.mini{display:flex;width:100%;align-items:center;gap:14px;text-align:start;background:var(--card);border-radius:var(--r);padding:9px;margin-top:20px;min-height:78px}
.mini i{flex:none;width:60px;height:60px;border-radius:19px;background:var(--card2) center/cover no-repeat}.mini span{min-width:0}.mini small{display:block;color:var(--mut);font-size:14px}.mini b{display:block;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#p-rem{margin-bottom:-8px}.dial{direction:ltr;position:relative;width:min(100%,372px,max(244px,calc(100dvh - 548px)));aspect-ratio:1;margin:14px auto 0}
.dial>svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible;stroke-width:0}
.dial .way{stroke:rgba(255,255,255,.16);stroke-width:6;fill:none}.dial .lvl{stroke:url(#gv);stroke-width:6;fill:none}
.dial .grab{stroke:transparent;stroke-width:44;fill:none;cursor:pointer;touch-action:none;pointer-events:stroke}.dial .knob{fill:var(--warm);filter:drop-shadow(0 0 9px rgba(255,217,138,.6));pointer-events:none}.dial .halo{fill:rgba(255,217,138,.17);pointer-events:none}
.ring{position:absolute;inset:18%;border-radius:50%;background:radial-gradient(circle at 50% 42%,#12121a,#050607 72%) padding-box,conic-gradient(from 215deg,#e8962a,var(--gold) 14%,#fff 38%,var(--ice) 52%,var(--vio) 66%,#2a1f66 84%,#e8962a) border-box;border:3px solid transparent;box-shadow:-16px 6px 48px rgba(255,181,46,.2),16px 6px 48px rgba(143,123,255,.28),inset 0 0 22px rgba(255,255,255,.05)}
.ring button{position:absolute;display:grid;place-items:center}.ring .u,.ring .d{width:44%;height:31%;left:28%}.ring .u{top:0}.ring .d{bottom:0}.ring .l,.ring .r{width:31%;height:44%;top:28%}.ring .l{left:0}.ring .r{right:0}
.ring .ok{inset:31%;border-radius:50%;font-weight:600;font-size:23px}.ring .ok:active{background:var(--ink);color:#08090b}.ring svg{width:30px;height:30px}
.vol{direction:ltr;display:flex;justify-content:space-between;align-items:flex-start;width:min(100%,372px);margin:-46px auto 0;padding:0 5%}.vol .c{width:58px;height:58px}
#mute{margin-top:46px;background:var(--card);border-radius:30px;height:48px;padding:0 20px;display:flex;align-items:center;gap:10px;color:var(--mut)}#mute.on{color:var(--warm)}
.eight{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:18px}.eight button{background:var(--card2);border-radius:22px;padding:13px 2px 9px;font-size:14px;display:grid;justify-items:center;gap:5px;min-width:0}
/* the library */
form{display:flex;align-items:center;gap:12px;background:var(--card);border-radius:34px;padding:0 20px;margin-top:20px}form svg{flex:none;color:var(--mut)}
form input,#tx{flex:1;min-width:0;border:0;background:none;color:var(--ink);font:inherit;font-size:17px;padding:17px 0;outline:0;user-select:text;-webkit-user-select:text}form input:focus-visible{outline:0}form:focus-within{box-shadow:0 0 0 2px var(--warm)}::placeholder{color:var(--mut);opacity:1}
.row{display:flex;gap:14px;overflow-x:auto;scroll-snap-type:x proximity;margin:0 -20px;padding:0 20px 4px;scrollbar-width:none;scroll-padding:0 20px}.row::-webkit-scrollbar{display:none}
.it{flex:none;width:232px;text-align:start;scroll-snap-align:start}.tall .it{width:132px}.it i{display:block;position:relative;aspect-ratio:16/9;border-radius:22px;background:var(--card);overflow:hidden}.tall .it i{aspect-ratio:2/3}
.it img{width:100%;height:100%;object-fit:cover;display:block;opacity:0;transition:opacity .3s}.it img.ok{opacity:1}.it u{position:absolute;left:12px;right:12px;bottom:11px;height:5px;border-radius:5px;background:rgba(0,0,0,.5);overflow:hidden;direction:ltr}.it u:after{content:"";position:absolute;inset:0;width:var(--p);background:var(--warm);border-radius:5px}
.it b,.it small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.it b{font-weight:600;font-size:16px;margin-top:9px}.it small{color:var(--mut);font-size:14px}
.empty{background:var(--card);border-radius:var(--r);padding:26px 22px;color:var(--mut);margin-top:26px}
/* the sound */
.box{background:var(--card);border:1px solid var(--line);border-radius:var(--r);overflow:hidden;padding:6px}.box button{display:flex;width:100%;justify-content:space-between;align-items:center;gap:12px;text-align:start;padding:13px 16px;border-radius:20px;min-height:52px}
.box button svg{flex:none;visibility:hidden;width:22px;height:22px}.box button.on{background:var(--ink);color:#08090b;font-weight:600}.box button.on svg{visibility:visible}.box span{min-width:0;overflow-wrap:anywhere}
.line{direction:ltr;display:flex;align-items:center;gap:14px;background:var(--card);border-radius:var(--r);padding:8px 20px}.line .num{min-width:32px;text-align:end}
.step{direction:ltr;display:flex;align-items:center;justify-content:space-between;background:var(--card);border-radius:var(--r);padding:10px;margin-top:12px;text-align:center}.step .c{width:50px;height:50px;font-size:24px}.step small{display:block;color:var(--mut)}
#cm{display:flex;width:100%;margin-top:26px;color:inherit;text-decoration:none}
/* the bar */
nav{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(14px + env(safe-area-inset-bottom));display:grid;grid-template-columns:repeat(4,1fr);width:min(calc(100% - 28px),480px);background:rgba(20,21,25,.94);border:1px solid rgba(255,255,255,.12);border-radius:42px;padding:6px;z-index:3;-webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px)}
nav button{display:grid;justify-items:center;gap:2px;border-radius:36px;padding:9px 2px 7px;font-size:13.5px;color:#d8d7d4;white-space:nowrap}nav button.on{background:var(--ink);color:#08090b;font-weight:600}
/* the picture and the power: sheets from the bottom */
#pic{display:flex;width:100%;align-items:center;gap:11px;text-align:start;margin-top:12px;min-height:44px}#pic[hidden]{display:none}#pic span{flex:1;min-width:0;line-height:1.4}#pic svg{flex:none;width:20px;height:20px;color:var(--mut)}
.dot{flex:none;width:10px;height:10px;border-radius:50%;background:#6fe09a;box-shadow:0 0 12px #6fe09a}.dot.care{background:#ff9d4a;box-shadow:0 0 12px #ff9d4a}.dot.none{background:var(--mut);box-shadow:none}
[dir=ltr] #pic svg{transform:scaleX(-1)}
.sheet{background:rgba(0,0,0,.62)}.sheet>div{position:absolute;left:0;right:0;bottom:0;max-width:560px;max-height:88vh;overflow-y:auto;margin:auto;background:#111217;border-top:1px solid rgba(255,255,255,.1);border-radius:34px 34px 0 0;padding:22px 20px calc(24px + env(safe-area-inset-bottom));animation:up .26s cubic-bezier(.2,.8,.3,1)}@keyframes up{from{transform:translateY(46px);opacity:0}}
.sheet h2{margin:0 0 14px}.sheet h2.nx{margin-top:26px}.say{display:flex;align-items:baseline;gap:12px;font-weight:600;font-size:18px;line-height:1.5;margin-bottom:16px}
.fact{background:var(--card);border-radius:24px;padding:14px 18px;margin-top:10px;border-inline-start:3px solid var(--k)}.fact small{display:block;color:var(--mut);font-size:14px}.fact b{display:block;font-weight:700;font-size:20px;line-height:1.4}.fact p{margin:2px 0 0;color:#c9cad0;font-size:14.5px}
.opt{display:flex;width:100%;align-items:center;gap:14px;background:var(--card);border-radius:22px;padding:15px 18px;margin-top:10px;text-align:start;font-weight:600}.opt svg{flex:none;color:var(--ice)}.opt.main{background:var(--ink);color:#08090b;justify-content:center}.opt.no{justify-content:center;background:none;color:var(--mut)}.sheet p.q{color:var(--mut);margin:0 0 8px}
#pw[hidden]{display:none}
/* over the page */
.over{position:fixed;inset:0;display:none;z-index:6}.over.on{display:block}
#key{background:var(--bg);padding:calc(16px + env(safe-area-inset-top)) 20px}#key>div{max-width:520px;margin:auto}#key .rb{margin-inline-start:auto}#kb{color:var(--mut);margin-top:8px}#kb.on{color:var(--warm)}
.type{display:flex;gap:10px;margin-top:22px}#tx{background:var(--card);border-radius:30px;padding:17px 22px}#tx:focus-visible{outline:2px solid var(--warm);outline-offset:0}.type button{background:var(--ink);color:#08090b;font-weight:600;border-radius:30px;padding:0 24px}
#dark{background:#000;touch-action:none;color:#3b3c40;text-align:center}#dark p{position:absolute;inset:auto 24px calc(44px + env(safe-area-inset-bottom));margin:0;transition:opacity 1s}#dark .rb{position:absolute;top:calc(16px + env(safe-area-inset-top));inset-inline-end:20px;background:#0b0b0d}
#dark s{position:absolute;width:120px;height:120px;margin:-60px;border-radius:50%;background:radial-gradient(circle,rgba(255,217,138,.24),transparent 70%);opacity:0;pointer-events:none}#dark s.on{opacity:1}
@media(max-width:350px){.c{width:48px;height:48px}.c.big{width:74px;height:74px}.eight button{font-size:12.5px}h1{font-size:28px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
</style></head><body><div id="art"></div>
<header id="hd"><svg id="mark" viewBox="0 0 42 42"><defs><linearGradient id="mg" x1="0" x2="1"><stop stop-color="#8f7bff"/><stop offset=".55" stop-color="#c3b6ff"/><stop offset="1" stop-color="#ffc24d"/></linearGradient></defs><path stroke="url(#mg)" d="M21 21c-3.6-5-6-7.6-9.6-7.6a7.6 7.6 0 0 0 0 15.2c3.6 0 6-2.6 9.6-7.6s6-7.6 9.6-7.6a7.6 7.6 0 0 1 0 15.2c-3.6 0-6-2.6-9.6-7.6" stroke-width="2.6"/><circle cx="36" cy="15" r="2.8"/></svg>
<div class="sp"><b>Dex Hub</b><small id="tv"></small></div>
<button class="rb" id="find" data-a="find"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg></button>
<button class="rb" data-o="key" data-a="key"><svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="12" rx="3"/><path d="M7 10h.01M10.3 10h.01M13.6 10h.01M17 10h.01M8 14.3h8"/></svg></button>
<button class="rb" id="pw" data-a="power" hidden><svg viewBox="0 0 24 24"><path d="M12 4v7.500M7 7a7.500 7.500 0 1 0 10 0"/></svg></button></header>

<main id="p-now"><div class="gap"></div><h1 id="np"></h1><div id="sub"></div><button id="pic" hidden><i class="dot" id="pd"></i><span id="ps"></span><svg viewBox="0 0 24 24"><path d="M14 7l-5 5 5 5"/></svg></button>
<div id="ctl"><input type="range" id="seek" min="0" max="1000" value="0"><div class="t"><span id="at">0:00</span><span id="left"></span></div>
<div class="play"><button class="c" data-k="stop" data-a="stop"><svg viewBox="0 0 24 24"><rect class="f" x="7" y="7" width="10" height="10" rx="2"/></svg></button>
<button class="c" data-k="rew" data-a="rew"><svg viewBox="0 0 24 24"><path class="f" d="M11.5 7v10L4 12zM19.5 7v10L12 12z"/></svg></button>
<button class="c big" data-k="playpause" data-a="pp"><svg viewBox="0 0 24 24"><path class="f pp"/></svg></button>
<button class="c" data-k="ff" data-a="ff"><svg viewBox="0 0 24 24"><path class="f" d="M12.5 7v10l7.5-5zM4.5 7v10l7.5-5z"/></svg></button>
<button class="c" data-k="osd" data-a="osd"><svg viewBox="0 0 24 24"><path d="M4 8h9M17 8h3M4 16h3M11 16h9"/><circle cx="15" cy="8" r="2"/><circle cx="9" cy="16" r="2"/></svg></button></div>
<div class="two"><button class="b" data-j="subs"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="3.5"/><path d="M7 14.5h4M14 14.5h3"/></svg><span><small data-l="subs"></small><b id="cs"></b></span></button>
<button class="b" data-j="auds"><svg viewBox="0 0 24 24"><path d="M4 11v2M8 7v10M12 4v16M16 8v8M20 11v2"/></svg><span><small data-l="audio"></small><b id="ca"></b></span></button></div></div></main>

<main id="p-rem"><button class="mini" data-p="now"><i id="mi"></i><span><small id="ms"></small><b id="mt"></b></span></button>
<div class="dial"><svg viewBox="0 0 400 400" id="arc"><defs><linearGradient id="gv" gradientUnits="userSpaceOnUse" x1="30" y1="0" x2="370" y2="0"><stop stop-color="#e8962a"/><stop offset=".45" stop-color="#ffd98a"/><stop offset=".72" stop-color="#fff"/><stop offset="1" stop-color="#c3b6ff"/></linearGradient></defs><path class="way" d="M37.4 259.2A173 173 0 1 1 362.6 259.2" stroke-linecap="round"/><path class="lvl" id="lvl" stroke-linecap="round"/><circle class="halo" id="kh" r="21"/><circle class="knob" id="kn" r="12"/><path class="grab" id="grab" d="M37.4 259.2A173 173 0 1 1 362.6 259.2"/></svg>
<div class="ring"><button class="u" data-k="up" data-a="up"><svg viewBox="0 0 24 24"><path d="M7 14l5-5 5 5"/></svg></button><button class="l" data-k="left" data-a="left"><svg viewBox="0 0 24 24"><path d="M14 7l-5 5 5 5"/></svg></button>
<button class="r" data-k="right" data-a="right"><svg viewBox="0 0 24 24"><path d="M10 7l5 5-5 5"/></svg></button><button class="d" data-k="down" data-a="down"><svg viewBox="0 0 24 24"><path d="M7 10l5 5 5-5"/></svg></button><button class="ok" data-k="select">OK</button></div></div>
<div class="vol"><button class="c" data-v="-4" data-a="quieter"><svg viewBox="0 0 24 24"><path d="M6 12h12"/></svg></button>
<button id="mute" data-k="mute" data-a="mute"><svg viewBox="0 0 24 24"><path d="M4 10v4h3.5L12 18V6l-4.5 4z"/><path class="mx"/></svg><span class="num vn"></span></button>
<button class="c" data-v="4" data-a="louder"><svg viewBox="0 0 24 24"><path d="M6 12h12M12 6v12"/></svg></button></div>
<div class="eight"><button data-k="back"><svg viewBox="0 0 24 24"><path d="M8 6L4 10l4 4M4 10h10.5a4.5 4.5 0 0 1 0 9H10"/></svg><span data-l="back"></span></button><button data-k="home"><svg viewBox="0 0 24 24"><path d="M4 11.5L12 4.5l8 7M6 10v9h12v-9"/></svg><span data-l="home"></span></button>
<button data-k="menu"><svg viewBox="0 0 24 24"><path d="M5 7h14M5 12h14M5 17h9"/></svg><span data-l="menu"></span></button><button data-k="info"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 11.3v4.7M12 8v.01"/></svg><span data-l="info"></span></button>
<button data-k="playpause"><svg viewBox="0 0 24 24"><path class="f pp"/></svg><span id="ppl"></span></button><button data-o="key"><svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="12" rx="3"/><path d="M7 10h.01M10.3 10h.01M13.6 10h.01M17 10h.01M8 14.3h8"/></svg><span data-l="type"></span></button>
<button data-o="dark"><svg viewBox="0 0 24 24"><path d="M19.5 14.5A8 8 0 1 1 9.5 4.5a6.5 6.5 0 0 0 10 10z"/></svg><span data-l="dark"></span></button><button data-k="stop"><svg viewBox="0 0 24 24"><rect class="f" x="7" y="7" width="10" height="10" rx="2"/></svg><span data-l="stop"></span></button></div></main>

<main id="p-lib"><h1 style="margin-top:22px" data-l="what"></h1><form id="sf"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg><input id="sq" type="search" enterkeyhint="search" autocomplete="off"></form><div id="lib"></div></main>

<main id="p-snd"><h1 style="margin-top:22px" data-l="snd"></h1><h2 data-l="vol"></h2>
<div class="line"><button data-k="mute" data-a="mute"><svg viewBox="0 0 24 24"><path d="M4 10v4h3.5L12 18V6l-4.5 4z"/><path class="mx"/></svg></button><input type="range" id="vs" min="0" max="100" value="0"><span class="num vn"></span></div>
<div id="trk"><h2 id="auds" data-l="audio"></h2><div class="box" id="la"></div><div class="step"><button class="c" data-k="audminus" data-a="less">−</button><div><small data-l="adelay"></small><b class="num" id="da"></b></div><button class="c" data-k="audplus" data-a="more">+</button></div>
<h2 id="subs" data-l="subs"></h2><div class="box" id="ls"></div><div class="step" id="sd"><button class="c" data-k="subminus" data-a="less">−</button><div><small data-l="delay"></small><b class="num" id="dv"></b></div><button class="c" data-k="subplus" data-a="more">+</button></div></div>
<div class="empty" id="ne" data-l="idle3"></div>
<a class="b" id="cm" href="audio"><svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/></svg><span><b data-l="cm"></b><small data-l="cm2"></small></span></a></main>

<nav><button data-p="now"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path class="f" d="M10.2 8.7l5 3.3-5 3.3z"/></svg><span data-l="now"></span></button><button data-p="rem"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.5"/><path d="M12 6.3v.01M12 17.7v.01M6.3 12h.01M17.7 12h.01"/></svg><span data-l="rem"></span></button>
<button data-p="lib"><svg viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="11.5" rx="3"/><path d="M8 20h8"/></svg><span data-l="lib"></span></button><button data-p="snd"><svg viewBox="0 0 24 24"><path d="M4 11v2M8 7v10M12 4v16M16 8v8M20 11v2"/></svg><span data-l="snd1"></span></button></nav>

<div class="over" id="key" role="dialog" aria-modal="true"><div><button class="rb" data-x data-a="close"><svg viewBox="0 0 24 24"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg></button><h1 data-l="typeh"></h1><div id="kb"></div><div class="type"><input id="tx" autocomplete="off" autocorrect="off" enterkeyhint="send"><button id="send" data-l="send"></button></div></div></div>
<div class="over sheet" id="sheet" role="dialog" aria-modal="true"><div></div></div>
<div class="over" id="dark" role="dialog" aria-modal="true"><s id="dg"></s><button class="rb" data-x data-a="close"><svg viewBox="0 0 24 24"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg></button><p id="dh" data-l="darkh"></p></div>
<script>
const W={ar:{now:'الآن',rem:'الريموت',lib:'المكتبة',snd:'الصوت والترجمة',snd1:'الصوت',vol:'مستوى الصوت',back:'رجوع',home:'الرئيسية',menu:'خيارات',info:'معلومات',pause:'إيقاف مؤقت',go:'تشغيل',type:'كتابة',dark:'في الظلام',stop:'إيقاف',
what:'وش نشوف اليوم؟',find:'ابحث في التلفزيون عن فيلم أو مسلسل',send:'إرسال',ph:'اكتب هنا…',typeh:'اكتب على التلفزيون',kb:'التلفزيون ينتظر: ',nokb:'افتح أي خانة كتابة في التلفزيون، وبعدها اكتب من هنا.',
idle:'ما فيه شيء شغّال',idle2:'اختر فيلم من المكتبة ويشتغل على التلفزيون',idle3:'مسارات الصوت والترجمة تطلع هنا أول ما تشغّل فيلم.',plays:'شغّال على التلفزيون',paused:'موقّف مؤقتًا',subs:'الترجمة',audio:'مسار الصوت',none:'بدون',track:'مسار',delay:'توقيت الترجمة',adelay:'توقيت الصوت',
off:'التلفزيون ما يرد',load:'لحظة، نجيب الصفوف…',nolib:'افتح واجهة Dex Hub على التلفزيون مرة، وبعدها تطلع صفوفك هنا.',opened:'انفتح على التلفزيون',ends:'ينتهي ',cm:'المعلّق الخارجي',cm2:'صوت المعلّق وتأخيره من جوالك',darkh:'اسحب للتنقل، والمسة تختار، والضغطة الطويلة ترجع.',
a:{find:'بحث',key:'كتابة',close:'إغلاق',stop:'إيقاف',rew:'ترجيع',ff:'تقديم',pp:'تشغيل أو إيقاف مؤقت',osd:'أزرار المشغل',mute:'كتم',up:'فوق',down:'تحت',left:'يسار',right:'يمين',quieter:'خفض الصوت',louder:'رفع الصوت',power:'الطاقة',less:'أبكر',more:'أبطأ'},seek:'مكان المشاهدة',
power:'الطاقة',ask:'متأكد؟',yes:'نعم',no:'إلغاء',stops:t=>'«'+t+'» شغّال وبيوقف.',gone:'انرسل للتلفزيون',
pw:{tv_off:'إطفاء التلفزيون',tv_on:'تشغيل التلفزيون',suspend:'سكون',restart_kodi:'إعادة تشغيل كودي',reboot:'إعادة تشغيل الجهاز',android:'التشغيل على أندرويد',windows:'التشغيل على ويندوز',power_off:'إطفاء الجهاز',exit_kodi:'الخروج من كودي'},
pic:'الصورة',same:t=>'التلفزيون يستقبل '+t+' مثل ما هو في الفيلم',changed:(a,b)=>'الفيلم '+a+'، والتلفزيون يستقبل '+b,unknown:'هذا الجهاز ما يوضح وش يوصل للتلفزيون',film:'في الفيلم',tvgets:'على تلفزيونك',matched:h=>'\u2066'+h+' Hz\u2069، نفس سرعة الفيلم',unmatched:(h,f)=>'الشاشة \u2066'+h+' Hz\u2069 والفيلم \u2066'+f+'\u2069',
whole:'الصوت يوصل مثل ما هو في الفيلم',lost:o=>'الجهاز يفك الصوت، وارتفاعات '+o+' ما توصل',decoded:'الجهاز يفك الصوت ويرسله جاهز',
lg:{ara:'العربية',ar:'العربية',eng:'الإنجليزية',en:'الإنجليزية',jpn:'اليابانية',ja:'اليابانية',kor:'الكورية',ko:'الكورية',fre:'الفرنسية',fra:'الفرنسية',fr:'الفرنسية',spa:'الإسبانية',es:'الإسبانية',ger:'الألمانية',deu:'الألمانية',de:'الألمانية',ita:'الإيطالية',it:'الإيطالية',tur:'التركية',tr:'التركية',hin:'الهندية',hi:'الهندية',rus:'الروسية',ru:'الروسية',chi:'الصينية',zho:'الصينية',zh:'الصينية',por:'البرتغالية',pt:'البرتغالية',per:'الفارسية',fas:'الفارسية'}},
en:{now:'Now',rem:'Remote',lib:'Library',snd:'Sound and subtitles',snd1:'Sound',vol:'Volume',back:'Back',home:'Home',menu:'Options',info:'Info',pause:'Pause',go:'Play',type:'Keyboard',dark:'In the dark',stop:'Stop',
what:'What are we watching?',find:'Search the TV for a film or a series',send:'Send',ph:'Type here…',typeh:'Type on the TV',kb:'The TV waits for: ',nokb:'Open any text field on the TV, then type here.',
idle:'Nothing is playing',idle2:'Pick a film in the library and it plays on the TV',idle3:'The sound and subtitle tracks show here once a film plays.',plays:'Playing on the TV',paused:'Paused',subs:'Subtitles',audio:'Sound track',none:'Off',track:'Track',delay:'Subtitle timing',adelay:'Sound timing',
off:'The TV does not answer',load:'One moment, fetching the rows…',nolib:'Open the Dex Hub Home on the TV once, then your rows show here.',opened:'Opened on the TV',ends:'ends at ',cm:'Outside commentator',cm2:'The commentator’s sound and delay, from your phone',darkh:'Swipe to move, tap to choose, press and hold to go back.',
a:{find:'Search',key:'Keyboard',close:'Close',stop:'Stop',rew:'Back',ff:'Forward',pp:'Play or pause',osd:'Player buttons',mute:'Mute',up:'Up',down:'Down',left:'Left',right:'Right',quieter:'Quieter',louder:'Louder',power:'Power',less:'Earlier',more:'Later'},seek:'Position',power:'Power',ask:'Are you sure?',yes:'Yes',no:'Cancel',stops:t=>'“'+t+'” is playing and will stop.',gone:'Sent to the TV',
pw:{tv_off:'Turn the TV off',tv_on:'Turn the TV on',suspend:'Sleep',restart_kodi:'Restart Kodi',reboot:'Restart the device',android:'Restart into Android',windows:'Restart into Windows',power_off:'Turn the device off',exit_kodi:'Exit Kodi'},
pic:'Picture',same:t=>'The TV gets '+t+', as it is in the film',changed:(a,b)=>'The film is '+a+', the TV gets '+b,unknown:'This device does not say what reaches the TV',film:'In the film',tvgets:'On your TV',matched:h=>h+' Hz, the speed of the film',unmatched:(h,f)=>'The screen is at '+h+' Hz, the film at '+f,
whole:'The sound arrives as it is in the film',lost:o=>'The device decodes the sound: the heights of '+o+' are lost',decoded:'The device decodes the sound and sends it ready',lg:{}}};
let L=W.ar,cur='',S={},page='',drag=0,vdrag=0,art=null,kbWas=false,lost=false,libAt=0,libSig='';
const $=i=>document.getElementById(i),all=(q,f)=>document.querySelectorAll(q).forEach(f);
const post=(p,b)=>fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>{if(r.status===403)location.reload();return r.json()}).catch(()=>({}));
const soon=()=>setTimeout(tick,350),buzz=n=>{if(navigator.vibrate)navigator.vibrate(n||8)},key=k=>post('key',{k});
const fmt=s=>{s=Math.max(0,s|0);const h=s/3600|0,m=(s%3600)/60|0,x=s%60;return(h?h+':':'')+String(m).padStart(h?2:1,'0')+':'+String(x).padStart(2,'0')};
/* keys: one press each, the arrows repeat while held, OK held opens the options */
all('[data-k]',b=>{const k=b.dataset.k,again=/^(up|down|left|right)$|(minus|plus)$/.test(k);let h=0,r=0,held=0;
b.addEventListener('click',()=>{if(held){held=0;return}buzz();key(k).then(soon)});
if(k==='select'){b.addEventListener('pointerdown',()=>{held=0;h=setTimeout(()=>{held=1;buzz(25);key('menu').then(soon)},600)});['pointerup','pointercancel','pointerleave'].forEach(e=>b.addEventListener(e,()=>clearTimeout(h)));b.addEventListener('contextmenu',e=>e.preventDefault())}
if(again){b.addEventListener('pointerdown',()=>{held=0;h=setTimeout(()=>{held=1;key(k);r=setInterval(()=>key(k),170)},420)});
['pointerup','pointercancel','pointerleave'].forEach(e=>b.addEventListener(e,()=>{clearTimeout(h);clearInterval(r);if(e!=='pointerup')held=0}));b.addEventListener('contextmenu',e=>e.preventDefault())}});
/* places */
function show(p){page=p;['now','rem','lib','snd'].forEach(x=>$('p-'+x).classList.toggle('on',x===p));all('nav [data-p]',b=>{b.classList.toggle('on',b.dataset.p===p);b.setAttribute('aria-current',b.dataset.p===p?'page':'false')});
$('art').classList.toggle('on',!!art&&p==='now');scrollTo(0,0);try{localStorage.dexp=p}catch(e){}if(p==='lib')library()}
all('[data-p]',b=>b.addEventListener('click',()=>show(b.dataset.p)));
all('[data-j]',b=>b.addEventListener('click',()=>{show('snd');const e=$(b.dataset.j);scrollTo(0,e.getBoundingClientRect().top+scrollY-20)}));
const over=(i,on)=>$(i).classList.toggle('on',on);
all('[data-o]',b=>b.addEventListener('click',()=>{over(b.dataset.o,true);if(b.dataset.o==='key')$('tx').focus();else{$('dh').style.opacity=1;setTimeout(()=>$('dh').style.opacity=0,4000)}}));
all('[data-x]',b=>b.addEventListener('click',e=>{e.stopPropagation();b.closest('.over').classList.remove('on');document.activeElement&&document.activeElement.blur()}));
$('sheet').addEventListener('click',e=>{if(e.target===$('sheet'))over('sheet',false)});
addEventListener('keydown',e=>{if(e.key==='Escape')all('.over',o=>o.classList.remove('on'))});
$('find').addEventListener('click',()=>{show('lib');$('sq').focus()});
/* the arc: 220 degrees round the ring, from low left over the top to low right */
const A0=200,A1=-20,R=173,pt=a=>[200+R*Math.cos(a*Math.PI/180),200-R*Math.sin(a*Math.PI/180)];
function arc(v){const a=A0+(A1-A0)*v/100,p=pt(a),s=pt(A0);$('lvl').setAttribute('d',v>0?'M'+s.join(' ')+'A'+R+' '+R+' 0 '+(A0-a>180?1:0)+' 1 '+p.join(' '):'');['kn','kh'].forEach(i=>{$(i).setAttribute('cx',p[0]);$(i).setAttribute('cy',p[1])})}
function level(v){arc(v);$('vs').value=v;$('vs').style.setProperty('--p',v+'%');all('.vn',e=>e.textContent=v)}
let vt=0,vw=0;function volume(v){v=Math.round(Math.min(100,Math.max(0,v)));S.volume=v;vdrag=1;level(v);clearTimeout(vw);vw=setTimeout(()=>vdrag=0,900);if(vt)return;vt=setTimeout(()=>{vt=0;post('volume',{level:S.volume})},110)}
const grab=$('grab'),turn=e=>{const b=$('arc').getBoundingClientRect(),x=(e.clientX-b.left)/b.width*400-200,y=200-(e.clientY-b.top)/b.height*400;let a=Math.atan2(y,x)*180/Math.PI;if(a<-90)a+=360;const v=(A0-Math.min(A0,Math.max(A1,a)))/(A0-A1)*100;
/* a finger that slips under the ring must not throw the sound from one end to the other */
if(e.type==='pointermove'&&Math.abs(v-S.volume)>30)return;volume(v)};
grab.addEventListener('pointerdown',e=>{grab.setPointerCapture(e.pointerId);turn(e)});grab.addEventListener('pointermove',e=>{if(e.buttons)turn(e)});
$('vs').addEventListener('input',e=>volume(+e.target.value));all('[data-v]',b=>b.addEventListener('click',()=>{buzz();volume((S.volume||0)+ +b.dataset.v)}));
/* words */
function lang(l){if(l===cur)return;cur=l;L=W[l]||W.ar;const d=document.documentElement;d.dir=l==='ar'?'rtl':'ltr';d.lang=l;all('[data-l]',e=>e.textContent=L[e.dataset.l]);all('[data-a]',e=>e.setAttribute('aria-label',L.a[e.dataset.a]));
$('tx').placeholder=L.ph;$('tx').setAttribute('aria-label',L.typeh);$('sq').placeholder=L.find;$('sq').setAttribute('aria-label',L.find);$('seek').setAttribute('aria-label',L.seek);$('vs').setAttribute('aria-label',L.vol)}
const said=t=>L.lg[(t.language||'').toLowerCase()]||'';
const name=t=>{const n=(t.name||'').trim();return[said(t)||(!n?t.language:''),n?'\u2068'+n+'\u2069':''].filter(Boolean).join(' · ')||L.track+' '+(t.index+1)},short=t=>t?said(t)||name(t):'—';
/* the state */
function times(at){$('at').textContent=fmt(at);if(!S.total)return $('left').textContent='';const d=new Date(Date.now()+(S.total-at)*1000);const b=t=>'\u2066'+t+'\u2069';$('left').textContent=b('-'+fmt(S.total-at))+(S.paused?'':'  ·  '+L.ends+b(d.getHours()+':'+String(d.getMinutes()).padStart(2,'0')))}
function list(box,rows){const sig=JSON.stringify(rows.map(r=>[r[0],r[1]]));if(box._s===sig)return;box._s=sig;box.textContent='';rows.forEach(([t,on,kind,i])=>{const b=document.createElement('button'),s=document.createElement('span');s.textContent=t;b.className=on?'on':'';b.setAttribute('aria-pressed',!!on);b.append(s);
b.insertAdjacentHTML('beforeend','<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>');b.addEventListener('click',()=>{buzz();post('track',{kind,index:i}).then(soon)});box.append(b)})}
function paint(){const on=!!S.playing;$('tv').textContent=S.name||(on?(S.paused?L.paused:L.plays):L.idle);$('np').textContent=S.playing||L.idle;$('sub').textContent=on?[S.sub,S.paused?L.paused:''].filter(Boolean).join(' · '):L.idle2;$('ctl').style.display=on?'':'none';
$('mt').textContent=S.playing||L.idle;$('ms').textContent=on?(S.paused?L.paused:L.plays):'Dex Hub';
if(!drag){const p=S.total?100*S.time/S.total:0;$('seek').value=p*10;$('seek').style.setProperty('--p',p+'%');times(S.time||0)}$('seek').disabled=!S.total;
all('.pp',e=>e.setAttribute('d',S.paused||!on?'M8 5.5l11 6.5-11 6.5z':'M7 5.5h3.4v13H7zM13.6 5.5H17v13h-3.4z'));$('ppl').textContent=S.paused||!on?L.go:L.pause;
const sub=(S.subs||[]).find(x=>x.index===S.subi),aud=(S.audio||[]).find(x=>x.index===S.audi);$('cs').textContent=S.subon?short(sub):L.none;$('ca').textContent=short(aud);
if(!vdrag)level(S.volume||0);$('mute').classList.toggle('on',!!S.muted);all('.mx',e=>e.setAttribute('d',S.muted?'M16 10l4 4M20 10l-4 4':'M15.5 9a4.3 4.3 0 0 1 0 6M18 6.8a7.5 7.5 0 0 1 0 10.4'));
if(S.art!==art){art=S.art;const u=art?'url("art?'+encodeURIComponent(art)+'")':'none';$('art').style.backgroundImage=u;$('mi').style.backgroundImage=u;$('art').classList.toggle('on',!!art&&page==='now')}
$('trk').style.display=on?'':'none';$('ne').style.display=on?'none':'';if(on){list($('la'),(S.audio||[]).map(t=>[name(t),t.index===S.audi,'audio',t.index]));list($('ls'),[[L.none,!S.subon,'subtitle',-1]].concat((S.subs||[]).map(t=>[name(t),S.subon&&t.index===S.subi,'subtitle',t.index])))}
$('sd').style.display=S.subon?'':'none';$('dv').textContent=S.delay||'0.000 s';$('da').textContent=S.adelay||'0.000 s';
$('kb').classList.toggle('on',!!S.kb);$('kb').textContent=S.kb?L.kb+(S.heading||''):L.nokb;if(S.kb&&!kbWas){over('dark',false);over('key',true)}if(!S.kb&&kbWas)over('key',false);kbWas=S.kb}
function tick(){return fetch('state').then(r=>{if(r.status===403)location.reload();if(!r.ok)throw 0;return r.json()}).then(s=>{S=vdrag?Object.assign(s,{volume:S.volume}):s;lang(s.lang);$('hd').className='';paint();picture();if(lost&&page==='lib')library();lost=false}).catch(()=>{lost=true;$('hd').className='off';$('tv').textContent=L.off})}
$('seek').addEventListener('input',e=>{drag=1;const p=e.target.value/10;e.target.style.setProperty('--p',p+'%');times(S.total*p/100)});
$('seek').addEventListener('change',e=>post('seek',{percent:e.target.value/10}).then(()=>setTimeout(()=>{drag=0;tick()},600)));
/* the picture and the power */
const mk=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e},sheet=(...n)=>{$('sheet').firstElementChild.replaceChildren(...n);over('sheet',true)};
const HDR={dv:'Dolby Vision','hdr10+':'HDR10+',hdr10:'HDR10',hlg:'HLG',sdr:'SDR'},iso=t=>'\u2066'+t+'\u2069',dots=a=>a.filter(Boolean).join(' · ');
let P={},picAt=0,picOpen=false;
const said1=()=>P.verdict==='same'?[L.same(iso(HDR[P.out])),'']:P.verdict==='changed'?[L.changed(iso(HDR[P.film]),iso(HDR[P.out])),'care']:[L.unknown,'none'];
const said2=()=>P.whole===true?[L.whole,'']:P.whole===false?[P.objects?L.lost(iso(P.objects)):L.decoded,P.objects?'care':'']:null;
function facts(){const say=([t,c])=>{const d=mk('div','say');d.append(mk('i','dot '+c),mk('span','',t));return d},fact=(k,head,big,...more)=>{const d=mk('div','fact');d.style.setProperty('--k',k);d.append(mk('small','',head),mk('b','',iso(big)));more.filter(Boolean).forEach(x=>d.append(mk('p','',x)));return d};
const n=[mk('h2','',L.pic),say(said1()),fact('var(--gold)',L.film,dots([[HDR[P.film],P.layer].filter(Boolean).join(' '),P.size]),iso(dots([P.video,P.bits&&P.bits+' bit',P.fps&&P.fps+' fps'])))];
if(P.out||P.hz)n.push(fact('var(--vio)',L.tvgets,dots([P.out&&HDR[P.out],P.outsize]),P.hz&&(P.speed===false?L.unmatched(P.hz,P.fps):P.speed?L.matched(P.hz):iso(P.hz+' Hz'))));
if(P.sound){n.push(mk('h2','nx',L.snd1));const v=said2();if(v)n.push(say(v));n.push(fact('var(--gold)',L.film,dots([P.sound,P.room])))}
sheet(...n)}
function picture(){if(!S.playing){P={};$('pic').hidden=true;if(picOpen){picOpen=false;over('sheet',false)}return}
if(Date.now()-picAt<4000)return;picAt=Date.now();fetch('picture').then(r=>r.json()).then(j=>{const was=JSON.stringify(P);P=j||{};$('pic').hidden=!P.film;if(!P.film)return;
const [t,c]=said1();$('ps').textContent=P.verdict?t:iso(dots([[HDR[P.film],P.layer].filter(Boolean).join(' '),P.size,P.sound]));$('pd').className='dot '+c;
if(picOpen&&$('sheet').classList.contains('on')){if(was!==JSON.stringify(P))facts()}else picOpen=false}).catch(()=>{})}
$('pic').addEventListener('click',()=>{buzz();picOpen=true;facts()});
const ICON={tv:'<rect x="3.500" y="5" width="17" height="11.500" rx="2.500"/><path d="M8.500 20h7"/>',suspend:'<path d="M19.500 14.500A8 8 0 1 1 9.500 4.500a6.500 6.500 0 0 0 10 10z"/>',power:'<path d="M12 4v7.500M7 7a7.500 7.500 0 1 0 10 0"/>',again:'<path d="M19 5v5h-5M18.500 10a7.500 7.500 0 1 0 .6 5"/>'};
const icon=k=>{const s=mk('span');s.innerHTML='<svg viewBox="0 0 24 24">'+(ICON[k.startsWith('tv')?'tv':k==='power_off'||k==='exit_kodi'?'power':k]||ICON.again)+'</svg>';return s.firstChild};
const opt=(t,cls,f,k)=>{const b=mk('button','opt '+(cls||''));if(k)b.append(icon(k));b.append(mk('span','',t));b.addEventListener('click',()=>{buzz();f()});return b};
let PW=[];const powers=()=>fetch('power').then(r=>r.json()).then(j=>{PW=j;$('pw').hidden=!PW.length}).catch(()=>{});
const run=k=>post('power',{k}).then(a=>{over('sheet',false);$('tv').textContent=a.ok?L.gone:L.off});
function sure(k){sheet(mk('h2','',L.pw[k]),mk('p','q',(S.playing?L.stops(S.playing)+' ':'')+L.ask),opt(L.yes+' · '+L.pw[k],'main',()=>run(k)),opt(L.no,'no',()=>over('sheet',false)))}
$('pw').addEventListener('click',()=>{buzz();picOpen=false;sheet(mk('h2','',L.power),...PW.map(r=>opt(L.pw[r.k],'',()=>r.ask?sure(r.k):run(r.k),r.k)));powers()});
/* the library */
/* three pictures at a time, only those near the screen: a press never waits behind them */
const pics=[];let busy=0;function feed(){while(busy<3&&pics.length){const m=pics.shift();busy++;m.onload=()=>{m.className='ok';busy--;feed()};m.onerror=()=>{busy--;feed()};m.src='pic?i='+m.dataset.i}}
const eye=new IntersectionObserver(l=>{l.forEach(x=>{if(x.isIntersecting){eye.unobserve(x.target);pics.push(x.target)}});feed()},{rootMargin:'160px'});
const note=t=>{const d=document.createElement('div');d.className='empty';d.textContent=t;$('lib').replaceChildren(d)};
function library(){if(Date.now()-libAt<15000)return;libAt=Date.now();if(!libSig)note(L.load);fetch('library').then(r=>r.json()).then(j=>{const sig=JSON.stringify(j.rows);if(sig===libSig)return;if(!j.rows.length){libSig='';libAt=0;return note(L.nolib)}libSig=sig;
$('lib').replaceChildren(...j.rows.map(r=>{const s=document.createElement('section'),h=document.createElement('h2'),d=document.createElement('div');h.textContent='\u2068'+r.t+'\u2069';d.className='row'+(r.tall?' tall':'');
r.items.forEach(x=>{const b=document.createElement('button'),i=document.createElement('i'),n=document.createElement('b');b.className='it';if(x.art){const m=new Image();m.alt='';m.dataset.i=x.i;i.append(m);eye.observe(m)}
if(x.p>0){const u=document.createElement('u');u.style.setProperty('--p',x.p+'%');i.append(u)}n.textContent=x.t;b.append(i,n);if(x.s){const q=document.createElement('small');q.textContent='\u2068'+x.s+'\u2069';b.append(q)}
b.addEventListener('click',()=>{buzz();post('open',{i:x.i}).then(a=>{if(a.ok){show('rem');$('ms').textContent=L.opened;soon()}else{libAt=0;library()}})});d.append(b)});s.append(h,d);return s}))}).catch(()=>{libAt=0;note(L.off)})}
$('sf').addEventListener('submit',e=>{e.preventDefault();const q=$('sq').value.trim();if(!q)return;$('sq').blur();post('search',{q}).then(a=>{if(a.ok)show('rem')})});
/* the TV's keyboard */
let tt=0;$('tx').addEventListener('input',()=>{clearTimeout(tt);tt=setTimeout(()=>post('text',{text:$('tx').value,done:false}),250)});
const send=()=>{clearTimeout(tt);post('text',{text:$('tx').value,done:true}).then(r=>{if(r.ok){$('tx').value='';over('key',false)}})};
$('send').addEventListener('click',send);$('tx').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();send()}});
/* in the dark: the whole screen is the pad */
(()=>{const d=$('dark'),g=$('dg');let x=0,y=0,moved=0,hold=0,done=0;const at=e=>{g.style.left=e.clientX+'px';g.style.top=e.clientY+'px'};
d.addEventListener('pointerdown',e=>{if(e.target.closest('[data-x]'))return;d.setPointerCapture(e.pointerId);x=e.clientX;y=e.clientY;moved=done=0;at(e);g.className='on';hold=setTimeout(()=>{done=1;buzz(25);key('back').then(soon)},600)});
d.addEventListener('pointermove',e=>{if(!g.className||done)return;at(e);const a=e.clientX-x,b=e.clientY-y;if(Math.max(Math.abs(a),Math.abs(b))<46)return;clearTimeout(hold);moved=1;x=e.clientX;y=e.clientY;buzz(5);key(Math.abs(a)>Math.abs(b)?(a>0?'right':'left'):(b>0?'down':'up'))});
d.addEventListener('pointerup',()=>{clearTimeout(hold);if(g.className&&!moved&&!done){buzz();key('select').then(soon)}g.className=''});d.addEventListener('pointercancel',()=>{clearTimeout(hold);g.className=''})})();
lang('ar');level(0);let first='rem';try{first=localStorage.dexp||'rem'}catch(e){}show($('p-'+first)?first:'rem');tick();powers();setInterval(()=>{if(!document.hidden)tick()},1500);document.addEventListener('visibilitychange',()=>{if(!document.hidden)tick()});
</script></body></html>'''
