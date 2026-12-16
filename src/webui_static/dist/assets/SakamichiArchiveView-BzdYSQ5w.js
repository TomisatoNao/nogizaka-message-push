import{d as At,k as Tt,o as Ct,z as jt,b as zt,e as Ht,L as Ot}from"./index-Dmc09crE.js";import{b as mt}from"./blogMedia-Dy8a2Iaj.js";function Pt(ge={},me={}){const le=new AbortController,ue=window.addEventListener.bind(window),Ve=document.addEventListener.bind(document),pe=[];function Pe(t,a,l){ue(t,a,l),pe.push([window,t,a,l])}function Re(t,a,l){Ve(t,a,l),pe.push([document,t,a,l])}const Be=window.__SAKAMICHI_THEME__||{},e={section:"home",user:null,isAdmin:!1,home:null,members:[],homeGalleryGroup:"all",selectedMember:"",months:[],selectedMonth:"",selectedDate:"",jumpMsgId:"",msgType:"",msgOrder:"desc",msgQuery:"",messages:[],msgPage:1,msgHasMore:!1,blogGroup:"all",blogAuthor:"",blogAuthors:[],blogDate:"",blogQuery:"",blogs:[],blogPage:1,blogHasMore:!1,gallerySource:"all",galleryMember:"",galleryYear:"",galleryOrder:"desc",galleryLayout:"masonry",galleryMembers:[],galleryYears:[],galleryItems:[],galleryPage:1,galleryHasMore:!1,galleryReqVer:0,blogReqVer:0,msgReqVer:0,loadingMore:!1,monthsCache:{},blogAuthorsCache:{},letters:[],carouselTimer:null,carouselPaused:!1,carouselIdx:0,calMode:"messages",calYear:new Date().getFullYear(),calMonth:new Date().getMonth()+1,calDays:{},lbItems:[],lbIndex:0,activeBlog:null,blogReadMode:"ja-zh",furiganaOn:!1,furiganaHtml:"",furiganaTitleHtml:"",furiganaBlocks:[]},Qe="sakamichi_time_spa_prefs_v1";function ut(){try{const t=localStorage.getItem(Qe);if(!t)return;const a=JSON.parse(t);if(!a||typeof a!="object")return;typeof a.selectedMember=="string"&&a.selectedMember&&(e.selectedMember=a.selectedMember),(a.msgOrder==="asc"||a.msgOrder==="desc")&&(e.msgOrder=a.msgOrder),typeof a.msgType=="string"&&(e.msgType=a.msgType),typeof a.blogGroup=="string"&&a.blogGroup&&(e.blogGroup=a.blogGroup),typeof a.blogAuthor=="string"&&(e.blogAuthor=a.blogAuthor),(a.blogReadMode==="ja-zh"||a.blogReadMode==="ja"||a.blogReadMode==="zh")&&(e.blogReadMode=a.blogReadMode),typeof a.gallerySource=="string"&&a.gallerySource&&(e.gallerySource=a.gallerySource),typeof a.galleryMember=="string"&&(e.galleryMember=a.galleryMember),(a.galleryOrder==="asc"||a.galleryOrder==="desc")&&(e.galleryOrder=a.galleryOrder),(a.galleryLayout==="masonry"||a.galleryLayout==="grid")&&(e.galleryLayout=a.galleryLayout),typeof a.letterMember=="string"&&a.letterMember&&(e.letterMember=a.letterMember)}catch{}}function V(){try{localStorage.setItem(Qe,JSON.stringify({selectedMember:e.selectedMember||"",msgOrder:e.msgOrder||"desc",msgType:e.msgType||"",blogGroup:e.blogGroup||"all",blogAuthor:e.blogAuthor||"",blogReadMode:e.blogReadMode||"ja-zh",gallerySource:e.gallerySource||"all",galleryMember:e.galleryMember||"",galleryOrder:e.galleryOrder||"desc",galleryLayout:e.galleryLayout||"masonry",letterMember:e.letterMember||""}))}catch{}}ut();function pt(){const t=Be.settings||{};if(t.accent&&document.documentElement.style.setProperty("--accent",t.accent),t.radius&&document.documentElement.style.setProperty("--radius",t.radius),Be.preview){const a=document.getElementById("previewBanner"),l=document.getElementById("previewThemeName");a&&a.classList.remove("hidden"),l&&Be.name&&(l.textContent=Be.name)}}function ht(){var a;localStorage.getItem("sakamichi_v2_color_scheme")==="dark"&&document.documentElement.setAttribute("data-theme","dark"),(a=document.getElementById("themeToggle"))==null||a.addEventListener("click",()=>{const l=document.documentElement.getAttribute("data-theme")==="dark"?"light":"dark";document.documentElement.setAttribute("data-theme",l),typeof me.onThemeChange=="function"&&me.onThemeChange(l),localStorage.setItem("sakamichi_v2_color_scheme",l)})}async function j(t,a){const l=await fetch(t,Object.assign({credentials:"same-origin"},a||{}));if(!l.ok){let s=`HTTP ${l.status}`;try{const i=await l.json();i&&(Array.isArray(i.errors)&&i.errors[0]?s=String(i.errors[0]):i.msg?s=String(i.msg):i.message&&(s=String(i.message)))}catch{}throw new Error(s)}return await l.json()}function b(t){return String(t??"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;")}function W(t){const a=String(t||"").toLowerCase();return a.includes("nogi")||a.includes("乃木")?"nogizaka":a.includes("saku")||a.includes("櫻")||a.includes("樱")?"sakurazaka":a.includes("hina")||a.includes("日向")?"hinatazaka":"other"}function J(t){const a=W(t);return a==="nogizaka"?"乃木坂46":a==="sakurazaka"?"櫻坂46":a==="hinatazaka"?"日向坂46":t||"坂道"}function We(t){const a=W(t);return a==="nogizaka"?"#7c4da8":a==="sakurazaka"?"#e27ba6":a==="hinatazaka"?"#4aa8e0":"#767087"}function K(t){return Number(t||0).toLocaleString("zh-CN")}function xe(t){const a=String(t||"").trim();return a?!/^\/api\/archive\/(media|blog_media)\//i.test(a)||/[?&]thumb=/.test(a)?a:a+(a.includes("?")?"&thumb=1":"?thumb=1"):""}function Je(t){const a=String(t||"").trim();return a?/^(https?:\/\/|\/api\/|\/blog_media\/|\/media\/)/i.test(a)?a:"/api/archive/blog_media/"+a.replace(/\\/g,"/").replace(/^data\/blog_images\//i,"").replace(/^\/+/,"").split("/").map(encodeURIComponent).join("/"):""}function Z(t){e.section=t,document.querySelectorAll(".topnav .nav-item").forEach(a=>{a.classList.toggle("active",a.getAttribute("data-nav")===t)})}function we(t){try{const a=sessionStorage.getItem("st_spa_fc_"+t);return a==="1"?!0:a!=="0"}catch{return!0}}function De(t){const a=!we(t);try{sessionStorage.setItem("st_spa_fc_"+t,a?"1":"0")}catch{}return a}function D(t){const a=String(t||"").trim();if(!a)return"";if(/^\d{4}-\d{2}-\d{2}T/.test(a)){const l=new Date(a);if(!isNaN(l.getTime())){const s=i=>String(i).padStart(2,"0");return`${l.getFullYear()}-${s(l.getMonth()+1)}-${s(l.getDate())} ${s(l.getHours())}:${s(l.getMinutes())}`}}return a.replace("T"," ").slice(0,16)}function ne(t){return{name:t.name||"",display:String(t.display||t.name||"").replace(/_/g," "),group:t.group||"",count:(t.stats&&t.stats.total!=null?t.stats.total:t.total!=null?t.total:t.count)||0,letters_total:t.letters_total||0}}function Ke(t){const a=i=>String(i||"").replace(/[\s　_]+/g,"").toLowerCase(),l=a(t);if(!l)return"";const s=(e.members||[]).find(i=>a(i.name)===l||a(i.display)===l);return s?s.name:String(t||"")}function oe(t){return String(t||"").replace(/_/g," ").replace(/^[💜🌸💙🤍💚💛\s]*(?:乃木坂46|櫻坂46|樱坂46|日向坂46)\s*[·•・]\s*/u,"").trim()}function bt(t,a){const l=t.member||t.author||"",s=oe(t.member_name||t.member_display||l),i=t.group||t.group_key||a.get(l)||a.get(s)||"",d=t.url||t.thumb_url||t.thumb||"";return{id:t.id!=null?String(t.id):"",blog_id:t.blog_id!=null?String(t.blog_id):"",url:d,thumb:t.thumb_url||t.thumb||xe(d),member:s,member_dir:t.member_dir||l||s,group:i,source:t.source||(t.type==="blog"||t.blog_id?"blog":"message"),caption:t.caption||t.title||t.text||"",published_at:D(t.published_at||t.date||t.time||""),w:Number(t.w||t.width||0),h:Number(t.h||t.height||0)}}function Ze(){e.carouselTimer&&(clearInterval(e.carouselTimer),e.carouselTimer=null)}function ft(t){const a=window.innerWidth>=769,l=a?240:250,s=t.w>0&&t.h>0?t.w/t.h:.78,i=Math.max(165,Math.round(l*s));return a?`min(400px, ${i}px)`:`min(82vw, ${i}px)`}function Xe(t){return t?typeof t=="string"?t:t.ym?String(t.ym):t.value?String(t.value):t.year&&t.month?`${t.year}-${String(t.month).padStart(2,"0")}`:"":""}let he=null;function be(){if(he)try{he.abort()}catch{}return he=typeof AbortController<"u"?new AbortController:null,he?he.signal:void 0}function fe(t){const a=document.getElementById("appMain");if(a){if(t==="home"){a.innerHTML=`
        <div class="sk-card-shell" style="height:210px;margin-bottom:18px;display:flex;align-items:center;justify-content:space-between;gap:24px;">
          <div style="flex:1;max-width:440px;">
            <div class="sk-box sk-line" style="width:140px;height:12px;"></div>
            <div class="sk-box sk-line" style="width:260px;height:36px;margin:12px 0;"></div>
            <div class="sk-box sk-line" style="width:90%;height:14px;"></div>
            <div class="sk-box" style="width:130px;height:38px;margin-top:18px;"></div>
          </div>
          <div class="sk-box" style="width:320px;height:140px;max-width:40%;"></div>
        </div>
        <div class="stats-card" style="padding:20px;">
          <div class="stats-grid" style="gap:16px;">
            ${[1,2,3,4].map(()=>'<div><div class="sk-box sk-line" style="width:80px;"></div><div class="sk-box sk-line" style="width:120px;height:28px;"></div><div class="sk-box sk-line" style="width:100px;height:11px;margin:0;"></div></div>').join("")}
          </div>
        </div>
        <div class="photo-grid">
          ${[1,2,3,4,5].map(()=>'<div class="photo-card"><div class="sk-box" style="aspect-ratio:1/1;border-radius:0;"></div><div class="photo-meta"><div class="sk-box sk-line" style="width:65%;"></div><div class="sk-box sk-line" style="width:90%;height:11px;margin:0;"></div></div></div>').join("")}
        </div>
      `;return}if(t==="gallery"){a.innerHTML=`
        <div class="sk-card-shell" style="height:64px;margin-bottom:18px;display:flex;align-items:center;gap:10px;">
          <div class="sk-box" style="width:80px;height:32px;"></div>
          <div class="sk-box" style="width:80px;height:32px;"></div>
          <div class="sk-box" style="width:150px;height:32px;"></div>
        </div>
        <div class="gallery-grid">
          ${[1,2,3,4,5,6,7,8].map(()=>'<div class="photo-card"><div class="sk-box" style="aspect-ratio:3/4;border-radius:0;"></div><div class="photo-meta"><div class="sk-box sk-line" style="width:60%;margin:0;"></div></div></div>').join("")}
        </div>
      `;return}a.innerHTML=`
      <div class="sk-card-shell" style="height:64px;margin-bottom:18px;display:flex;align-items:center;gap:10px;">
        <div class="sk-box" style="width:140px;height:34px;"></div>
        <div class="sk-box" style="width:110px;height:34px;"></div>
        <div class="sk-box" style="width:90px;height:34px;"></div>
      </div>
      <div style="display:flex;flex-direction:column;gap:12px;">
        ${[1,2,3,4,5].map(()=>`
          <div class="sk-card-shell">
            <div style="display:flex;justify-content:space-between;margin-bottom:12px;">
              <div class="sk-box" style="width:140px;height:14px;"></div>
              <div class="sk-box" style="width:90px;height:12px;"></div>
            </div>
            <div class="sk-box sk-line" style="width:92%;"></div>
            <div class="sk-box sk-line" style="width:74%;margin:0;"></div>
          </div>
        `).join("")}
      </div>
    `}}async function et(){if(Z("home"),e.homeLoading)return e.homeLoading;const t="sakamichi_time_spa_home_v1";if(!e.home){let a=!1;try{const l=localStorage.getItem(t);if(l){const s=JSON.parse(l);if(s&&s.summary){if(e.home=s,e.members=(s.members||[]).map(ne),!e.selectedMember&&e.members.length){const i=e.members.find(d=>(d.count||0)>0)||e.members[0];e.selectedMember=i.name}Ae(),a=!0}}}catch{}return a||fe("home"),e.homeLoading=(async()=>{try{const l=await j("/api/archive/home");e.home=l;try{localStorage.setItem(t,JSON.stringify(l))}catch{}const s=Array.isArray(l.members)?l.members:[];if(s.length&&(e.members=s.map(ne)),!e.selectedMember&&e.members.length){const i=e.members.find(d=>(d.count||0)>0)||e.members[0];e.selectedMember=i.name}e.section==="home"&&Ae()}catch(l){a||(document.getElementById("appMain").innerHTML=`<div class="loading-box">加载首页失败：${b(l&&l.message?l.message:"网络错误")}</div>`)}finally{e.homeLoading=null}})(),e.homeLoading}Ae()}function Ae(){var U,Me,Ee,ke,_e,Ie,Se,Le;const t=document.getElementById("appMain"),a=e.home||{},l=a.summary||{},s=a.stats||{},i=l.total_messages!=null?l.total_messages:s.messages||0,d=l.total_blogs!=null?l.total_blogs:s.blogs||0,r=l.total_media!=null?l.total_media:s.photos||0,c=l.member_count!=null?l.member_count:s.members||e.members.length,o=l.today_stats&&l.today_stats.messages||0,n=l.today_stats&&l.today_stats.blogs||0,g=l.first_date&&l.last_date?`${l.first_date} — ${l.last_date}`:l.date_span||"持续收录中",p=D(l.last_updated||""),E=new Map;(e.members||[]).forEach(m=>{m.group&&(E.set(m.name,m.group),E.set(m.display,m.group))});const B=(Array.isArray(a.recent_pics)&&a.recent_pics.length?a.recent_pics:Array.isArray(a.latest_photos)?a.latest_photos:[]).map(m=>bt(m,E)).filter(m=>e.homeGalleryGroup==="all"?!0:W(m.group)===e.homeGalleryGroup).slice(0,12),M={};(a.blog_groups||[]).forEach(m=>{M[W(m.key||m.name)]=m});const x={nogizaka:0,sakurazaka:0,hinatazaka:0};(e.members||[]).forEach(m=>{const w=W(m.group);w in x&&(x[w]+=Number(m.count||0))});const T=Array.isArray(a.recent_feed)?a.recent_feed:[],C=(T.filter(m=>m.type==="msg").length?T.filter(m=>m.type==="msg"):a.recent_messages||a.latest_messages||[]).slice(0,6),I=(Array.isArray(a.recent_blogs)&&a.recent_blogs.length?a.recent_blogs:T.filter(m=>m.type==="blog").length?T.filter(m=>m.type==="blog"):a.latest_blogs||[]).slice(0,6),k=o>0?`持续归档 <span class="stat-delta-pill">+${o} 今日</span>`:`今日 +${o}`,A=n>0?`3 个团体 <span class="stat-delta-pill">+${n} 今日</span>`:`3 个团体 · 今日 +${n}`;t.innerHTML=`
      <section class="hero-card">
        <div class="hero-left">
          <div class="hero-kicker"><img src="${ge.triSlash||""}" alt="" /><span>SAKAMICHI ARCHIVE</span></div>
          <h1 class="hero-title">坂道<span class="hl">时光</span>归档</h1>
          <p class="hero-desc">收藏乃木坂46、櫻坂46与日向坂46的成员消息、官方博客与写真。</p>
          <div class="hero-actions">
            <button type="button" class="btn-primary" id="heroGalleryBtn">浏览写真 →</button>
            <button type="button" class="btn-link" id="heroChannelBtn">进入归档频道 ›</button>
          </div>
        </div>
        <div class="hero-art"><img src="${ge.heroCards||""}" alt="三坂46典藏票根" /></div>
      </section>

      <section class="stats-card">
        <div class="stats-grid">
          <div class="stat-cell" data-jump="messages">
            <div class="stat-label"><span class="stat-dot" style="background:#7c4da8"></span><span>Message 消息</span></div>
            <div class="stat-val">${K(i)}<span class="stat-unit">条</span></div>
            <div class="stat-sub">${c} 位归档成员 · ${k}</div>
          </div>
          <div class="stat-cell" data-jump="blogs">
            <div class="stat-label"><span class="stat-dot" style="background:#e27ba6"></span><span>官方博客</span></div>
            <div class="stat-val">${K(d)}<span class="stat-unit">篇</span></div>
            <div class="stat-sub">${A}</div>
          </div>
          <div class="stat-cell" data-jump="gallery">
            <div class="stat-label"><span class="stat-dot" style="background:#4aa8e0"></span><span>全域媒体</span></div>
            <div class="stat-val">${K(r)}<span class="stat-unit">项</span></div>
            <div class="stat-sub">消息媒体与官方博客高清写真</div>
          </div>
          <div class="stat-cell" data-jump="blogs">
            <div class="stat-label"><span class="stat-dot" style="background:#eab308"></span><span>归档年谱</span></div>
            <div class="stat-val span-val">${b(g)}</div>
            <div class="stat-sub">最近更新 ${b(p||"实时同步")}</div>
          </div>
        </div>
        <div class="stats-foot">
          <span class="live-dot"></span>
          <span>实时监控中</span>
          <span>|</span>
          <span>历史消息与官方博客已同步</span>
        </div>
      </section>

      <section>
        <div class="sec-head">
          <div class="sec-title-wrap">
            <h2 class="sec-title"><img src="${ge.triSlash||""}" alt="" /><span>综合写真画廊</span></h2>
            <span class="sec-en">PHOTO GALLERY</span>
          </div>
          <div class="sec-tools">
            <div class="pill-group" id="homePhotoGroupPills">
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="all"?"active":""}" data-g="all">全部</button>
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="nogizaka"?"active":""}" data-g="nogizaka"><span class="gdot" style="background:#7c4da8"></span>乃木坂</button>
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="sakurazaka"?"active":""}" data-g="sakurazaka"><span class="gdot" style="background:#e27ba6"></span>櫻坂</button>
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="hinatazaka"?"active":""}" data-g="hinatazaka"><span class="gdot" style="background:#4aa8e0"></span>日向坂</button>
            </div>
            <button type="button" class="more-link" id="homeMoreGallery">查看相册 ↗</button>
          </div>
        </div>
        <div class="carousel-wrap" id="homeCarouselWrap">
          ${B.length>1?'<button type="button" class="carousel-arrow prev" id="carPrev" aria-label="上一张">‹</button>':""}
          <div class="carousel-track" id="homePhotoGrid">
            ${B.length?B.map((m,w)=>`
              <article class="carousel-card" data-pidx="${w}" style="width:${ft(m)}">
                <div class="carousel-thumb-wrap">
                  <img src="${b(m.thumb||m.url)}" alt="" loading="lazy" />
                  <span class="photo-badge"><span class="gdot" style="background:${We(m.group)}"></span>${b(J(m.group))}</span>
                  <span class="photo-zoom">⤢</span>
                </div>
                <div class="photo-meta">
                  <div class="photo-meta-top">
                    <span class="photo-author">${b(m.member)}</span>
                    <span class="photo-src">${m.source==="blog"?"官方博客":"消息写真"}</span>
                  </div>
                  <div class="photo-cap">${b(m.caption||m.published_at||"高清写真")}</div>
                </div>
              </article>
            `).join(""):'<div class="loading-box" style="width:100%">该团体暂无最新写真</div>'}
          </div>
          ${B.length>1?'<button type="button" class="carousel-arrow next" id="carNext" aria-label="下一张">›</button>':""}
        </div>
        ${B.length>1?`<div class="carousel-dots" id="homeCarouselDots">${B.map((m,w)=>`<button type="button" class="carousel-dot ${w===0?"active":""}" data-dot="${w}" aria-label="第 ${w+1} 张"></button>`).join("")}</div>`:""}
      </section>

      <section id="channelSection">
        <div class="sec-head">
          <div class="sec-title-wrap">
            <h2 class="sec-title"><img src="${ge.triSlash||""}" alt="" /><span>三坂归档频道</span></h2>
            <span class="sec-en">GROUP CHANNELS</span>
          </div>
        </div>
        <div class="channel-grid">
          <article class="channel-card nogi" data-channel="nogizaka">
            <span class="channel-arrow">↗</span>
            <div>
              <div class="channel-en">NOGIZAKA46</div>
              <div class="channel-name">乃木坂46</div>
            </div>
            <div class="channel-stats">Message ${K(x.nogizaka)} · 博客 ${K((U=M.nogizaka)==null?void 0:U.total)}</div>
          </article>
          <article class="channel-card saku" data-channel="sakurazaka">
            <span class="channel-arrow">↗</span>
            <div>
              <div class="channel-en">SAKURAZAKA46</div>
              <div class="channel-name">櫻坂46</div>
            </div>
            <div class="channel-stats">Message ${K(x.sakurazaka)} · 博客 ${K((Me=M.sakurazaka)==null?void 0:Me.total)}</div>
          </article>
          <article class="channel-card hina" data-channel="hinatazaka">
            <span class="channel-arrow">↗</span>
            <div>
              <div class="channel-en">HINATAZAKA46</div>
              <div class="channel-name">日向坂46</div>
            </div>
            <div class="channel-stats">Message ${K(x.hinatazaka)} · 博客 ${K((Ee=M.hinatazaka)==null?void 0:Ee.total)}</div>
          </article>
        </div>
      </section>

      <section class="dual-grid">
        <div class="panel-card">
          <div class="panel-head">
            <h3 class="panel-title">最新消息动态 <span class="panel-title-en">Messages</span></h3>
            <button type="button" class="more-link" data-jump="messages">更多 →</button>
          </div>
          ${C.map((m,w)=>{const R=String(m.member_display||m.member||"").replace(/_/g," "),F=m.group||E.get(m.member||"")||"",y=D(m.published_at||m.time||m.date||"").slice(5,16),v=m.translation||m.translated_text||m.text||m.preview||"[媒体消息]";return`
            <div class="feed-row" data-home-midx="${w}">
              <div class="feed-top">
                <span class="feed-author">${b(R)} <span style="color:var(--muted);font-weight:400">${b(J(F))}</span></span>
                <span class="feed-time">${b(y)}</span>
              </div>
              <div class="feed-text">${b(v)}</div>
            </div>
          `}).join("")}
        </div>
        <div class="panel-card">
          <div class="panel-head">
            <h3 class="panel-title">最新公式博客 <span class="panel-title-en">Blog</span></h3>
            <button type="button" class="more-link" data-jump="blogs">更多 →</button>
          </div>
          ${I.map(m=>{const w=String(m.title||"无标题").trim(),R=String(m.title_zh||"").trim(),F=!!(R&&R!==w);return`
            <div class="feed-row" data-blog-id="${b(m.id)}">
              ${F?`<div class="blog-row-title-jp">${b(w)}</div>`:""}
              <div class="feed-top">
                <span class="feed-author">${b(F?R:w)}</span>
                <span class="feed-time">${b(D(m.date||m.published_at||"").slice(5,16))}</span>
              </div>
              <div class="feed-text">${b(J(m.group||m.group_key))} · ${b(m.author||"")}</div>
            </div>
          `}).join("")}
        </div>
      </section>
    `,(ke=document.getElementById("heroGalleryBtn"))==null||ke.addEventListener("click",()=>X()),(_e=document.getElementById("heroChannelBtn"))==null||_e.addEventListener("click",()=>{var m;(m=document.getElementById("channelSection"))==null||m.scrollIntoView({behavior:"smooth"})}),(Ie=document.getElementById("homeMoreGallery"))==null||Ie.addEventListener("click",()=>X()),t.querySelectorAll("[data-jump]").forEach(m=>{m.addEventListener("click",()=>gt(m.getAttribute("data-jump")))}),t.querySelectorAll("#homePhotoGroupPills .pill-btn").forEach(m=>{m.addEventListener("click",()=>{e.homeGalleryGroup=m.getAttribute("data-g")||"all",Ae()})}),t.querySelectorAll("#homePhotoGrid .carousel-card").forEach(m=>{m.addEventListener("click",()=>{const w=Number(m.getAttribute("data-pidx")||0);ae(B,w)})}),Ze();const L=document.getElementById("homePhotoGrid"),$=document.getElementById("homeCarouselWrap"),O=Array.from(document.querySelectorAll("#homeCarouselDots .carousel-dot"));e.carouselIdx=0;function P(m){e.carouselIdx=m,O.forEach((w,R)=>w.classList.toggle("active",R===m))}function q(m){if(!L)return;const R=L.querySelectorAll(".carousel-card")[m];R&&(L.scrollTo({left:R.offsetLeft-L.offsetLeft,behavior:"smooth"}),P(m))}L&&B.length>1&&(L.addEventListener("scroll",()=>{const m=Array.from(L.querySelectorAll(".carousel-card"));let w=0,R=1/0;m.forEach((F,y)=>{const v=Math.abs(F.offsetLeft-L.offsetLeft-L.scrollLeft);v<R&&(R=v,w=y)}),P(w)},{passive:!0}),O.forEach(m=>m.addEventListener("click",()=>q(Number(m.getAttribute("data-dot")||0)))),(Se=document.getElementById("carPrev"))==null||Se.addEventListener("click",()=>q(Math.max(0,e.carouselIdx-1))),(Le=document.getElementById("carNext"))==null||Le.addEventListener("click",()=>q((e.carouselIdx+1)%B.length)),$==null||$.addEventListener("mouseenter",()=>{e.carouselPaused=!0}),$==null||$.addEventListener("mouseleave",()=>{e.carouselPaused=!1}),$==null||$.addEventListener("touchstart",()=>{e.carouselPaused=!0},{passive:!0}),$==null||$.addEventListener("touchend",()=>{e.carouselPaused=!1},{passive:!0}),e.carouselTimer=setInterval(()=>{if(e.section!=="home"||e.carouselPaused||document.hidden||!document.getElementById("lightbox").classList.contains("hidden"))return;const m=L.scrollLeft+L.clientWidth>=L.scrollWidth-8;q(m?0:Math.min(B.length-1,e.carouselIdx+1))},4500)),t.querySelectorAll("[data-channel]").forEach(m=>{m.addEventListener("click",()=>{e.blogGroup=m.getAttribute("data-channel")||"all",e.blogAuthor="",Y(!0)})}),t.querySelectorAll("[data-home-midx]").forEach(m=>{m.addEventListener("click",()=>{const w=C[Number(m.getAttribute("data-home-midx"))];if(!w)return;const R=Ke(w.member||w.member_display||""),F=D(w.published_at||w.time||w.date||"");R&&(e.selectedMember=R),e.selectedMonth=F.length>=7?F.slice(0,7):"",e.selectedDate="",e.msgType="",e.msgQuery="",e.jumpMsgId=String(w.id||""),N(!0)})}),t.querySelectorAll("[data-blog-id]").forEach(m=>{m.addEventListener("click",()=>ze(m.getAttribute("data-blog-id")))})}let Te=null;function Ce(){Te&&(Te(),Te=null)}function ye(t,a){const l=document.getElementById(t);if(!l)return;const{options:s=[],value:i="",allowAll:d=!1,allLabel:r="全部成员",unit:c="",triggerText:o="",onChange:n=()=>{}}=a,g=s.find(x=>x.value===i),p=o||(g?`${g.label}${g.count?` (${g.count}${c})`:""}`:r);l.innerHTML=`
      <div class="gm-wrap">
        <button type="button" class="gm-trigger" data-gm-btn>
          <span class="gm-trigger-label">${b(p)}</span>
          <span style="opacity:.65;font-size:11px;">▾</span>
        </button>
        <div class="gm-pop hidden" data-gm-pop>
          <div class="gm-search-box">
            <input type="search" class="gm-search-input" data-gm-search placeholder="搜索成员 / 作者…" />
          </div>
          <div class="gm-list" data-gm-list></div>
        </div>
      </div>
    `;const E=l.querySelector("[data-gm-btn]"),S=l.querySelector("[data-gm-pop]"),h=l.querySelector("[data-gm-search]"),u=l.querySelector("[data-gm-list]"),B={};function M(x){const T=(x||"").trim().toLowerCase(),C={nogizaka:[],sakurazaka:[],hinatazaka:[],other:[]};s.forEach(L=>{if(T&&!L.label.toLowerCase().includes(T)&&!L.value.toLowerCase().includes(T))return;const $=W(L.group);(C[$]||C.other).push(L)});const I=[["nogizaka","乃木坂46","#7c4da8"],["sakurazaka","櫻坂46","#e27ba6"],["hinatazaka","日向坂46","#4aa8e0"],["other","运营 / 其他","#767087"]];let k="";d&&!T&&(k+=`<button type="button" class="gm-opt ${i?"":"active"}" data-gm-val=""><span>${b(r)}</span><span class="gm-opt-cnt">${s.length}</span></button>`);let A=!1;I.forEach(([L,$,O])=>{const P=C[L];if(!P.length)return;A=!0;const q=!T&&!!B[L];k+=`
          <button type="button" class="gm-group-hd" data-gm-g="${L}">
            <span class="gm-group-left"><span class="gdot" style="background:${O}"></span><span>${$} (${P.length})</span></span>
            <span>${q?"▸":"▾"}</span>
          </button>
        `,q||P.forEach(U=>{k+=`<button type="button" class="gm-opt ${U.value===i?"active":""}" data-gm-val="${b(U.value)}"><span>${b(U.label)}</span>${U.count?`<span class="gm-opt-cnt">${U.count}${c}</span>`:""}</button>`})}),A||(k+='<div style="padding:18px;text-align:center;color:var(--muted);font-size:12px;">无匹配结果</div>'),u.innerHTML=k,u.querySelectorAll("[data-gm-g]").forEach(L=>{L.addEventListener("click",$=>{$.stopPropagation();const O=L.getAttribute("data-gm-g");B[O]=!B[O],M(h.value)})}),u.querySelectorAll("[data-gm-val]").forEach(L=>{L.addEventListener("click",()=>{const $=L.getAttribute("data-gm-val")||"";Ce(),n($)})})}E.addEventListener("click",x=>{x.stopPropagation();const T=S.classList.contains("hidden");if(Ce(),!T)return;S.classList.remove("hidden"),E.classList.add("open"),M(""),setTimeout(()=>h.focus(),20);const C=k=>{l.contains(k.target)||Ce()},I=k=>{k.key==="Escape"&&Ce()};Re("click",C),Re("keydown",I),Te=()=>{S.classList.add("hidden"),E.classList.remove("open"),document.removeEventListener("click",C),document.removeEventListener("keydown",I)}}),h.addEventListener("input",()=>M(h.value))}let Q=null;function tt(t,a){Q&&(Q.disconnect(),Q=null);const l=document.getElementById(t);!l||typeof IntersectionObserver>"u"||(Q=new IntersectionObserver(s=>{s.some(i=>i.isIntersecting)&&!e.loadingMore&&a()},{rootMargin:"320px"}),Q.observe(l))}async function N(t=!0){Z("messages");const a=++e.msgReqVer,l=document.getElementById("appMain");t?e.messages.length||fe("messages"):e.loadingMore=!0;const s=t?be():void 0;try{if(!e.members.length){const c=await j("/api/archive/members").catch(()=>({members:[]}));e.members=(c.members||[]).map(ne)}if(!e.selectedMember&&e.members.length){const c=e.members.find(o=>(o.count||0)>0)||e.members[0];e.selectedMember=c.name}if(t){e.msgPage=1,e.messages=[];const c=e.monthsCache[e.selectedMember];if(c)e.months=c;else{const n=await j(`/api/archive/months?member=${encodeURIComponent(e.selectedMember)}`).catch(()=>({months:[]}));if(a!==e.msgReqVer)return;e.months=n.months||[],e.monthsCache[e.selectedMember]=e.months}const o=e.months.map(Xe).filter(Boolean);(!e.selectedMonth||!o.includes(e.selectedMonth))&&(e.selectedMonth=o[0]||"")}if(!e.msgQuery.trim()&&!e.selectedMonth){e.messages=[],e.msgHasMore=!1,je();return}let i;if(e.msgQuery.trim()){const c=e.msgType?`&type=${encodeURIComponent(e.msgType)}`:"";i=`/api/archive/search?member=${encodeURIComponent(e.selectedMember)}&q=${encodeURIComponent(e.msgQuery.trim())}&page=${e.msgPage}&order=${e.msgOrder}${c}`}else{const c=e.selectedMonth.split("-"),o=`&year=${Number(c[0])}&month=${Number(c[1])}`,n=e.msgType?`&type=${encodeURIComponent(e.msgType)}`:"",g=e.selectedDate?120:30;i=`/api/archive/messages?member=${encodeURIComponent(e.selectedMember)}&page=${e.msgPage}&per_page=${g}&order=${e.msgOrder}${o}${n}`}const d=await j(i,s?{signal:s}:void 0);if(a!==e.msgReqVer)return;let r=d.messages||d.items||d.results||[];e.selectedDate&&(r=r.filter(c=>String(c.published_at||c.time||c.created_at||"").startsWith(e.selectedDate))),e.messages=t?r:e.messages.concat(r),e.msgHasMore=!e.selectedDate&&!!(d.total_pages&&d.total_pages>e.msgPage||d.has_more),je()}catch(i){if(i&&i.name==="AbortError"||a!==e.msgReqVer)return;l.innerHTML=`<div class="loading-box">加载消息失败：${b(i&&i.message?i.message:"网络错误")}</div>`}finally{e.loadingMore=!1}}function yt(t){const a=String(t||"").match(/(\d{4})[-/](\d{2})[-/](\d{2})/);if(!a)return{key:"",label:""};const l=`${a[1]}.${a[2]}.${a[3]}`,s=new Date(Number(a[1]),Number(a[2])-1,Number(a[3])),i=["星期日","星期一","星期二","星期三","星期四","星期五","星期六"],d=Number.isNaN(s.getTime())?"":i[s.getDay()];return{key:l,label:d?`${l} · ${d}`:l}}function vt(t){const a=W(t);return a==="nogizaka"?"NOGIZAKA46 VOICE":a==="sakurazaka"?"SAKURAZAKA46 VOICE":a==="hinatazaka"?"HINATAZAKA46 VOICE":"MEMBER VOICE"}function $t(t,a){const l=W(t)||"hinatazaka",s={nogizaka:["#8f65c4","#5c3690","#cbb2f0","N46"],sakurazaka:["#ee9fc0","#c95384","#f8d4e3","S46"],hinatazaka:["#72c3f2","#328ec9","#c8ebfc","H46"]},[i,d,r,c]=s[l]||s.hinatazaka,o=`v-${b(l)}-${b(String(a))}`;return`
      <div class="voice-vinyl-stage" aria-hidden="true">
        <svg class="voice-vinyl-disc" viewBox="0 0 88 88" fill="none">
          <defs>
            <radialGradient id="vd-${o}" cx="45%" cy="40%" r="55%">
              <stop offset="0%" stop-color="#35384a"/>
              <stop offset="55%" stop-color="#181924"/>
              <stop offset="100%" stop-color="#0d0e15"/>
            </radialGradient>
            <linearGradient id="vs-${o}" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#ffffff" stop-opacity="0.22"/>
              <stop offset="45%" stop-color="#ffffff" stop-opacity="0"/>
              <stop offset="100%" stop-color="#ffffff" stop-opacity="0.14"/>
            </linearGradient>
          </defs>
          <circle cx="44" cy="44" r="41" fill="url(#vd-${o})" stroke="rgba(255,255,255,0.18)" stroke-width="0.9"/>
          <circle cx="44" cy="44" r="36.5" stroke="rgba(255,255,255,0.09)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="32" stroke="rgba(255,255,255,0.08)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="27.5" stroke="rgba(255,255,255,0.09)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="23" stroke="rgba(255,255,255,0.07)" stroke-width="0.6"/>
          <path d="M 15,24 A 34,34 0 0 1 64,15 L 44,44 Z" fill="url(#vs-${o})"/>
          <path d="M 73,64 A 34,34 0 0 1 24,73 L 44,44 Z" fill="url(#vs-${o})"/>
          <circle cx="44" cy="44" r="15.5" fill="${i}"/>
          <circle cx="44" cy="44" r="13" stroke="${r}" stroke-opacity="0.65" stroke-width="0.8"/>
          <text x="44" y="48" text-anchor="middle" fill="#ffffff" font-family="Georgia, serif" font-size="10.5" font-style="italic" font-weight="700">46</text>
          <circle cx="44" cy="44" r="3.2" fill="#181924" stroke="#ffffff" stroke-opacity="0.7" stroke-width="0.8"/>
        </svg>
        <div class="voice-sleeve" style="background:linear-gradient(135deg, ${i}, ${d});">
          <span class="voice-sleeve-kicker">ON AIR</span>
          <span class="voice-sleeve-code">${c}</span>
        </div>
      </div>
    `}function je(){var o,n,g,p,E,S;const t=document.getElementById("appMain");e.members.map(h=>`<option value="${b(h.name)}" ${h.name===e.selectedMember?"selected":""}>${b((h.display||h.name).replace(/_/g," "))} (${h.count||0})</option>`).join("");const a=(e.months||[]).length?(e.months||[]).map(h=>{const u=Xe(h),B=typeof h=="object"&&h&&h.count?` (${h.count})`:"";return u?`<option value="${b(u)}" ${u===e.selectedMonth?"selected":""}>${b(u)}${B}</option>`:""}).filter(Boolean).join(""):'<option value="">暂无月份</option>',l=we("messages"),s=e.members.find(h=>h.name===e.selectedMember),d={"":"全部类型",text:"文字",picture:"图片",voice:"语音",video:"视频"}[e.msgType]||e.msgType||"全部类型",r=[s?s.display:e.selectedMember,e.selectedDate||e.selectedMonth||"全部时间",d].filter(Boolean).join(" · ");t.innerHTML=`
      <section class="filter-bar ${l?"is-collapsed-bar":""}">
        <div class="filter-collapse-hd" id="msgCollapseHd">
          <span class="filter-collapse-summary ${l?"is-summary":""}">${b(l?r:"消息筛选条件")}</span>
          <button type="button" class="filter-collapse-btn" id="msgCollapseBtn" aria-expanded="${!l}">${l?"筛选 ▾":"收起 ▴"}</button>
        </div>
        <div class="filter-body ${l?"is-collapsed":""}">
          <div class="filter-row filter-row-msg-primary">
            <div id="msgMemberMount" class="gm-host gm-host-full"></div>
            <div class="filter-inline-pair">
              <select class="ctrl-select" id="msgMonthSel">${a}</select>
              <button type="button" class="chip-btn filter-cal-btn ${e.selectedDate?"active":""}" id="msgCalBtn">📅 ${e.selectedDate||"月历定位"}</button>
              ${e.selectedDate?'<button type="button" class="chip-btn filter-clear-btn" id="msgCalClear" aria-label="清除日期">✕</button>':""}
            </div>
            <div class="filter-chip-strip filter-chip-strip-5">
              ${[["","全部"],["text","文字"],["picture","图片"],["voice","语音"],["video","视频"]].map(([h,u])=>`<button type="button" class="chip-btn ${e.msgType===h?"active":""}" data-mtype="${h}">${u}</button>`).join("")}
            </div>
          </div>
          <div class="filter-row filter-row-search-pair">
            <button type="button" class="chip-btn filter-order-btn" id="msgOrderBtn">${e.msgOrder==="desc"?"↓ 最新优先":"↑ 最早优先"}</button>
            <input type="search" class="ctrl-input" id="msgSearchInput" value="${b(e.msgQuery)}" placeholder="检索当前成员消息…" />
          </div>
        </div>
      </section>
      <div class="msg-list">
        ${e.messages.length?(()=>{let h="";return e.messages.map((u,B)=>{const M=u.media_url||u.url||u.file_url||"",x=String(u.type||"").toLowerCase(),T=u.translated_text||u.translation||"",C=D(u.published_at||u.time||u.created_at||""),I=W(u.group||s&&s.group||"")||"hinatazaka",{key:k,label:A}=yt(u.published_at||u.time||u.created_at||C);let L="";k&&k!==h&&(h=k,L=`<div class="msg-date-divider"><span class="msg-date-pill">${b(A)}</span></div>`);let $="";M&&(x==="video"||/\.(mp4|mov|webm)(\?|$)/i.test(M)?$=`
                  <div class="msg-media">
                    <div class="msg-video-card">
                      <div class="msg-video-head"><span>● VIDEO · 成员影像</span><span>${b(J(I)||"ARCHIVE")}</span></div>
                      <video src="${b(M)}#t=0.001" controls playsinline preload="metadata"></video>
                    </div>
                  </div>`:x==="voice"||x==="audio"||/\.(m4a|mp3|ogg|wav)(\?|$)/i.test(M)?$=`
                  <div class="msg-media">
                    <div class="msg-voice-card" data-group="${b(I)}">
                      ${$t(I,B)}
                      <div class="voice-deck">
                        <div class="voice-deck-head">
                          <span class="voice-eyebrow">
                            <span class="voice-live-dot"></span>
                            <span class="voice-state-text">ON AIR · 成员语音</span>
                            <span class="voice-eq" aria-hidden="true"><span></span><span></span><span></span></span>
                          </span>
                          <span class="voice-group-badge">${b(vt(I))}</span>
                        </div>
                        <audio src="${b(M)}" controls></audio>
                      </div>
                    </div>
                  </div>`:$=`<div class="msg-media"><img src="${b(xe(M))}" alt="" loading="lazy" data-msg-img="${B}" /></div>`);const O=e.jumpMsgId&&String(u.id||"")===String(e.jumpMsgId);return`
              ${L}
              <article class="msg-card ${O?"highlight-jump":""}" data-msgid="${b(u.id||"")}">
                <div class="msg-head">
                  <span class="feed-author">${b(String(u.member_display||u.member||e.selectedMember).replace(/_/g," "))}</span>
                  <span class="feed-time">${b(C)}</span>
                </div>
                ${u.text?`<div class="msg-text ${T?"":"solo"}">${ee(u.text,e.msgQuery)}</div>`:""}
                ${T?`<div class="msg-zh">${ee(T,e.msgQuery)}</div>`:""}
                ${$}
              </article>
            `}).join("")})():'<div class="loading-box">暂无匹配消息</div>'}
      </div>
      ${e.msgHasMore?'<div class="load-more-wrap"><button type="button" class="btn-primary" id="msgMoreBtn">加载更多消息</button></div>':""}
    `,t.querySelectorAll(".msg-voice-card audio").forEach(h=>{const u=h.closest(".msg-voice-card"),B=u==null?void 0:u.querySelector(".voice-state-text");h.addEventListener("play",()=>{t.querySelectorAll(".msg-voice-card audio").forEach(x=>{if(x!==h&&!x.paused)try{x.pause()}catch{}}),u==null||u.classList.add("is-playing"),B&&(B.textContent="ON AIR · 播放中")});const M=()=>{u==null||u.classList.remove("is-playing"),B&&(B.textContent="ON AIR · 成员语音")};h.addEventListener("pause",M),h.addEventListener("ended",M)}),(o=document.getElementById("msgCollapseHd"))==null||o.addEventListener("click",()=>{De("messages"),je()}),ye("msgMemberMount",{options:e.members.map(h=>({value:h.name,label:h.display||h.name,group:h.group,count:h.count||0})),value:e.selectedMember,allowAll:!1,allLabel:"选择成员",unit:"条",onChange:h=>{e.selectedMember=h,e.selectedMonth="",e.selectedDate="",V(),N(!0)}}),(n=document.getElementById("msgMonthSel"))==null||n.addEventListener("change",h=>{e.selectedMonth=h.target.value,e.selectedDate="",N(!0)}),(g=document.getElementById("msgCalBtn"))==null||g.addEventListener("click",()=>it("messages")),(p=document.getElementById("msgCalClear"))==null||p.addEventListener("click",()=>{e.selectedDate="",N(!0)}),(E=document.getElementById("msgOrderBtn"))==null||E.addEventListener("click",()=>{e.msgOrder=e.msgOrder==="desc"?"asc":"desc",V(),N(!0)}),t.querySelectorAll("[data-mtype]").forEach(h=>{h.addEventListener("click",()=>{e.msgType=h.getAttribute("data-mtype")||"",V(),N(!0)})});const c=document.getElementById("msgSearchInput");if(c){let h=!1;if(c.addEventListener("compositionstart",()=>{h=!0}),c.addEventListener("compositionend",()=>{h=!1;const u=c.value;u!==e.msgQuery&&(e.msgQuery=u,clearTimeout(e._msgSearchTimer),e._msgSearchTimer=setTimeout(()=>{e._restoreFocusId="msgSearchInput",N(!0)},280))}),c.addEventListener("input",()=>{if(h)return;const u=c.value;e.msgQuery=u,clearTimeout(e._msgSearchTimer),e._msgSearchTimer=setTimeout(()=>{e._restoreFocusId="msgSearchInput",N(!0)},u.trim()?320:80)}),c.addEventListener("keydown",u=>{u.key==="Enter"&&(clearTimeout(e._msgSearchTimer),e.msgQuery=c.value,e._restoreFocusId="msgSearchInput",N(!0))}),e._restoreFocusId==="msgSearchInput"){e._restoreFocusId="",c.focus();try{c.setSelectionRange(c.value.length,c.value.length)}catch{}}}if((S=document.getElementById("msgMoreBtn"))==null||S.addEventListener("click",()=>{e.loadingMore||(e.msgPage+=1,N(!1))}),e.msgHasMore&&tt("msgMoreBtn",()=>{e.msgPage+=1,N(!1)}),t.querySelectorAll("[data-msg-img]").forEach(h=>{h.addEventListener("click",()=>{const u=e.messages[Number(h.getAttribute("data-msg-img"))];u&&ae([{url:u.media_url||u.url||u.file_url,member:u.member,caption:u.text,_allowSource:!1}],0)})}),e.jumpMsgId){const h=t.querySelector(`[data-msgid="${CSS.escape(String(e.jumpMsgId))}"]`);h&&setTimeout(()=>h.scrollIntoView({behavior:"smooth",block:"center"}),60),e.jumpMsgId=""}}async function Y(t=!0){Z("blogs");const a=++e.blogReqVer,l=document.getElementById("appMain"),s=e.blogGroup==="all"?["nogizaka","sakurazaka","hinatazaka"]:[e.blogGroup],i=typeof t=="number"?Math.max(1,Math.floor(t)):1,d=t===!0||i===1,r=be();e.blogPage=i,e.blogs=[],fe("blogs"),d&&e.blogAuthorsCache[e.blogGroup]&&(e.blogAuthors=e.blogAuthorsCache[e.blogGroup]);try{const c=e.blogAuthor?`&author=${encodeURIComponent(e.blogAuthor)}`:"",o=e.blogQuery.trim()?`&q=${encodeURIComponent(e.blogQuery.trim())}`:"",n=e.blogDate?`&date=${encodeURIComponent(e.blogDate)}`:"",g=e.blogAuthor?(e.blogAuthors||e.blogAuthorsCache.all||[]).find(M=>M.name===e.blogAuthor&&M.group):null,p=e.blogGroup==="all"&&g?[g.group]:s,E=e.blogDate?50:p.length>1&&!e.blogAuthor?4:12,S=await Promise.all(p.map(M=>j(`/api/archive/blogs?group=${encodeURIComponent(M)}&page=${e.blogPage}&per_page=${E}${c}${o}${n}`,r?{signal:r}:void 0).catch(()=>({posts:[],total_pages:1,total:0}))));if(a!==e.blogReqVer)return;let h=[],u=1;S.forEach(M=>{(M.posts||M.blogs||M.items||[]).forEach(C=>h.push(C));const T=Math.max(1,Number(M.total_pages||1));T>u&&(u=T)}),e.blogDate&&(h=h.filter(M=>D(M.date||M.published_at||"").startsWith(e.blogDate))),h.sort((M,x)=>String(x.date||x.published_at||"").localeCompare(String(M.date||M.published_at||""))),e.blogs=h,e.blogTotalPages=e.blogDate?1:Math.max(e.blogPage,u),e.blogHasMore=!e.blogDate&&e.blogPage<e.blogTotalPages,Ne(),typeof t=="number"&&window.scrollTo({top:0,behavior:"smooth"});const B=e.blogGroup;e.blogAuthorsCache[B]||Promise.all(s.map(M=>j(`/api/archive/blog_authors?group=${encodeURIComponent(M)}`).then(x=>({g:M,authors:x.authors||[]})).catch(()=>({g:M,authors:[]})))).then(M=>{const x=[],T=new Set;M.forEach(({g:C,authors:I})=>{I.forEach(k=>{const A=typeof k=="string"?k:k.name||k.author||"";A&&!T.has(A)&&(T.add(A),x.push({name:A,group:typeof k=="object"&&(k.group||k.group_key)||C,total:typeof k=="object"&&(k.total||k.count)||0}))})}),e.blogAuthorsCache[B]=x,e.blogGroup===B&&e.section==="blogs"&&(e.blogAuthors=x,ye("blogAuthorMount",{options:x.map(C=>({value:C.name,label:C.name,group:C.group||"",count:C.total||0})),value:e.blogAuthor,allowAll:!0,allLabel:`全部作者 (${x.length})`,unit:"篇",onChange:C=>{e.blogAuthor=C,e.blogDate="",Y(!0)}}))})}catch(c){if(c&&c.name==="AbortError"||a!==e.blogReqVer)return;l.innerHTML=`<div class="loading-box">加载博客失败：${b(c&&c.message?c.message:"网络错误")}</div>`}finally{e.loadingMore=!1}}function Mt(){const t=Math.max(1,Number(e.blogTotalPages||1)),a=Math.max(1,Number(e.blogPage||1));if(e.blogDate||t<=1)return"";const l=[];if(t<=7)for(let s=1;s<=t;s++)l.push(s);else{l.push(1);const s=Math.max(2,a-1),i=Math.min(t-1,a+1);s>2&&l.push("...");for(let d=s;d<=i;d++)l.push(d);i<t-1&&l.push("..."),l.push(t)}return`
      <nav class="pager-bar" aria-label="博客分页导航">
        <button type="button" class="pager-btn" data-bpage="${a-1}" ${a<=1?"disabled":""}>‹ 上一页</button>
        ${l.map(s=>s==="..."?'<span class="pager-dots">…</span>':`<button type="button" class="pager-btn ${s===a?"active":""}" data-bpage="${s}">${s}</button>`).join("")}
        <button type="button" class="pager-btn" data-bpage="${a+1}" ${a>=t?"disabled":""}>下一页 ›</button>
        <form class="pager-jump" id="blogJumpForm">
          <span>跳至</span>
          <input type="number" class="pager-input" id="blogJumpInput" min="1" max="${t}" placeholder="${a}" aria-label="跳转页码" />
          <span>/ ${t} 页</span>
          <button type="submit" class="pager-btn">跳转</button>
        </form>
      </nav>
    `}function Ne(){var i,d,r,c;const t=document.getElementById("appMain"),a=we("blogs"),l=[e.blogGroup==="all"?"全部团体":J(e.blogGroup),e.blogAuthor||"全部作者",e.blogDate||"全部日期"].join(" · ");t.innerHTML=`
      <section class="filter-bar ${a?"is-collapsed-bar":""}">
        <div class="filter-collapse-hd" id="blogCollapseHd">
          <span class="filter-collapse-summary ${a?"is-summary":""}">${b(a?l:"博客筛选条件")}</span>
          <button type="button" class="filter-collapse-btn" id="blogCollapseBtn" aria-expanded="${!a}">${a?"筛选 ▾":"收起 ▴"}</button>
        </div>
        <div class="filter-body ${a?"is-collapsed":""}">
          <div class="filter-row filter-row-blog-primary">
            <div class="filter-chip-strip filter-chip-strip-4">
              ${[["all","全部团体"],["nogizaka","乃木坂46"],["sakurazaka","櫻坂46"],["hinatazaka","日向坂46"]].map(([o,n])=>`<button type="button" class="chip-btn ${e.blogGroup===o?"active":""}" data-bgroup="${o}">${n}</button>`).join("")}
            </div>
            <div class="filter-inline-pair">
              <div id="blogAuthorMount" class="gm-host gm-host-grow"></div>
              <button type="button" class="chip-btn filter-cal-btn ${e.blogDate?"active":""}" id="blogCalBtn">📅 ${e.blogDate||"博客月历"}</button>
              ${e.blogDate?'<button type="button" class="chip-btn filter-clear-btn" id="blogCalClear" aria-label="清除日期">✕</button>':""}
            </div>
          </div>
          <div class="filter-row">
            <input type="search" class="ctrl-input" id="blogSearchInput" value="${b(e.blogQuery)}" placeholder="检索博客标题或正文…" />
          </div>
        </div>
      </section>
      <div class="blog-list">
        ${e.blogs.length?e.blogs.map(o=>{const n=o.cover?xe(Je(o.cover)):"",g=String(o.excerpt||o.preview||"").replace(/【图片\d+】/g,"").trim(),p=Number(o.image_count||(Array.isArray(o.images)?o.images.length:0)||0);return`
            <article class="blog-row-card ${n?"has-cover":""}" data-open-blog="${b(o.id)}">
              <div class="blog-row-meta">
                <span class="blog-meta-who">
                  <span class="gdot" style="background:${We(o.group||o.group_key)}"></span>
                  <span class="blog-meta-group">${b(J(o.group||o.group_key))}</span>
                  <span class="blog-meta-sep" aria-hidden="true">·</span>
                  <strong class="blog-meta-author">${b(o.author||"")}</strong>
                </span>
                <span class="blog-meta-sep blog-meta-sep-mid" aria-hidden="true">·</span>
                <span class="blog-meta-tail">
                  <span class="blog-meta-date">${b(o.date||o.published_at||"")}</span>
                  ${o.has_translation||o.translated?'<span class="tag-trans">已翻译</span>':""}
                </span>
              </div>
              <div class="blog-row-main">
                ${o.title_zh&&o.title_zh!==o.title?`<div class="blog-row-title-jp">${ee(o.title||"",e.blogQuery)}</div>`:""}
                <h3 class="blog-row-title">${ee(o.title_zh&&o.title_zh!==o.title?o.title_zh:o.title||"无标题",e.blogQuery)}</h3>
                <div class="blog-row-excerpt">${ee(g,e.blogQuery)}</div>
              </div>
              ${n?`<div class="blog-cover-wrap"><img class="blog-row-cover" src="${b(n)}" alt="" loading="lazy" />${p>0?`<span class="blog-img-badge" aria-label="含 ${p} 张图片"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="2" y="3" width="12" height="10" rx="2"/><circle cx="5.8" cy="6.5" r="1"/><path d="M2.5 11.5l3.2-3 2.5 2.2 2.2-1.8 3.1 2.6"/></svg>${p}</span>`:""}</div>`:""}
            </article>
          `}).join(""):'<div class="loading-box">暂无匹配博客</div>'}
      </div>
      ${Mt()}
    `,(i=document.getElementById("blogCollapseHd"))==null||i.addEventListener("click",()=>{De("blogs"),Ne()}),t.querySelectorAll("[data-bgroup]").forEach(o=>{o.addEventListener("click",()=>{e.blogGroup=o.getAttribute("data-bgroup")||"all",e.blogAuthor="",e.blogDate="",V(),Y(!0)})}),ye("blogAuthorMount",{options:(e.blogAuthors||[]).map(o=>({value:o.name,label:o.name,group:o.group||"",count:o.total||0})),value:e.blogAuthor,allowAll:!0,allLabel:(e.blogAuthors||[]).length?`全部作者 (${e.blogAuthors.length})`:"全部作者",unit:"篇",onChange:o=>{e.blogAuthor=o,e.blogDate="",V(),Y(!0)}}),(d=document.getElementById("blogCalBtn"))==null||d.addEventListener("click",()=>it("blogs")),(r=document.getElementById("blogCalClear"))==null||r.addEventListener("click",()=>{e.blogDate="",Y(!0)});const s=document.getElementById("blogSearchInput");if(s){let o=!1;if(s.addEventListener("compositionstart",()=>{o=!0}),s.addEventListener("compositionend",()=>{o=!1;const n=s.value;n!==e.blogQuery&&(e.blogQuery=n,clearTimeout(e._blogSearchTimer),e._blogSearchTimer=setTimeout(()=>{e._restoreFocusId="blogSearchInput",Y(!0)},280))}),s.addEventListener("input",()=>{if(o)return;const n=s.value;e.blogQuery=n,clearTimeout(e._blogSearchTimer),e._blogSearchTimer=setTimeout(()=>{e._restoreFocusId="blogSearchInput",Y(!0)},n.trim()?320:80)}),s.addEventListener("keydown",n=>{n.key==="Enter"&&(clearTimeout(e._blogSearchTimer),e.blogQuery=s.value,e._restoreFocusId="blogSearchInput",Y(!0))}),e._restoreFocusId==="blogSearchInput"){e._restoreFocusId="",s.focus();try{s.setSelectionRange(s.value.length,s.value.length)}catch{}}}t.querySelectorAll("[data-bpage]").forEach(o=>{o.addEventListener("click",()=>{const n=Number(o.getAttribute("data-bpage")||1);n>=1&&n<=(e.blogTotalPages||1)&&n!==e.blogPage&&Y(n)})}),(c=document.getElementById("blogJumpForm"))==null||c.addEventListener("submit",o=>{var p;o.preventDefault();const n=Number.parseInt((((p=document.getElementById("blogJumpInput"))==null?void 0:p.value)||"").trim(),10);if(!Number.isFinite(n)||n<1)return;const g=Math.min(e.blogTotalPages||1,n);Y(g)}),t.querySelectorAll("[data-open-blog]").forEach(o=>{o.addEventListener("click",()=>ze(o.getAttribute("data-open-blog")))})}function Ge(){const t=document.getElementById("bmBody"),a=document.getElementById("bmReadProgressFill");if(!t||!a)return;const l=Math.max(0,t.scrollHeight-t.clientHeight),s=l>0?Math.min(100,Math.max(0,t.scrollTop/l*100)):0;a.style.width=`${s.toFixed(1)}%`}async function ze(t){var d;if(!t)return;const a=document.getElementById("blogModal"),l=document.getElementById("bmBody"),s=document.getElementById("bmReadProgress"),i=document.getElementById("bmReadProgressFill");s&&s.setAttribute("data-group",""),i&&(i.style.width="0%"),l.scrollTop=0,a.classList.remove("hidden"),l.innerHTML='<div class="loading-box">正在加载博客正文…</div>';try{e.furiganaOn=!1,e.furiganaHtml="",e.furiganaTitleHtml="",e.furiganaBlocks=[],(d=document.getElementById("bmFuriganaBtn"))==null||d.classList.remove("active");const r=await j(`/api/archive/blogs?id=${encodeURIComponent(t)}`);e.activeBlog=r.post||r.blog||r,ie(),l.scrollTop=0,Ge()}catch{l.innerHTML='<div class="loading-box">加载博客失败</div>'}}function Et(t){const a=[];for(const l of String(t||"").split(";")){const s=l.indexOf(":");if(s<=0)continue;const i=l.slice(0,s).trim().toLowerCase(),d=l.slice(s+1).trim();i==="color"&&/^(?:#[0-9a-f]{3,8}|rgba?\(\s*\d+(?:\.\d+)?\s*(?:,\s*\d+(?:\.\d+)?\s*){2,3}\)|[a-z]{3,20})$/i.test(d)?a.push(`color:${d}`):i==="text-align"&&/^(?:left|center|right)$/i.test(d)?a.push(`text-align:${d.toLowerCase()}`):i==="font-weight"&&/^(?:bold|normal|[1-9]00)$/i.test(d)&&a.push(`font-weight:${d.toLowerCase()}`)}return a.join(";")}function re(t){const l=/\.gif(?:[?#]|$)/i.test(t)?' class="blog-inline-emoji"':"";return`<img src="${b(t)}"${l} alt="" loading="lazy" />`}function kt(t,a){const l=String(t||"");if(!l)return"";let s=l;!/<img\b/i.test(s)&&/【图片\d+】/.test(s)&&(s=s.replace(/【图片(\d+)】/g,(g,p)=>{const E=a.resolveSlot(Number(p)-1,"");return E?`<img src="${b(E)}" />`:""}));const d=/<(?:br|p|div)\b/i.test(s)?s:s.replace(/\r?\n/g,"<br>");if(typeof DOMParser>"u")return d.replace(/<(?!\/?(?:br|p|div|span|em|strong|b|i|u|ruby|rt|rp|img)\b)[^>]*>/gi,"");const r=new Set(["P","DIV","BR","HR","SPAN","FONT","B","STRONG","I","EM","U","CENTER","RUBY","RT","RP","A","IMG","BLOCKQUOTE","UL","OL","LI"]),c=new DOMParser().parseFromString(d,"text/html");let o=0;function n(g){if(g.nodeType===Node.TEXT_NODE)return b(g.nodeValue||"");if(g.nodeType!==Node.ELEMENT_NODE)return"";const p=g.tagName.toUpperCase();if(p==="SCRIPT"||p==="STYLE"||p==="NOSCRIPT")return"";if(p==="BR"||p==="HR")return`<${p.toLowerCase()}>`;if(p==="IMG"){const u=a.resolveSlot(o,g.getAttribute("src")||"");return o+=1,u?re(u):""}const E=Array.from(g.childNodes).map(n).join("");if(!r.has(p))return E;if(p==="A"){const u=!!g.querySelector("img"),B=(g.textContent||"").replace(/\s+/g,"");if(u&&!B)return E;const M=String(g.getAttribute("href")||"").trim();return/^https?:\/\//i.test(M)?`<a href="${b(M)}" target="_blank" rel="noopener noreferrer">${E}</a>`:E}if(p==="FONT"){const u=String(g.getAttribute("color")||"").trim();return`<span${/^(?:#[0-9a-f]{3,8}|[a-z]{3,20})$/i.test(u)?` style="color:${b(u)}"`:""}>${E}</span>`}const S=Et(g.getAttribute("style")||""),h=S?` style="${b(S)}"`:"";return`<${p.toLowerCase()}${h}>${E}</${p.toLowerCase()}>`}return Array.from(c.body.childNodes).map(n).join("")}function ie(){var x,T,C;const t=e.activeBlog;if(!t)return;const a=document.getElementById("bmReadProgress");a&&a.setAttribute("data-group",W(t.group||t.group_key)),document.getElementById("bmMeta").textContent=`${J(t.group||t.group_key)} · ${t.author||""} · ${D(t.date||t.published_at||"")}`;const l=String(t.title||"无标题").trim(),s=String(t.title_zh||"").trim(),i=!!(s&&s!==l),d=document.getElementById("bmTitleJp"),r=document.getElementById("bmTitle"),c=e.furiganaOn&&e.furiganaTitleHtml?e.furiganaTitleHtml.replace(/<(?!\/?(?:ruby|rt|rp)\b)[^>]*>/gi,""):"";i&&e.blogReadMode!=="ja"?(d&&(c?d.innerHTML=c:d.textContent=l,d.classList.toggle("hidden",e.blogReadMode==="zh")),r&&(r.textContent=s)):(d&&(d.textContent="",d.classList.add("hidden")),r&&(c?r.innerHTML=c:r.textContent=l));let o=t.resolved_images||t.images||[];if(!o.length&&t.image_paths_json)try{o=JSON.parse(t.image_paths_json)}catch{}if(!o.length&&t.images_json)try{o=JSON.parse(t.images_json)}catch{}const n=(Array.isArray(o)?o:[]).map(Je).filter(Boolean),g=t.body_html||t.body_text||t.content||"",p=t.translation||t.translated_content||"";let E=[];if(t.content_json)try{const I=typeof t.content_json=="string"?JSON.parse(t.content_json):t.content_json;Array.isArray(I)&&I.length&&(E=I)}catch{}const S=e.furiganaOn&&Array.isArray(e.furiganaBlocks)&&e.furiganaBlocks.length?e.furiganaBlocks:E,h=!!(String(p||"").trim()||E.some(I=>I&&I.type==="text"&&String(I.zh||"").trim())),u=h?e.blogReadMode:"ja";(x=document.getElementById("bmModeGroup"))==null||x.classList.toggle("hidden",!h),(T=document.getElementById("bmTranslateBtn"))==null||T.classList.toggle("hidden",h||!e.canTranslateBlog),(C=document.getElementById("bmDelTransBtn"))==null||C.classList.toggle("hidden",!h||!e.isAdmin),document.querySelectorAll("#bmModeGroup .seg-btn").forEach(I=>{I.classList.toggle("active",I.getAttribute("data-mode")===e.blogReadMode)});let B="";if(S.length&&u!=="ja"){const I=S.filter($=>$&&$.type==="img").length,k=mt(t,n,I),A=[];let L=0;for(const $ of S){if($&&$.type==="img"){const U=k.resolveSlot(L,$.src||"");L+=1,U&&A.push(re(U));continue}const O=String($&&$.jp||""),P=e.furiganaOn?O.replace(/<(?!\/?(?:br|p|em|strong|b|i|ruby|rt|rp)\b)[^>]*>/gi,"").replace(/\r?\n/g,"<br>"):b(O).replace(/\r?\n/g,"<br>"),q=b(String($&&$.zh||"").trim()).replace(/\r?\n/g,"<br>");u==="zh"?A.push(q?`<div>${q}</div>`:P?`<em>${P}</em>`:""):A.push(q?`<em>${P}</em><div>${q}</div>`:P?`<em>${P}</em>`:"")}for(const $ of k.getUnplacedImgs())A.push(re($));B=A.filter(Boolean).join("")}else if(u==="ja"){const I=e.furiganaOn&&e.furiganaHtml?e.furiganaHtml:g,k=(I.match(/<img\b/gi)||[]).length,A=mt(t,n,k);B=kt(I,A);const L=A.getUnplacedImgs().map($=>re($)).join("");B+=L}else{let k=(u==="zh"?(p||g).replace(/<em>[\s\S]*?<\/em>/gi,""):p||g).replace(/<(?!\/?(?:br|p|em|strong|b|i|ruby|rt|rp|img)\b)[^>]*>/gi,"").replace(/\r?\n/g,"<br>").replace(/(<\/em>)(?:\s*<br\s*\/?>)+/gi,"$1").replace(/(?:<br\s*\/?>\s*)+(<em\b)/gi,"$1").replace(/^(?:\s*<br\s*\/?>)+/i,"").replace(/(?:<br\s*\/?>\s*){3,}/gi,"<br><br>");const A=new Set;k=k.replace(/【图片(\d+)】/g,($,O)=>{const P=Number(O)-1;return n[P]?(A.add(P),re(n[P])):""});const L=/<img\b/i.test(k)?"":n.filter(($,O)=>!A.has(O)).map($=>re($)).join("");B=k+L}const M=document.getElementById("bmBody");M.innerHTML=B,M.querySelectorAll("img").forEach(I=>{I.addEventListener("error",()=>{I.style.display="none"}),I.addEventListener("load",()=>{const k=I.naturalWidth||0,A=I.naturalHeight||0;k>0&&A>0&&(Math.min(k,A)<=60||k<=64&&A<=64)&&I.classList.add("blog-inline-emoji")}),I.addEventListener("click",()=>{if(I.classList.contains("blog-inline-emoji"))return;const k=Array.from(M.querySelectorAll("img:not(.blog-inline-emoji)")).filter($=>$.style.display!=="none"),A=Math.max(0,k.indexOf(I)),L=k.map($=>({url:$.src,member:t.author,caption:t.title,_allowSource:!1}));ae(L,A)})})}async function X(t=!0){Z("gallery");const a=++e.galleryReqVer,l=document.getElementById("appMain"),s=t?be():void 0;t?(e.galleryPage=1,e.galleryItems=[],fe("gallery")):e.loadingMore=!0;try{const i=new URLSearchParams({source:e.gallerySource,page:String(e.galleryPage),per_page:"18",order:e.galleryOrder});e.galleryMember&&i.set("member",e.galleryMember),e.galleryYear&&i.set("year",e.galleryYear);const d=t?st():null,[r]=await Promise.all([j(`/api/archive/gallery?${i.toString()}`,s?{signal:s}:void 0),d?d.catch(()=>null):Promise.resolve(null)]);if(a!==e.galleryReqVer)return;const c=(r.photos||r.items||[]).map(n=>{const g=n.url||n.thumb_url||n.thumb||"",p=n.member_dir||n.member||n.author||"";return{id:n.id!=null?String(n.id):"",blog_id:n.blog_id!=null?String(n.blog_id):"",source:n.source||(n.blog_id?"blog":"message"),group:n.group||n.group_key||"",url:g,thumb:n.thumb_url||n.thumb||xe(g),member:oe(n.member_name||n.member_display||p),member_dir:p,published_at:D(n.published_at||n.date||""),caption:n.caption||n.title||n.text||"",w:Number(n.w||n.width||0),h:Number(n.h||n.height||0)}}),o=t?0:e.galleryItems.length;e.galleryItems=t?c:e.galleryItems.concat(c),e.galleryHasMore=!!r.has_more,t?ve():_t(c,o)}catch(i){if(i&&i.name==="AbortError"||a!==e.galleryReqVer)return;l.innerHTML=`<div class="loading-box">加载相册失败：${b(i&&i.message?i.message:"网络错误")}</div>`}finally{e.loadingMore=!1}}let at=0;function st(){const t=++at,a=!e.galleryMembers.length,l=e.gallerySource,s=e.galleryMember;return Promise.all([a?j("/api/archive/gallery_members").catch(()=>null):Promise.resolve(null),j(`/api/archive/gallery_years?source=${encodeURIComponent(l)}${s?`&member=${encodeURIComponent(s)}`:""}`).catch(()=>null)]).then(([i,d])=>{i&&Array.isArray(i.members)&&i.members.length&&(e.galleryMembers=i.members),t===at&&d&&Array.isArray(d.years)&&(e.galleryYears=d.years),e.section==="gallery"&&nt()})}function lt(t){return(t.w&&t.h?Math.min(2.4,Math.max(.45,t.h/t.w)):1.25)+.22}function He(t,a,l){const s=t.source==="blog"||!!t.blog_id,i=`<span class="photo-src-tag ${s?"blog":"msg"}">${s?"博客":"Message"}</span>`,d=a<8?'loading="eager"':'loading="lazy"',r=a<4?' fetchpriority="high"':"";if(l){const c=t.w&&t.h?` style="aspect-ratio:${t.w}/${t.h};"`:"";return`
        <article class="masonry-card" data-gidx="${a}">
          <img src="${b(t.thumb||t.url)}" alt="" ${d}${r} decoding="async"${c} />
          <div class="photo-meta">
            <div class="photo-meta-top">
              <span class="photo-author-wrap">
                <span class="photo-author">${b(t.member)}</span>
                ${i}
              </span>
              <span class="photo-src">${b((t.published_at||"").slice(0,10))}</span>
            </div>
          </div>
        </article>
      `}return`
      <article class="photo-card" data-gidx="${a}">
        <div class="photo-thumb-wrap">
          <img src="${b(t.thumb||t.url)}" alt="" ${d}${r} decoding="async" />
          <span class="photo-zoom">⤢</span>
        </div>
        <div class="photo-meta">
          <div class="photo-meta-top">
            <span class="photo-author-wrap">
              <span class="photo-author">${b(t.member)}</span>
              ${i}
            </span>
            <span class="photo-src">${b((t.published_at||"").slice(0,10))}</span>
          </div>
        </div>
      </article>
    `}function nt(){ye("galMemberMount",{options:(e.galleryMembers||[]).map(a=>({value:a.name,label:oe(a.display||a.name),group:a.group||"",count:a.total_photos||a.count||0})),value:e.galleryMember,allowAll:!0,allLabel:(e.galleryMembers||[]).length?`全部成员 (${e.galleryMembers.length})`:"全部成员",unit:"张",onChange:a=>{e.galleryMember=a,e.galleryYear="",V(),X(!0)}});const t=document.getElementById("galYearsRow");if(t){const a=(e.galleryYears||[]).slice(0,12).map(l=>{const s=String(typeof l=="object"?l.year:l),i=typeof l=="object"&&l.count?` (${l.count})`:"";return`<button type="button" class="chip-btn ${e.galleryYear===s?"active":""}" data-gyear="${b(s)}">${b(s)}${i}</button>`}).join("");t.innerHTML=a,t.style.display=a?"":"none",t.querySelectorAll("[data-gyear]").forEach(l=>{l.addEventListener("click",()=>{const s=l.getAttribute("data-gyear")||"";e.galleryYear=e.galleryYear===s?"":s,X(!0)})})}}function _t(t,a){const l=document.getElementById("galGrid");if(!l||!t.length){const d=document.getElementById("galMoreWrap");d&&!e.galleryHasMore&&d.remove();return}if(e.galleryLayout==="masonry"){const d=Array.from(l.querySelectorAll(".masonry-col"));if(!d.length){ve();return}const r=Math.max(120,d[0].clientWidth||220),c=d.map(o=>(o.offsetHeight||0)/r);t.forEach((o,n)=>{const g=a+n;let p=0;for(let u=1;u<d.length;u++)c[u]<c[p]&&(p=u);const E=d[p],S=document.createElement("div");S.innerHTML=He(o,g,!0).trim();const h=S.firstElementChild;h&&(h.addEventListener("click",()=>ae(e.galleryItems,g)),E.appendChild(h)),c[p]+=lt(o)})}else{const d=document.createDocumentFragment();t.forEach((r,c)=>{const o=a+c,n=document.createElement("div");n.innerHTML=He(r,o,!1).trim();const g=n.firstElementChild;g&&(g.addEventListener("click",()=>ae(e.galleryItems,o)),d.appendChild(g))}),l.appendChild(d)}const i=document.getElementById("galMoreWrap");e.galleryHasMore||(Q&&(Q.disconnect(),Q=null),i&&i.remove())}function ve(){var r,c,o;const t=document.getElementById("appMain"),a=(e.galleryYears||[]).slice(0,12).map(n=>{const g=String(typeof n=="object"?n.year:n),p=typeof n=="object"&&n.count?` (${n.count})`:"";return`<button type="button" class="chip-btn ${e.galleryYear===g?"active":""}" data-gyear="${b(g)}">${b(g)}${p}</button>`}).join(""),l=window.innerWidth>=1024?4:window.innerWidth>=640?3:2;let s='<div class="loading-box">暂无匹配写真</div>';if(e.galleryItems.length)if(e.galleryLayout==="masonry"){const n=Array.from({length:l},()=>[]),g=Array.from({length:l},()=>0);e.galleryItems.forEach((p,E)=>{let S=0;for(let h=1;h<l;h++)g[h]<g[S]&&(S=h);n[S].push({p,idx:E}),g[S]+=lt(p)}),s=`
          <div class="masonry-wrap" id="galGrid">
            ${n.map(p=>`
              <div class="masonry-col">
                ${p.map(({p:E,idx:S})=>He(E,S,!0)).join("")}
              </div>
            `).join("")}
          </div>
        `}else s=`
          <div class="gallery-grid" id="galGrid">
            ${e.galleryItems.map((n,g)=>He(n,g,!1)).join("")}
          </div>
        `;const i=we("gallery"),d=[e.gallerySource==="all"?"全部图片":e.gallerySource==="blog"?"博客配图":"消息配图",e.galleryMember?oe(e.galleryMember):"全部成员",e.galleryYear||"全部年份"].join(" · ");t.innerHTML=`
      <section class="filter-bar ${i?"is-collapsed-bar":""}">
        <div class="filter-collapse-hd" id="galCollapseHd">
          <span class="filter-collapse-summary ${i?"is-summary":""}">${b(i?d:"相册筛选条件")}</span>
          <button type="button" class="filter-collapse-btn" id="galCollapseBtn" aria-expanded="${!i}">${i?"筛选 ▾":"收起 ▴"}</button>
        </div>
        <div class="filter-body ${i?"is-collapsed":""}">
          <div class="filter-row filter-row-gal-primary">
            <div class="filter-chip-strip filter-chip-strip-3">
              ${[["all","全部图片"],["message","消息配图"],["blog","博客配图"]].map(([n,g])=>`<button type="button" class="chip-btn ${e.gallerySource===n?"active":""}" data-gsrc="${n}">${g}</button>`).join("")}
            </div>
            <div id="galMemberMount" class="gm-host gm-host-full"></div>
          </div>
          <div class="filter-row filter-row-gal-tools">
            <button type="button" class="chip-btn filter-order-btn" id="galOrderBtn">${e.galleryOrder==="desc"?"↓ 最新优先":"↑ 最早优先"}</button>
            <button type="button" class="chip-btn ${e.galleryLayout==="masonry"?"active":""}" data-glayout="masonry">瀑布流</button>
            <button type="button" class="chip-btn ${e.galleryLayout==="grid"?"active":""}" data-glayout="grid">网格</button>
          </div>
          <div class="filter-row filter-years-row" id="galYearsRow" style="width:100%;${a?"":"display:none;"}">${a}</div>
        </div>
      </section>
      ${s}
      ${e.galleryHasMore?'<div class="load-more-wrap" id="galMoreWrap"><button type="button" class="btn-primary" id="galMoreBtn">加载更多写真</button></div>':""}
    `,(r=document.getElementById("galCollapseHd"))==null||r.addEventListener("click",()=>{De("gallery"),ve()}),t.querySelectorAll("[data-gsrc]").forEach(n=>{n.addEventListener("click",()=>{e.gallerySource=n.getAttribute("data-gsrc")||"all",e.galleryYear="",V(),X(!0)})}),nt(),(c=document.getElementById("galOrderBtn"))==null||c.addEventListener("click",()=>{e.galleryOrder=e.galleryOrder==="desc"?"asc":"desc",V(),X(!0)}),t.querySelectorAll("[data-glayout]").forEach(n=>{n.addEventListener("click",()=>{e.galleryLayout=n.getAttribute("data-glayout")||"masonry",V(),ve()})}),(o=document.getElementById("galMoreBtn"))==null||o.addEventListener("click",()=>{e.loadingMore||(e.galleryPage+=1,X(!1))}),e.galleryHasMore&&tt("galMoreBtn",()=>{e.galleryPage+=1,X(!1)}),t.querySelectorAll("[data-gidx]").forEach(n=>{n.addEventListener("click",()=>ae(e.galleryItems,Number(n.getAttribute("data-gidx")||0)))})}async function qe(t=!1){Z("letters"),fe("letters");const a=be();if(!e.lettersMembersLoaded||!e.members.length){const r=await j("/api/archive/members").catch(()=>null);r&&Array.isArray(r.members)&&r.members.length&&(e.members=r.members.map(ne),e.lettersMembersLoaded=!0)}const l=e.members.find(r=>r.name===e.letterMember);if(!e.letterMember||t&&(!l||!(l.letters_total>0))){const r=e.members.find(c=>(c.letters_total||0)>0);e.letterMember=r?r.name:e.letterMember||e.selectedMember||(e.members[0]?e.members[0].name:"")}const s=e.letterMember||e.selectedMember,i=s?`/api/archive/letters?member=${encodeURIComponent(s)}`:"/api/archive/letters",d=await j(i,a?{signal:a}:void 0).catch(()=>({letters:[]}));if(e.letters=d.letters||[],s){const r=e.members.find(c=>c.name===s);r&&e.letters.length>(r.letters_total||0)&&(r.letters_total=e.letters.length)}ot()}function ot(){var d;const t=document.getElementById("appMain"),a=e.letterMember||e.selectedMember,l=e.members.find(r=>r.name===a),s=`${l?l.display:a||"选择成员"} (${e.letters.length})`,i=e.letters.map(r=>{const c=r.media_url||r.file_url||r.url||r.thumbnail_url||Array.isArray(r.images)&&r.images[0]||"";return c?{url:c,thumb:r.thumbnail_url||c,member:String(r.member_name||r.member||a).replace(/_/g," "),caption:D(r.created_at||r.published_at||r.updated_at||r.date||""),_allowSource:!1,_id:r.id}:null}).filter(Boolean);t.innerHTML=`
      <section class="filter-bar filter-bar-letters">
        <div class="filter-row filter-inline-pair">
          <div id="letMemberMount" class="gm-host gm-host-grow"></div>
          <button type="button" class="btn-primary let-sync-btn" id="letSyncBtn">同步信件</button>
        </div>
        <span class="letter-count-info">共 ${e.letters.length} 封信件</span>
      </section>
      ${e.letters.length?`<div class="letter-grid">
        ${e.letters.map((r,c)=>{const o=r.media_url||r.file_url||r.url||r.thumbnail_url||Array.isArray(r.images)&&r.images[0]||"",n=D(r.created_at||r.published_at||r.updated_at||r.date||""),g=n?n.replace(/-/g,"/"):"",p=String(r.text||r.body||"").trim(),E=p.replace(/\s+/g,"").length,h=[r.id?`#${r.id}`:"",E?`${E}字`:""].filter(Boolean).join(" · "),u=!!r.is_favorite;return`
          <article class="letter-card">
            ${o?`
              <div class="letter-img-wrap" data-limg="${c}">
                <img src="${b(o)}" alt="" loading="lazy" decoding="async" />
                <span class="letter-zoom-pill"><span class="letter-zoom-dot"></span>查看大图</span>
              </div>
            `:""}
            <div class="letter-card-body">
              <div class="letter-meta">
                <span class="letter-time">${g?`📅 ${b(g)}`:""}</span>
                <div class="letter-meta-right">
                  <button type="button" class="letter-fav-btn ${u?"active":""}" data-lfav="${c}" title="${u?"取消收藏":"收藏信件"}" aria-label="${u?"取消收藏":"收藏信件"}">${u?"★":"☆"}</button>
                  ${h?`<span class="letter-stat-pill">${b(h)}</span>`:""}
                </div>
              </div>
              ${p?`<div class="letter-text-box">${b(p)}</div>`:""}
            </div>
          </article>
        `}).join("")}
      </div>`:'<div class="loading-box">暂无归档信件</div>'}
    `,ye("letMemberMount",{options:e.members.map(r=>({value:r.name,label:r.display||r.name,group:r.group,count:r.letters_total||0})),value:a,allowAll:!1,allLabel:"选择成员",unit:"封",triggerText:s,onChange:r=>{e.letterMember=r,V(),qe(!1)}}),(d=document.getElementById("letSyncBtn"))==null||d.addEventListener("click",async r=>{const c=r.target;c.disabled=!0,c.textContent="同步中…";try{await j(`/api/archive/letters_sync?member=${encodeURIComponent(a)}`,{method:"POST"}),e.lettersMembersLoaded=!1,showToast("信件同步完成","ok"),await qe(!1)}catch(o){showToast(`信件同步失败：${o.message||o}`,"err")}finally{c.disabled=!1,c.textContent="同步信件"}}),t.querySelectorAll("[data-limg]").forEach(r=>{r.addEventListener("click",()=>{const c=e.letters[Number(r.getAttribute("data-limg"))];if(!c)return;const o=i.findIndex(n=>n._id===c.id);ae(i,o>=0?o:0)})}),t.querySelectorAll("[data-lfav]").forEach(r=>{r.addEventListener("click",async()=>{const c=Number(r.getAttribute("data-lfav")),o=e.letters[c];if(!o)return;const n=!!o.is_favorite,g=!n;o.is_favorite=g,r.classList.toggle("active",g),r.textContent=g?"★":"☆",r.title=g?"取消收藏":"收藏信件";try{await j("/api/archive/letters/favorite",{method:"POST",body:JSON.stringify({id:o.id,member:o.member_name||o.member||a||"",is_favorite:g})})}catch(p){o.is_favorite=n,r.classList.toggle("active",n),r.textContent=n?"★":"☆",showToast(`收藏更新失败：${p.message||p}`,"err")}})})}function rt(){const t=document.getElementById("calYearSelect"),a=document.getElementById("calMonthSelect"),l=Math.max(new Date().getFullYear(),e.calYear||2026),s=2011;if(t){if(!t.options.length){let d="";for(let r=l;r>=s;r--)d+=`<option value="${r}">${r} 年</option>`;t.innerHTML=d}t.value=String(e.calYear)}if(a){if(!a.options.length){let d="";for(let r=1;r<=12;r++)d+=`<option value="${r}">${r} 月</option>`;a.innerHTML=d}a.value=String(e.calMonth)}const i=document.getElementById("calClearDate");if(i){const d=!!(e.calMode==="messages"?e.selectedDate:e.blogDate);i.classList.toggle("hidden",!d)}}async function it(t){if(e.calMode=t,t==="messages"&&e.selectedMonth&&e.selectedMonth.includes("-")){const[a,l]=e.selectedMonth.split("-");e.calYear=Number(a),e.calMonth=Number(l)}else if(t==="blogs"&&e.blogDate&&e.blogDate.includes("-")){const[a,l]=e.blogDate.split("-");e.calYear=Number(a),e.calMonth=Number(l)}else if(t==="blogs"&&e.blogs&&e.blogs.length){const l=D(e.blogs[0].date||e.blogs[0].published_at||"").match(/^(\d{4})-(\d{2})/);if(l)e.calYear=Number(l[1]),e.calMonth=Number(l[2]);else{const s=new Date;e.calYear=s.getFullYear(),e.calMonth=s.getMonth()+1}}else{const a=new Date;e.calYear=a.getFullYear(),e.calMonth=a.getMonth()+1}rt(),document.getElementById("calModal").classList.remove("hidden"),await $e()}async function $e(){rt();const t=document.getElementById("calTitle");if(t){const o=e.calMode==="messages"?oe(e.selectedMember)||"当前成员":e.blogAuthor||(e.blogGroup==="all"?"全部团体":J(e.blogGroup));t.textContent=`${o} · ${e.calYear}年${e.calMonth}月`}const a=document.getElementById("calGrid");a.innerHTML='<div style="grid-column:1/-1;text-align:center;padding:24px;color:var(--muted);font-size:12px;">加载月历中…</div>';let l={};if(e.calMode==="messages"&&e.selectedMember)l=(await j(`/api/archive/calendar?member=${encodeURIComponent(e.selectedMember)}&year=${e.calYear}&month=${e.calMonth}`).catch(()=>({days:{}}))).days||{};else if(e.calMode==="blogs"){const o=e.blogGroup==="all"?["nogizaka","sakurazaka","hinatazaka"]:[e.blogGroup],n=e.blogAuthor?`&author=${encodeURIComponent(e.blogAuthor)}`:"",g=e.blogQuery.trim()?`&q=${encodeURIComponent(e.blogQuery.trim())}`:"";(await Promise.all(o.map(E=>j(`/api/archive/blog_calendar?group=${encodeURIComponent(E)}&year=${e.calYear}&month=${e.calMonth}${n}${g}`).catch(()=>({days:{}}))))).forEach(E=>{Object.entries(E.days||{}).forEach(([S,h])=>{l[S]=(l[S]||0)+Number(h||0)})})}e.calDays=l;const s=new Date(e.calYear,e.calMonth-1,1).getDay(),i=new Date(e.calYear,e.calMonth,0).getDate(),d=e.calMode==="messages"?e.selectedDate:e.blogDate,r=e.calMode==="messages"?"条":"篇";let c="";for(let o=0;o<s;o++)c+="<div></div>";for(let o=1;o<=i;o++){const n=`${e.calYear}-${String(e.calMonth).padStart(2,"0")}-${String(o).padStart(2,"0")}`,g=l[n]||l[String(o)]||0,p=d===n;c+=`<button type="button" class="cal-day ${g>0?"has-data":""} ${p?"selected":""}" data-cday="${n}" ${g>0?"":"disabled"}><span>${o}</span>${g>0?`<span class="cal-cnt">${g}${r}</span>`:""}</button>`}a.innerHTML=c,a.querySelectorAll(".cal-day.has-data").forEach(o=>{o.addEventListener("click",()=>{const n=o.getAttribute("data-cday")||"";document.getElementById("calModal").classList.add("hidden"),e.calMode==="messages"?(e.selectedMonth=n.slice(0,7),e.selectedDate=n,N(!0)):(e.blogDate=n,Y(!0))})})}function Ue(t){const a=String(t||"").trim();if(!a)return[];const l=a.split(/\s+/).filter(Boolean),s=[];return l.length>1&&s.push(a),l.forEach(i=>{s.includes(i)||s.push(i)}),s.sort((i,d)=>d.length-i.length)}function ee(t,a){const l=String(t??""),s=Ue(a);if(!s.length||!l)return b(l);const i=s.map(r=>r.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")),d=new RegExp(`(${i.join("|")})`,"gi");return l.split(d).map((r,c)=>c%2===1?`<mark class="hl-mark">${b(r)}</mark>`:b(r)).join("")}function Oe(t,a,l=68){const s=String(t||"").replace(/【图片\d+】/g," ").replace(/\s+/g," ").trim();if(!s)return"";const i=Ue(a);if(!i.length)return s.length>l*2?s.slice(0,l*2)+"…":s;const d=s.toLowerCase();let r=-1,c=0;for(const g of i){const p=d.indexOf(g.toLowerCase());if(p!==-1){r=p,c=g.length;break}}if(r===-1)return s.length>l*2?s.slice(0,l*2)+"…":s;const o=Math.max(0,r-l),n=Math.min(s.length,r+c+l);return(o>0?"…":"")+s.slice(o,n)+(n<s.length?"…":"")}const f={q:"",tab:"all",blogs:[],blogTotal:0,blogPages:{nogizaka:1,sakurazaka:1,hinatazaka:1},blogHasMore:{nogizaka:!1,sakurazaka:!1,hinatazaka:!1},msgs:[],msgTotal:0,msgMemberStates:[],loadingMoreBlogs:!1,loadingMoreMsgs:!1};function It(t,a){const l=String(t.translation||t.translated_text||"").trim(),s=String(t.text||"").trim(),i=Ue(a).map(r=>r.toLowerCase()),d=r=>i.some(c=>r.toLowerCase().includes(c));return l&&d(l)?Oe(l,a,72):s&&d(s)?Oe(s,a,72):Oe(l||s,a,72)}function ce(){var c,o;const t=document.getElementById("globalSearchResults");if(!t)return;const a=f.q,l=f.blogTotal+f.msgTotal;if(!f.blogs.length&&!f.msgs.length){t.innerHTML='<div class="loading-box" style="padding:28px;">未找到相关消息或博客</div>';return}const s=Object.values(f.blogHasMore).some(Boolean),i=f.msgMemberStates.some(n=>n.hasMore),d=f.tab==="all"||f.tab==="blogs",r=f.tab==="all"||f.tab==="messages";t.innerHTML=`
      <div class="gs-tabs">
        <button type="button" class="gs-tab ${f.tab==="all"?"active":""}" data-gs-tab="all">全部 (${l})</button>
        <button type="button" class="gs-tab ${f.tab==="blogs"?"active":""}" data-gs-tab="blogs">官方博客 (${f.blogTotal})</button>
        <button type="button" class="gs-tab ${f.tab==="messages"?"active":""}" data-gs-tab="messages">成员消息 (${f.msgTotal})</button>
      </div>
      ${d&&f.blogs.length?`
        <div class="gs-sec-head">官方博客 · 已显示 ${f.blogs.length} / ${f.blogTotal}</div>
        ${f.blogs.map(n=>{const g=String(n.title||"无标题").trim(),p=String(n.title_zh||"").trim(),E=!!(p&&p!==g),S=Oe(n.excerpt||"",a,72);return`
            <div class="feed-row" data-gs-blog="${b(n.id)}">
              ${E?`<div class="blog-row-title-jp">${ee(g,a)}</div>`:""}
              <div class="feed-top">
                <span class="feed-author">${ee(E?p:g,a)}</span>
                <span class="feed-time">${b(D(n.date||"").slice(0,10))}</span>
              </div>
              <div class="gs-meta">${b(J(n.group||n.group_key))} · ${b(n.author||"")}</div>
              ${S?`<div class="gs-snippet">${ee(S,a)}</div>`:""}
            </div>
          `}).join("")}
        ${s?`<div class="gs-more-wrap"><button type="button" class="gs-more-btn" id="gsMoreBlogs">${f.loadingMoreBlogs?"加载中…":`加载更多博客 (剩余 ${Math.max(0,f.blogTotal-f.blogs.length)} 篇)`}</button></div>`:""}
      `:""}
      ${r&&f.msgs.length?`
        <div class="gs-sec-head" style="margin-top:14px;">成员消息 · 已显示 ${f.msgs.length} / ${f.msgTotal}</div>
        ${f.msgs.map((n,g)=>{const p=It(n,a);return`
            <div class="feed-row" data-gs-midx="${g}">
              <div class="feed-top">
                <span class="feed-author">${b(oe(n._memberDisplay||n.member_display||n.member||""))} <span style="color:var(--muted);font-weight:400">${b(J(n._group||n.group))}</span></span>
                <span class="feed-time">${b(D(n.published_at||n.time||"").slice(0,16))}</span>
              </div>
              <div class="gs-snippet">${ee(p,a)}</div>
            </div>
          `}).join("")}
        ${i?`<div class="gs-more-wrap"><button type="button" class="gs-more-btn" id="gsMoreMsgs">${f.loadingMoreMsgs?"加载中…":`加载更多消息 (剩余 ${Math.max(0,f.msgTotal-f.msgs.length)} 条)`}</button></div>`:""}
      `:""}
    `,t.querySelectorAll("[data-gs-tab]").forEach(n=>{n.addEventListener("click",()=>{f.tab=n.getAttribute("data-gs-tab")||"all",ce()})}),(c=document.getElementById("gsMoreBlogs"))==null||c.addEventListener("click",St),(o=document.getElementById("gsMoreMsgs"))==null||o.addEventListener("click",Lt),t.querySelectorAll("[data-gs-blog]").forEach(n=>{n.addEventListener("click",()=>{document.getElementById("searchModal").classList.add("hidden"),ze(n.getAttribute("data-gs-blog"))})}),t.querySelectorAll("[data-gs-midx]").forEach(n=>{n.addEventListener("click",()=>{const g=f.msgs[Number(n.getAttribute("data-gs-midx"))];if(document.getElementById("searchModal").classList.add("hidden"),!g)return;const p=D(g.published_at||g.time||"");e.selectedMember=g._member||g.member||e.selectedMember,e.selectedMonth=p.length>=7?p.slice(0,7):"",e.selectedDate=p.length>=10?p.slice(0,10):"",e.msgType="",e.msgQuery="",e.jumpMsgId=String(g.id||""),N(!0)})})}async function St(){if(f.loadingMoreBlogs)return;const t=["nogizaka","sakurazaka","hinatazaka"].filter(s=>f.blogHasMore[s]);if(!t.length)return;f.loadingMoreBlogs=!0,ce();const a=await Promise.all(t.map(s=>{const i=(f.blogPages[s]||1)+1;return j(`/api/archive/blogs?group=${s}&page=${i}&per_page=25&q=${encodeURIComponent(f.q)}`).then(d=>({g:s,nextPage:i,r:d})).catch(()=>({g:s,nextPage:i,r:{posts:[],total_pages:1}}))})),l=new Set(f.blogs.map(s=>String(s.id)));a.forEach(({g:s,nextPage:i,r:d})=>{f.blogPages[s]=i,f.blogHasMore[s]=i<Number(d.total_pages||1),(d.posts||[]).forEach(r=>{l.has(String(r.id))||(l.add(String(r.id)),f.blogs.push(r))})}),f.blogs.sort((s,i)=>String(i.date||"").localeCompare(String(s.date||""))),f.loadingMoreBlogs=!1,ce()}async function Lt(){if(f.loadingMoreMsgs)return;const t=f.msgMemberStates.filter(s=>s.hasMore);if(!t.length)return;f.loadingMoreMsgs=!0,ce();const a=await Promise.all(t.map(s=>{const i=s.page+1;return j(`/api/archive/search?member=${encodeURIComponent(s.member.name)}&q=${encodeURIComponent(f.q)}&page=${i}&per_page=25`).then(d=>({ms:s,nextPage:i,r:d})).catch(()=>({ms:s,nextPage:i,r:{messages:[],total_pages:1}}))})),l=new Set(f.msgs.map(s=>`${s._member}:${s.id}`));a.forEach(({ms:s,nextPage:i,r:d})=>{s.page=i,s.hasMore=i<Number(d.total_pages||1),(d.messages||d.results||[]).forEach(r=>{const c=`${s.member.name}:${r.id}`;l.has(c)||(l.add(c),f.msgs.push(Object.assign({},r,{_member:s.member.name,_memberDisplay:s.member.display||s.member.name,_group:s.member.group||""})))})}),f.msgs.sort((s,i)=>String(i.published_at||i.time||"").localeCompare(String(s.published_at||s.time||""))),f.loadingMoreMsgs=!1,ce()}async function ct(){const t=document.getElementById("globalSearchInput"),a=document.getElementById("globalSearchResults"),l=(t.value||"").trim();if(!l)return;if(f.q=l,f.tab="all",f.blogs=[],f.blogTotal=0,f.blogPages={nogizaka:1,sakurazaka:1,hinatazaka:1},f.blogHasMore={nogizaka:!1,sakurazaka:!1,hinatazaka:!1},f.msgs=[],f.msgTotal=0,f.msgMemberStates=[],f.loadingMoreBlogs=!1,f.loadingMoreMsgs=!1,a.innerHTML='<div class="loading-box" style="padding:28px;">正在全站检索消息与官方博客…</div>',!e.members.length){const c=await j("/api/archive/members").catch(()=>({members:[]}));e.members=(c.members||[]).map(ne)}const s=e.members.filter(c=>(c.count||0)>0),i=s.length?s:e.members,[d,r]=await Promise.all([Promise.all(["nogizaka","sakurazaka","hinatazaka"].map(c=>j(`/api/archive/blogs?group=${c}&page=1&per_page=25&q=${encodeURIComponent(l)}`).then(o=>({g:c,r:o})).catch(()=>({g:c,r:{posts:[],total:0,total_pages:1}})))),Promise.all(i.map(c=>j(`/api/archive/search?member=${encodeURIComponent(c.name)}&q=${encodeURIComponent(l)}&page=1&per_page=20`).then(o=>({m:c,r:o})).catch(()=>({m:c,r:{messages:[],total:0,total_pages:1}}))))]);f.q===l&&(d.forEach(({g:c,r:o})=>{f.blogTotal+=Number(o.total||(o.posts||[]).length||0),f.blogHasMore[c]=1<Number(o.total_pages||1),(o.posts||[]).forEach(n=>f.blogs.push(n))}),f.blogs.sort((c,o)=>String(o.date||"").localeCompare(String(c.date||""))),r.forEach(({m:c,r:o})=>{const n=o.messages||o.results||[],g=Number(o.total||n.length||0);f.msgTotal+=g,g>0&&f.msgMemberStates.push({member:c,page:1,hasMore:1<Number(o.total_pages||1)}),n.forEach(p=>{f.msgs.push(Object.assign({},p,{_member:c.name,_memberDisplay:c.display||c.name,_group:c.group||""}))})}),f.msgs.sort((c,o)=>String(o.published_at||o.time||"").localeCompare(String(c.published_at||c.time||""))),ce())}let Ye=0;function dt(t){if(!t)return"";if(t.blog_id)return String(t.blog_id);if(t.source==="blog"&&t.id){const a=String(t.id).match(/^blog_(\d+)/i);if(a)return a[1];if(/^\d+$/.test(String(t.id)))return String(t.id)}return""}function ae(t,a){!t||!t.length||(e.lbItems=t,e.lbIndex=Math.max(0,Math.min(a,t.length-1)),Fe(),document.getElementById("lightbox").classList.remove("hidden"))}function Fe(){var n;const t=e.lbItems[e.lbIndex];if(!t)return;const a=++Ye,l=document.getElementById("lbImg"),s=document.getElementById("lbHdBadge"),i=t.url||t.thumb||"",d=t.thumb||"";if(d&&i&&d!==i){l.src=d,s==null||s.classList.remove("hidden");const g=new Image;try{g.fetchPriority="high"}catch{}g.decoding="async",g.onload=()=>{a===Ye&&(l.src=i,s==null||s.classList.add("hidden"))},g.onerror=()=>{a===Ye&&(s==null||s.classList.add("hidden"))},g.src=i}else{try{l.fetchPriority="high"}catch{}l.src=i,s==null||s.classList.add("hidden")}const r=document.getElementById("lbCount");r&&(e.lbItems.length>1?(r.textContent=`${e.lbIndex+1} / ${e.lbItems.length}`,r.classList.remove("hidden")):(r.textContent="",r.classList.add("hidden")));const c=[t.member||t.author||"",t.caption||t.title||""].filter(Boolean).join(" · ");document.getElementById("lbCaption").textContent=c;const o=document.getElementById("lbSourceBtn");if(o){const g=!((n=document.getElementById("blogModal"))!=null&&n.classList.contains("hidden")),p=t._allowSource!==!1&&!g&&(e.section==="gallery"||e.section==="home"),E=dt(t),S=!!(t.member_dir||t.member);p&&(E||S)?(o.textContent=E?"↗ 前往原博客":"↗ 前往原消息",o.classList.remove("hidden")):o.classList.add("hidden")}}async function Bt(){var d;const t=e.lbItems[e.lbIndex];if(!t)return;(d=document.getElementById("lightbox"))==null||d.classList.add("hidden");const a=dt(t);if(a){await ze(a);return}const l=t.member_dir||t.member||"";if(!l)return;if(!e.members.length){const r=await j("/api/archive/members").catch(()=>({members:[]}));e.members=(r.members||[]).map(ne)}const s=Ke(l),i=D(t.published_at||"");s&&(e.selectedMember=s),e.selectedMonth=i.length>=7?i.slice(0,7):"",e.selectedDate=i.length>=10?i.slice(0,10):"",e.msgType="",e.msgQuery="",e.jumpMsgId=t.id?String(t.id).replace(/^msg_/i,""):"",await N(!0)}function gt(t){if(Ze(),Q&&(Q.disconnect(),Q=null),window.scrollTo({top:0,behavior:"instant"}),t==="messages"){if(e.messages.length){Z("messages"),je();return}return N(!0)}if(t==="blogs"){if(e.blogs.length){Z("blogs"),Ne();return}return Y(!0)}if(t==="gallery"){if(e.galleryItems.length){Z("gallery"),ve(),(!e.galleryMembers.length||!e.galleryYears.length)&&st();return}return X(!0)}if(t==="letters"){if(e.letters.length&&e.lettersMembersLoaded){Z("letters"),ot();return}return qe(!0)}return et()}async function xt(){var h,u,B,M,x,T,C,I,k,A,L,$,O,P,q,U,Me,Ee,ke,_e,Ie,Se,Le,m,w,R,F;pt(),ht(),document.querySelectorAll("[data-nav]").forEach(y=>{y.addEventListener("click",v=>{v.preventDefault(),gt(y.getAttribute("data-nav"))})}),(h=document.getElementById("bmClose"))==null||h.addEventListener("click",()=>{document.getElementById("blogModal").classList.add("hidden")}),(u=document.getElementById("blogModal"))==null||u.addEventListener("click",y=>{y.target.id==="blogModal"&&y.target.classList.add("hidden")}),document.querySelectorAll("#bmModeGroup .seg-btn").forEach(y=>{y.addEventListener("click",()=>{e.blogReadMode=y.getAttribute("data-mode")||"ja-zh",V(),document.querySelectorAll("#bmModeGroup .seg-btn").forEach(v=>v.classList.toggle("active",v===y)),ie()})}),(B=document.getElementById("bmFuriganaBtn"))==null||B.addEventListener("click",async y=>{const v=y.currentTarget,_=e.activeBlog;if(_){if(e.furiganaOn){e.furiganaOn=!1,v.classList.remove("active"),ie();return}v.disabled=!0,v.textContent="注音中…";try{const G=await j("/api/archive/blogs/furigana",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:_.id,title:_.title})});if(e.furiganaHtml=G.furigana_html||G.html||"",e.furiganaTitleHtml=G.title||"",e.furiganaBlocks=[],G.furigana_content_json)try{const z=JSON.parse(G.furigana_content_json);Array.isArray(z)&&(e.furiganaBlocks=z)}catch{}(e.furiganaHtml||e.furiganaBlocks.length)&&(e.furiganaOn=!0,v.classList.add("active"),ie())}finally{v.disabled=!1,v.textContent="振假名"}}});let t=null;function a(y,v=!1){const _=document.getElementById("appToast");_&&(_.textContent=String(y||""),_.classList.toggle("err",!!v),_.classList.remove("hidden"),t&&clearTimeout(t),t=setTimeout(()=>_.classList.add("hidden"),v?3600:2400))}function l(y,v){const _=document.createElement("a");_.href=y,v&&(_.download=v),_.rel="noopener",_.style.display="none",document.body.appendChild(_),_.click(),setTimeout(()=>_.remove(),1200)}(M=document.getElementById("bmTranslateBtn"))==null||M.addEventListener("click",async y=>{var G;const v=y.currentTarget,_=e.activeBlog;if(_){v.disabled=!0,v.textContent="翻译中…";try{const z=await j("/api/archive/blogs/translate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:_.id})});if(e.activeBlog&&String(e.activeBlog.id)===String(_.id)){(z.html||z.translation)&&(e.activeBlog.translation=z.html||z.translation),z.content_json&&(e.activeBlog.content_json=z.content_json),z.title_zh&&(e.activeBlog.title_zh=z.title_zh),e.activeBlog.has_translation=!0,e.furiganaOn=!1,e.furiganaBlocks=[],(G=document.getElementById("bmFuriganaBtn"))==null||G.classList.remove("active"),e.blogReadMode="ja-zh",ie();const H=(e.blogs||[]).find(te=>String(te.id)===String(_.id));H&&(H.has_translation=!0,z.title_zh&&(H.title_zh=z.title_zh))}a("翻译已完成")}catch(z){a(`翻译失败：${z&&z.message?z.message:"请稍后重试"}`,!0)}finally{v.disabled=!1,v.textContent="✨ 翻译"}}});let s=null;function i(y){var v;if((v=document.getElementById("confirmModal"))==null||v.classList.add("hidden"),s){const _=s;s=null,_(!!y)}}function d({title:y="确认操作",message:v="",confirmText:_="确认",danger:G=!1}={}){const z=document.getElementById("confirmModal"),H=document.getElementById("confirmTitle"),te=document.getElementById("confirmMsg"),de=document.getElementById("confirmOk");return!z||!H||!te||!de?Promise.resolve(!1):(H.textContent=y,te.textContent=v,de.textContent=_,de.className=G?"btn-danger":"btn-primary",z.classList.remove("hidden"),new Promise(se=>{s=se}))}(x=document.getElementById("confirmCancel"))==null||x.addEventListener("click",()=>i(!1)),(T=document.getElementById("confirmClose"))==null||T.addEventListener("click",()=>i(!1)),(C=document.getElementById("confirmOk"))==null||C.addEventListener("click",()=>i(!0)),(I=document.getElementById("confirmModal"))==null||I.addEventListener("click",y=>{y.target&&y.target.id==="confirmModal"&&i(!1)}),Re("keydown",y=>{y.key==="Escape"&&s&&i(!1)}),(k=document.getElementById("bmDelTransBtn"))==null||k.addEventListener("click",async y=>{var z;const v=y.currentTarget,_=e.activeBlog;if(!(!_||!await d({title:"确认删除译文",message:`确认删除「${(_.title||"该篇博客").slice(0,40)}」的中文翻译吗？删除后如需译文将需要重新触发 AI 翻译。`,confirmText:"确认删除",danger:!0}))){v.disabled=!0,v.textContent="删除中…";try{if(await j("/api/archive/blogs/delete_translation",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:_.id})}),e.activeBlog&&String(e.activeBlog.id)===String(_.id)){e.activeBlog.translation="",e.activeBlog.translated_content="",e.activeBlog.content_json="",e.activeBlog.title_zh="",e.activeBlog.has_translation=!1,e.furiganaOn=!1,e.furiganaBlocks=[],(z=document.getElementById("bmFuriganaBtn"))==null||z.classList.remove("active"),ie();const H=(e.blogs||[]).find(te=>String(te.id)===String(_.id));H&&(H.has_translation=!1,H.title_zh="")}a("已删除译文")}catch(H){a(`删除失败：${H&&H.message?H.message:"请稍后重试"}`,!0)}finally{v.disabled=!1,v.textContent="删译"}}}),(A=document.getElementById("bmCardBtn"))==null||A.addEventListener("click",async y=>{const v=y.currentTarget,_=e.activeBlog;if(!_)return;v.disabled=!0,v.textContent="生成中…";const G=document.documentElement.getAttribute("data-theme")==="dark",z=e.blogReadMode==="ja"?"ja-only":e.blogReadMode==="zh"?"zh-only":"ja-zh";try{const H=await j("/api/archive/blogs/card",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:_.id,mode:z,style:G?"editorial-dark":"editorial"})});if(!H.job_id)throw new Error(H.error||"未返回任务 ID");const te=`/api/archive/blogs/card_file?job_id=${encodeURIComponent(H.job_id)}`;if(H.status==="ready"||H.status==="done"){l(te,`blog-${_.id}.jpg`),a("博客长图已开始下载");return}for(let de=0;de<40;de++){await new Promise(wt=>setTimeout(wt,900));const se=await j(`/api/archive/blogs/card_status?job_id=${encodeURIComponent(H.job_id)}`);if(se.status==="done"||se.status==="ready"){l(te,`blog-${_.id}.jpg`),a("博客长图已开始下载");return}if(se.status==="failed"||se.status==="error")throw new Error(se.error||"长图生成失败")}throw new Error("长图生成超时，请稍后重试")}catch(H){a(`长图下载失败：${H&&H.message?H.message:"请稍后重试"}`,!0)}finally{v.disabled=!1,v.textContent="长图"}});const r=document.getElementById("bmBody");r&&(r.addEventListener("scroll",Ge,{passive:!0}),pe.push([r,"scroll",Ge,{passive:!0}])),(L=document.getElementById("calClose"))==null||L.addEventListener("click",()=>document.getElementById("calModal").classList.add("hidden")),($=document.getElementById("calModal"))==null||$.addEventListener("click",y=>{y.target.id==="calModal"&&document.getElementById("calModal").classList.add("hidden")}),(O=document.getElementById("calPrev"))==null||O.addEventListener("click",()=>{e.calMonth-=1,e.calMonth<1&&(e.calMonth=12,e.calYear-=1),$e()}),(P=document.getElementById("calNext"))==null||P.addEventListener("click",()=>{e.calMonth+=1,e.calMonth>12&&(e.calMonth=1,e.calYear+=1),$e()}),(q=document.getElementById("calYearSelect"))==null||q.addEventListener("change",y=>{e.calYear=Number(y.target.value)||e.calYear,$e()}),(U=document.getElementById("calMonthSelect"))==null||U.addEventListener("change",y=>{e.calMonth=Number(y.target.value)||e.calMonth,$e()}),(Me=document.getElementById("calClearDate"))==null||Me.addEventListener("click",()=>{document.getElementById("calModal").classList.add("hidden"),e.calMode==="messages"?(e.selectedDate="",N(!0)):(e.blogDate="",Y(!0))});const c=()=>{document.getElementById("searchModal").classList.remove("hidden"),setTimeout(()=>{var y;return(y=document.getElementById("globalSearchInput"))==null?void 0:y.focus()},40)};(Ee=document.getElementById("searchFab"))==null||Ee.addEventListener("click",c),(ke=document.getElementById("searchClose"))==null||ke.addEventListener("click",()=>document.getElementById("searchModal").classList.add("hidden")),(_e=document.getElementById("searchModal"))==null||_e.addEventListener("click",y=>{y.target.id==="searchModal"&&document.getElementById("searchModal").classList.add("hidden")}),(Ie=document.getElementById("globalSearchGo"))==null||Ie.addEventListener("click",ct),(Se=document.getElementById("globalSearchInput"))==null||Se.addEventListener("keyup",y=>{y.key==="Enter"&&ct()}),Pe("keydown",y=>{(y.ctrlKey||y.metaKey)&&y.key.toLowerCase()==="k"&&(y.preventDefault(),c())}),(Le=document.getElementById("lbClose"))==null||Le.addEventListener("click",()=>document.getElementById("lightbox").classList.add("hidden")),(m=document.getElementById("lbSourceBtn"))==null||m.addEventListener("click",()=>{Bt()}),(w=document.getElementById("lightbox"))==null||w.addEventListener("click",y=>{y.target.id==="lightbox"&&y.target.classList.add("hidden")}),(R=document.getElementById("lbPrev"))==null||R.addEventListener("click",()=>{e.lbIndex=(e.lbIndex-1+e.lbItems.length)%e.lbItems.length,Fe()}),(F=document.getElementById("lbNext"))==null||F.addEventListener("click",()=>{e.lbIndex=(e.lbIndex+1)%e.lbItems.length,Fe()}),Pe("keydown",y=>{const v=document.getElementById("lightbox"),_=document.getElementById("blogModal");v.classList.contains("hidden")?!_.classList.contains("hidden")&&y.key==="Escape"&&_.classList.add("hidden"):(y.key==="Escape"&&v.classList.add("hidden"),y.key==="ArrowLeft"&&document.getElementById("lbPrev").click(),y.key==="ArrowRight"&&document.getElementById("lbNext").click())});const o=et();j("/api/auth/me").then(y=>{var _,G,z,H;const v=y.user||null;e.user=v,e.isAdmin=!!(v&&v.role==="admin")||y.auth_enabled===!1,e.canTranslateBlog=!!(e.isAdmin||Array.isArray(y.capabilities)&&y.capabilities.includes("archive.blog.translate")||v&&Array.isArray(v.capabilities)&&v.capabilities.includes("archive.blog.translate")),e.isAdmin?((_=document.getElementById("adminBtn"))==null||_.classList.remove("hidden"),(G=document.getElementById("navLettersDesktop"))==null||G.classList.remove("hidden"),(z=document.getElementById("navLettersMobile"))==null||z.classList.remove("hidden")):v||(H=document.getElementById("loginBtn"))==null||H.classList.remove("hidden")}).catch(()=>{document.getElementById("adminBtn").classList.remove("hidden")});let n=null;const g=document.getElementById("searchFab"),p=document.getElementById("backTopFab");p==null||p.addEventListener("click",()=>{window.scrollTo({top:0,behavior:"smooth"})}),Pe("scroll",()=>{p&&p.classList.toggle("show",(window.scrollY||0)>360),g&&(g.classList.add("scrolling"),clearTimeout(n),n=setTimeout(()=>g.classList.remove("scrolling"),420))},{passive:!0});let E=0;const S=document.getElementById("lightbox");S==null||S.addEventListener("touchstart",y=>{E=y.changedTouches[0].clientX},{passive:!0}),S==null||S.addEventListener("touchend",y=>{var _;const v=y.changedTouches[0].clientX-E;Math.abs(v)>45&&((_=document.getElementById(v>0?"lbPrev":"lbNext"))==null||_.click())},{passive:!0}),await o}return xt(),function(){le.abort();try{be()}catch{}pe.forEach(([a,l,s,i])=>{try{a.removeEventListener(l,s,i)}catch{}}),pe.length=0}}const Rt="/v2/assets/hero-cards-Bu_dY6Ux.svg",Dt={class:"hidden","data-sakamichi-engine-mounted":"1"},qt=At({__name:"SakamichiArchiveView",setup(ge){const me=Tt();let le=null;return Ct(()=>{le=Pt({triSlash:Ot,heroCards:Rt},{onThemeChange(ue){me.colorScheme!==ue&&me.setColorScheme(ue)}})}),jt(()=>{le&&(le(),le=null)}),(ue,Ve)=>(zt(),Ht("span",Dt))}});export{qt as default};
