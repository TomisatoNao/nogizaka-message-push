import{d as Ft,k as Yt,o as Vt,z as Qt,b as Wt,e as Jt,L as Kt}from"./index-7wUVy2rC.js";import{b as kt}from"./blogMedia-Dy8a2Iaj.js";function Zt(be={},fe={}){const ce=new AbortController,ye=window.addEventListener.bind(window),nt=document.addEventListener.bind(document),ve=[];function ne(t,a,s){ye(t,a,s),ve.push([window,t,a,s])}function ze(t,a,s){nt(t,a,s),ve.push([document,t,a,s])}const je=window.__SAKAMICHI_THEME__||{},e={section:"home",user:null,isAdmin:!1,home:null,members:[],homeGalleryGroup:"all",selectedMember:"",months:[],selectedMonth:"",selectedDate:"",jumpMsgId:"",msgType:"",msgOrder:"desc",msgQuery:"",messages:[],msgPage:1,msgHasMore:!1,blogGroup:"all",blogAuthor:"",blogAuthors:[],blogDate:"",blogQuery:"",blogs:[],blogPage:1,blogHasMore:!1,gallerySource:"all",galleryMember:"",galleryYear:"",galleryOrder:"desc",galleryLayout:"masonry",galleryMembers:[],galleryYears:[],galleryItems:[],galleryPage:1,galleryHasMore:!1,galleryReqVer:0,blogReqVer:0,msgReqVer:0,loadingMore:!1,monthsCache:{},blogAuthorsCache:{},letters:[],spreadPage:0,carouselTimer:null,carouselPaused:!1,carouselIdx:0,calMode:"messages",calYear:new Date().getFullYear(),calMonth:new Date().getMonth()+1,calDays:{},lbItems:[],lbIndex:0,activeBlog:null,blogReadMode:"ja-zh",furiganaOn:!1,furiganaHtml:"",furiganaTitleHtml:"",furiganaBlocks:[]},lt="sakamichi_time_spa_prefs_v1";function It(){try{const t=localStorage.getItem(lt);if(!t)return;const a=JSON.parse(t);if(!a||typeof a!="object")return;typeof a.selectedMember=="string"&&a.selectedMember&&(e.selectedMember=a.selectedMember),(a.msgOrder==="asc"||a.msgOrder==="desc")&&(e.msgOrder=a.msgOrder),typeof a.msgType=="string"&&(e.msgType=a.msgType),typeof a.blogGroup=="string"&&a.blogGroup&&(e.blogGroup=a.blogGroup),typeof a.blogAuthor=="string"&&(e.blogAuthor=a.blogAuthor),(a.blogReadMode==="ja-zh"||a.blogReadMode==="ja"||a.blogReadMode==="zh")&&(e.blogReadMode=a.blogReadMode),typeof a.gallerySource=="string"&&a.gallerySource&&(e.gallerySource=a.gallerySource),typeof a.galleryMember=="string"&&(e.galleryMember=a.galleryMember),(a.galleryOrder==="asc"||a.galleryOrder==="desc")&&(e.galleryOrder=a.galleryOrder),(a.galleryLayout==="masonry"||a.galleryLayout==="grid")&&(e.galleryLayout=a.galleryLayout),typeof a.letterMember=="string"&&a.letterMember&&(e.letterMember=a.letterMember)}catch{}}function Y(){try{localStorage.setItem(lt,JSON.stringify({selectedMember:e.selectedMember||"",msgOrder:e.msgOrder||"desc",msgType:e.msgType||"",blogGroup:e.blogGroup||"all",blogAuthor:e.blogAuthor||"",blogReadMode:e.blogReadMode||"ja-zh",gallerySource:e.gallerySource||"all",galleryMember:e.galleryMember||"",galleryOrder:e.galleryOrder||"desc",galleryLayout:e.galleryLayout||"masonry",letterMember:e.letterMember||""}))}catch{}}It();function _t(){const t=je.settings||{};if(t.accent&&document.documentElement.style.setProperty("--accent",t.accent),t.radius&&document.documentElement.style.setProperty("--radius",t.radius),je.preview){const a=document.getElementById("previewBanner"),s=document.getElementById("previewThemeName");a&&a.classList.remove("hidden"),s&&je.name&&(s.textContent=je.name)}}function St(){var a;localStorage.getItem("sakamichi_v2_color_scheme")==="dark"&&document.documentElement.setAttribute("data-theme","dark"),(a=document.getElementById("themeToggle"))==null||a.addEventListener("click",()=>{const s=document.documentElement.getAttribute("data-theme")==="dark"?"light":"dark";document.documentElement.setAttribute("data-theme",s),typeof fe.onThemeChange=="function"&&fe.onThemeChange(s),localStorage.setItem("sakamichi_v2_color_scheme",s)})}async function T(t,a){const s=await fetch(t,Object.assign({credentials:"same-origin"},a||{}));if(!s.ok){let n=`HTTP ${s.status}`;try{const r=await s.json();r&&(Array.isArray(r.errors)&&r.errors[0]?n=String(r.errors[0]):r.msg?n=String(r.msg):r.message&&(n=String(r.message)))}catch{}throw new Error(n)}return await s.json()}function p(t){return String(t??"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;")}function $e(t){const a=V(t),s=a==="nogizaka"||a==="sakurazaka"||a==="hinatazaka"?a:"tri";document.documentElement.setAttribute("data-aura",s)}function V(t){const a=String(t||"").toLowerCase();return a.includes("nogi")||a.includes("乃木")?"nogizaka":a.includes("saku")||a.includes("櫻")||a.includes("樱")?"sakurazaka":a.includes("hina")||a.includes("日向")?"hinatazaka":"other"}function Q(t){const a=V(t);return a==="nogizaka"?"乃木坂46":a==="sakurazaka"?"櫻坂46":a==="hinatazaka"?"日向坂46":t||"坂道"}function Pe(t){const a=V(t);return a==="nogizaka"?"#7c4da8":a==="sakurazaka"?"#e27ba6":a==="hinatazaka"?"#4aa8e0":"#767087"}function K(t){return Number(t||0).toLocaleString("zh-CN")}function He(t){const a=String(t||"").trim();return a?!/^\/api\/archive\/(media|blog_media)\//i.test(a)||/[?&]thumb=/.test(a)?a:a+(a.includes("?")?"&thumb=1":"?thumb=1"):""}function ot(t){const a=String(t||"").trim();return a?/^(https?:\/\/|\/api\/|\/blog_media\/|\/media\/)/i.test(a)?a:"/api/archive/blog_media/"+a.replace(/\\/g,"/").replace(/^data\/blog_images\//i,"").replace(/^\/+/,"").split("/").map(encodeURIComponent).join("/"):""}function Z(t){e.section=t,document.querySelectorAll(".topnav .nav-item").forEach(a=>{a.classList.toggle("active",a.getAttribute("data-nav")===t)})}function Oe(t){try{const a=sessionStorage.getItem("st_spa_fc_"+t);return a==="1"?!0:a!=="0"}catch{return!0}}function Ye(t){const a=!Oe(t);try{sessionStorage.setItem("st_spa_fc_"+t,a?"1":"0")}catch{}return a}function q(t){const a=String(t||"").trim();if(!a)return"";if(/^\d{4}-\d{2}-\d{2}T/.test(a)){const s=new Date(a);if(!isNaN(s.getTime())){const n=r=>String(r).padStart(2,"0");return`${s.getFullYear()}-${n(s.getMonth()+1)}-${n(s.getDate())} ${n(s.getHours())}:${n(s.getMinutes())}`}}return a.replace("T"," ").slice(0,16)}function de(t){return{name:t.name||"",display:String(t.display||t.name||"").replace(/_/g," "),group:t.group||"",count:(t.stats&&t.stats.total!=null?t.stats.total:t.total!=null?t.total:t.count)||0,letters_total:t.letters_total||0}}function rt(t){const a=r=>String(r||"").replace(/[\s　_]+/g,"").toLowerCase(),s=a(t);if(!s)return"";const n=(e.members||[]).find(r=>a(r.name)===s||a(r.display)===s);return n?n.name:String(t||"")}function ge(t){return String(t||"").replace(/_/g," ").replace(/^[💜🌸💙🤍💚💛\s]*(?:乃木坂46|櫻坂46|樱坂46|日向坂46)\s*[·•・]\s*/u,"").trim()}function Bt(t,a){const s=t.member||t.author||"",n=ge(t.member_name||t.member_display||s),r=t.group||t.group_key||a.get(s)||a.get(n)||"",c=t.url||t.thumb_url||t.thumb||"";return{id:t.id!=null?String(t.id):"",blog_id:t.blog_id!=null?String(t.blog_id):"",url:c,thumb:t.thumb_url||t.thumb||He(c),member:n,member_dir:t.member_dir||s||n,group:r,source:t.source||(t.type==="blog"||t.blog_id?"blog":"message"),caption:t.caption||t.title||t.text||"",published_at:q(t.published_at||t.date||t.time||""),w:Number(t.w||t.width||0),h:Number(t.h||t.height||0)}}function it(){e.carouselTimer&&(clearInterval(e.carouselTimer),e.carouselTimer=null)}function Ve(t){return t?typeof t=="string"?t:t.ym?String(t.ym):t.value?String(t.value):t.year&&t.month?`${t.year}-${String(t.month).padStart(2,"0")}`:"":""}let Me=null;function Ee(){if(Me)try{Me.abort()}catch{}return Me=typeof AbortController<"u"?new AbortController:null,Me?Me.signal:void 0}function ke(t){const a=document.getElementById("appMain");if(a){if(t==="home"){a.innerHTML=`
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
    `}}async function ct(){if(Z("home"),e.homeLoading)return e.homeLoading;const t="sakamichi_time_spa_home_v1";if(!e.home){let a=!1;try{const s=localStorage.getItem(t);if(s){const n=JSON.parse(s);if(n&&n.summary){if(e.home=n,e.members=(n.members||[]).map(de),!e.selectedMember&&e.members.length){const r=e.members.find(c=>(c.count||0)>0)||e.members[0];e.selectedMember=r.name}Ie(),a=!0}}}catch{}return a||ke("home"),e.homeLoading=(async()=>{try{const s=await T("/api/archive/home");e.home=s;try{localStorage.setItem(t,JSON.stringify(s))}catch{}const n=Array.isArray(s.members)?s.members:[];if(n.length&&(e.members=n.map(de)),!e.selectedMember&&e.members.length){const r=e.members.find(c=>(c.count||0)>0)||e.members[0];e.selectedMember=r.name}e.section==="home"&&Ie()}catch(s){a||(document.getElementById("appMain").innerHTML=`<div class="loading-box">加载首页失败：${p(s&&s.message?s.message:"网络错误")}</div>`)}finally{e.homeLoading=null}})(),e.homeLoading}Ie()}function Ie(){var J,re,Le,we,xe,Ae,Te,Ce;$e(e.homeGalleryGroup==="all"?"tri":e.homeGalleryGroup);const t=document.getElementById("appMain"),a=e.home||{},s=a.summary||{},n=a.stats||{},r=s.total_messages!=null?s.total_messages:n.messages||0,c=s.total_blogs!=null?s.total_blogs:n.blogs||0,o=s.total_media!=null?s.total_media:n.photos||0,d=s.member_count!=null?s.member_count:n.members||e.members.length,l=s.today_stats&&s.today_stats.messages||0,i=s.today_stats&&s.today_stats.blogs||0,g=s.first_date&&s.last_date?`${s.first_date} — ${s.last_date}`:s.date_span||"持续收录中",h=q(s.last_updated||""),E=new Map;(e.members||[]).forEach(f=>{f.group&&(E.set(f.name,f.group),E.set(f.display,f.group))});const j=(Array.isArray(a.recent_pics)&&a.recent_pics.length?a.recent_pics:Array.isArray(a.latest_photos)?a.latest_photos:[]).map(f=>Bt(f,E)).filter(f=>e.homeGalleryGroup==="all"?!0:V(f.group)===e.homeGalleryGroup).slice(0,15),B=5,w=Math.max(1,Math.ceil(j.length/B));e.spreadPage=Math.max(0,Math.min(e.spreadPage||0,w-1));const z=e.spreadPage*B,A=j.slice(z,z+B),m=A[0]||null,u=A.slice(1),$={};(a.blog_groups||[]).forEach(f=>{$[V(f.key||f.name)]=f});const I={nogizaka:0,sakurazaka:0,hinatazaka:0};(e.members||[]).forEach(f=>{const b=V(f.group);b in I&&(I[b]+=Number(f.count||0))});const _=Array.isArray(a.recent_feed)?a.recent_feed:[],H=(_.filter(f=>f.type==="msg").length?_.filter(f=>f.type==="msg"):a.recent_messages||a.latest_messages||[]).slice(0,6),O=(Array.isArray(a.recent_blogs)&&a.recent_blogs.length?a.recent_blogs:_.filter(f=>f.type==="blog").length?_.filter(f=>f.type==="blog"):a.latest_blogs||[]).slice(0,6),R=l>0?`持续归档 <span class="stat-delta-pill">+${l} 今日</span>`:`今日 +${l}`,P=i>0?`3 个团体 <span class="stat-delta-pill">+${i} 今日</span>`:`3 个团体 · 今日 +${i}`;t.innerHTML=`
      <div class="hero-vault">
      <section class="hero-card">
        <div class="hero-left">
          <div class="hero-kicker"><img src="${be.triSlash||""}" alt="" /><span>SAKAMICHI ARCHIVE</span></div>
          <h1 class="hero-title">坂道<span class="hl">时光</span>归档</h1>
          <p class="hero-desc">收藏乃木坂46、櫻坂46与日向坂46的成员消息、官方博客与写真。</p>
          <div class="hero-actions">
            <button type="button" class="btn-primary" id="heroGalleryBtn">浏览写真 →</button>
            <button type="button" class="btn-link" id="heroChannelBtn">进入归档频道 ›</button>
          </div>
        </div>
        <div class="hero-art"><img src="${be.heroCards||""}" alt="三坂46典藏票根" /></div>
      </section>

      <section class="stats-card">
        <div class="stats-grid">
          <div class="stat-cell" data-jump="messages">
            <div class="stat-label"><span class="stat-dot" style="background:#7c4da8"></span><span>Message 消息</span></div>
            <div class="stat-val">${K(r)}<span class="stat-unit">条</span></div>
            <div class="stat-sub">${d} 位归档成员 · ${R}</div>
          </div>
          <div class="stat-cell" data-jump="blogs">
            <div class="stat-label"><span class="stat-dot" style="background:#e27ba6"></span><span>官方博客</span></div>
            <div class="stat-val">${K(c)}<span class="stat-unit">篇</span></div>
            <div class="stat-sub">${P}</div>
          </div>
          <div class="stat-cell" data-jump="gallery">
            <div class="stat-label"><span class="stat-dot" style="background:#4aa8e0"></span><span>全域媒体</span></div>
            <div class="stat-val">${K(o)}<span class="stat-unit">项</span></div>
            <div class="stat-sub">消息媒体与官方博客高清写真</div>
          </div>
          <div class="stat-cell" data-jump="blogs">
            <div class="stat-label"><span class="stat-dot" style="background:#eab308"></span><span>归档年谱</span></div>
            <div class="stat-val span-val">${p(g)}</div>
            <div class="stat-sub">最近更新 ${p(h||"实时同步")}</div>
          </div>
        </div>
        <div class="stats-foot">
          <span class="live-dot"></span>
          <span>实时监控中 · 历史消息与官方博客已同步</span>
        </div>
      </section>
      </div>

      <section>
        <div class="sec-head">
          <div class="sec-title-wrap">
            <h2 class="sec-title"><img src="${be.triSlash||""}" alt="" /><span>综合写真画廊</span></h2>
            <span class="sec-en">Photobook Spread</span>
          </div>
          <div class="sec-tools">
            <div class="pill-group" id="homePhotoGroupPills">
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="all"?"active":""}" data-g="all">全部</button>
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="nogizaka"?"active":""}" data-g="nogizaka"><span class="gdot" style="background:#7c4da8"></span>乃木坂</button>
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="sakurazaka"?"active":""}" data-g="sakurazaka"><span class="gdot" style="background:#e27ba6"></span>櫻坂</button>
              <button type="button" class="pill-btn ${e.homeGalleryGroup==="hinatazaka"?"active":""}" data-g="hinatazaka"><span class="gdot" style="background:#4aa8e0"></span>日向坂</button>
            </div>
            ${w>1?`
              <div class="spread-nav-arrows">
                <button type="button" class="spread-arrow" id="carPrev" aria-label="上一组">‹</button>
                <button type="button" class="spread-arrow" id="carNext" aria-label="下一组">›</button>
              </div>
            `:""}
            <button type="button" class="more-link" id="homeMoreGallery">查看相册 ↗</button>
          </div>
        </div>
        <div class="carousel-wrap" id="homeCarouselWrap">
          ${m?`
            <div class="spread-grid ${u.length===0?"is-single":""}" id="homePhotoGrid">
              <article class="spread-featured carousel-card" data-pidx="${z}">
                <div class="spread-featured-inner">
                  <img src="${p(m.thumb||m.url)}" alt="" loading="lazy" />
                  <div class="spread-featured-scrim">
                    <span class="spread-kicker"><span class="gdot" style="background:${Pe(m.group)}"></span>FEATURED · 精选画报</span>
                    <div class="spread-caption">
                      <div class="spread-caption-meta"><span class="gdot" style="background:${Pe(m.group)}"></span>${p(Q(m.group))} · ${p(m.member)} · ${m.source==="blog"?"官方博客":"消息写真"}</div>
                      <h3 class="spread-caption-title">${p(m.caption||m.published_at||"高清写真典藏")}</h3>
                    </div>
                  </div>
                </div>
              </article>
              ${u.map((f,b)=>`
                <article class="spread-tile carousel-card" data-pidx="${z+1+b}">
                  <div class="spread-tile-thumb">
                    <img src="${p(f.thumb||f.url)}" alt="" loading="lazy" />
                    <span class="photo-badge"><span class="gdot" style="background:${Pe(f.group)}"></span>${p(Q(f.group))}</span>
                    <span class="photo-zoom">⤢</span>
                  </div>
                  <div class="photo-meta">
                    <div class="photo-meta-top">
                      <span class="photo-author">${p(f.member)}</span>
                      <span class="photo-src">${f.source==="blog"?"官方博客":"消息写真"}</span>
                    </div>
                  </div>
                </article>
              `).join("")}
            </div>
          `:'<div class="loading-box" style="width:100%">该团体暂无最新写真</div>'}
        </div>
        ${w>1?`<div class="carousel-dots" id="homeCarouselDots">${Array.from({length:w},(f,b)=>`<button type="button" class="carousel-dot ${b===e.spreadPage?"active":""}" data-dot="${b}" aria-label="第 ${b+1} 组"></button>`).join("")}</div>`:""}
      </section>

      <section id="channelSection">
        <div class="sec-head">
          <div class="sec-title-wrap">
            <h2 class="sec-title"><img src="${be.triSlash||""}" alt="" /><span>三坂归档频道</span></h2>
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
            <div class="channel-stats">Message ${K(I.nogizaka)} · 博客 ${K((J=$.nogizaka)==null?void 0:J.total)}</div>
          </article>
          <article class="channel-card saku" data-channel="sakurazaka">
            <span class="channel-arrow">↗</span>
            <div>
              <div class="channel-en">SAKURAZAKA46</div>
              <div class="channel-name">櫻坂46</div>
            </div>
            <div class="channel-stats">Message ${K(I.sakurazaka)} · 博客 ${K((re=$.sakurazaka)==null?void 0:re.total)}</div>
          </article>
          <article class="channel-card hina" data-channel="hinatazaka">
            <span class="channel-arrow">↗</span>
            <div>
              <div class="channel-en">HINATAZAKA46</div>
              <div class="channel-name">日向坂46</div>
            </div>
            <div class="channel-stats">Message ${K(I.hinatazaka)} · 博客 ${K((Le=$.hinatazaka)==null?void 0:Le.total)}</div>
          </article>
        </div>
      </section>

      <section class="dual-grid">
        <div class="panel-card">
          <div class="panel-head">
            <h3 class="panel-title">最新消息动态 <span class="panel-title-en">Messages</span></h3>
            <button type="button" class="more-link" data-jump="messages">更多 →</button>
          </div>
          ${H.map((f,b)=>{const v=String(f.member_display||f.member||"").replace(/_/g," "),M=f.group||E.get(f.member||"")||"",N=q(f.published_at||f.time||f.date||"").slice(5,16),x=f.translation||f.translated_text||f.text||f.preview||"[媒体消息]";return`
            <div class="feed-row" data-home-midx="${b}">
              <div class="feed-top">
                <span class="feed-author">${p(v)} <span style="color:var(--muted);font-weight:400">${p(Q(M))}</span></span>
                <span class="feed-time">${p(N)}</span>
              </div>
              <div class="feed-text">${p(x)}</div>
            </div>
          `}).join("")}
        </div>
        <div class="panel-card">
          <div class="panel-head">
            <h3 class="panel-title">最新公式博客 <span class="panel-title-en">Blog</span></h3>
            <button type="button" class="more-link" data-jump="blogs">更多 →</button>
          </div>
          ${O.map(f=>{const b=String(f.title||"无标题").trim(),v=String(f.title_zh||"").trim(),M=!!(v&&v!==b);return`
            <div class="feed-row" data-blog-id="${p(f.id)}">
              ${M?`<div class="blog-row-title-jp">${p(b)}</div>`:""}
              <div class="feed-top">
                <span class="feed-author">${p(M?v:b)}</span>
                <span class="feed-time">${p(q(f.date||f.published_at||"").slice(5,16))}</span>
              </div>
              <div class="feed-text">${p(Q(f.group||f.group_key))} · ${p(f.author||"")}</div>
            </div>
          `}).join("")}
        </div>
      </section>
    `,(we=document.getElementById("heroGalleryBtn"))==null||we.addEventListener("click",()=>ee()),(xe=document.getElementById("heroChannelBtn"))==null||xe.addEventListener("click",()=>{var f;(f=document.getElementById("channelSection"))==null||f.scrollIntoView({behavior:"smooth"})}),(Ae=document.getElementById("homeMoreGallery"))==null||Ae.addEventListener("click",()=>ee()),t.querySelectorAll("[data-jump]").forEach(f=>{f.addEventListener("click",()=>Et(f.getAttribute("data-jump")))}),t.querySelectorAll("#homePhotoGroupPills .pill-btn").forEach(f=>{f.addEventListener("click",()=>{e.homeGalleryGroup=f.getAttribute("data-g")||"all",e.spreadPage=0,Ie()})}),t.querySelectorAll("#homePhotoGrid .carousel-card").forEach(f=>{f.addEventListener("click",()=>{const b=Number(f.getAttribute("data-pidx")||0);oe(j,b)})}),it();const D=document.getElementById("homeCarouselWrap");function W(f){w<=1||(e.spreadPage=(f%w+w)%w,Ie())}w>1&&(document.querySelectorAll("#homeCarouselDots .carousel-dot").forEach(f=>{f.addEventListener("click",()=>W(Number(f.getAttribute("data-dot")||0)))}),(Te=document.getElementById("carPrev"))==null||Te.addEventListener("click",()=>W(e.spreadPage-1)),(Ce=document.getElementById("carNext"))==null||Ce.addEventListener("click",()=>W(e.spreadPage+1)),D==null||D.addEventListener("mouseenter",()=>{e.carouselPaused=!0}),D==null||D.addEventListener("mouseleave",()=>{e.carouselPaused=!1}),D==null||D.addEventListener("touchstart",()=>{e.carouselPaused=!0},{passive:!0}),D==null||D.addEventListener("touchend",()=>{e.carouselPaused=!1},{passive:!0}),e.carouselTimer=setInterval(()=>{e.section!=="home"||e.carouselPaused||document.hidden||document.getElementById("lightbox").classList.contains("hidden")&&W(e.spreadPage+1)},6500)),t.querySelectorAll("[data-channel]").forEach(f=>{f.addEventListener("click",()=>{e.blogGroup=f.getAttribute("data-channel")||"all",e.blogAuthor="",F(!0)})}),t.querySelectorAll("[data-home-midx]").forEach(f=>{f.addEventListener("click",()=>{const b=H[Number(f.getAttribute("data-home-midx"))];if(!b)return;const v=rt(b.member||b.member_display||""),M=q(b.published_at||b.time||b.date||"");v&&(e.selectedMember=v),e.selectedMonth=M.length>=7?M.slice(0,7):"",e.selectedDate="",e.msgType="",e.msgQuery="",e.jumpMsgId=String(b.id||""),G(!0)})}),t.querySelectorAll("[data-blog-id]").forEach(f=>{f.addEventListener("click",()=>qe(f.getAttribute("data-blog-id")))})}let Re=null;function De(){Re&&(Re(),Re=null)}function _e(t,a){const s=document.getElementById(t);if(!s)return;const{options:n=[],value:r="",allowAll:c=!1,allLabel:o="全部成员",unit:d="",triggerText:l="",onChange:i=()=>{}}=a,g=n.find(w=>w.value===r),h=l||(g?`${g.label}${g.count?` (${g.count}${d})`:""}`:o);s.innerHTML=`
      <div class="gm-wrap">
        <button type="button" class="gm-trigger" data-gm-btn>
          <span class="gm-trigger-label">${p(h)}</span>
          <span style="opacity:.65;font-size:11px;">▾</span>
        </button>
        <div class="gm-pop hidden" data-gm-pop>
          <div class="gm-search-box">
            <input type="search" class="gm-search-input" data-gm-search placeholder="搜索成员 / 作者…" />
          </div>
          <div class="gm-list" data-gm-list></div>
        </div>
      </div>
    `;const E=s.querySelector("[data-gm-btn]"),L=s.querySelector("[data-gm-pop]"),k=s.querySelector("[data-gm-search]"),S=s.querySelector("[data-gm-list]"),j={};function B(w){const z=(w||"").trim().toLowerCase(),A={nogizaka:[],sakurazaka:[],hinatazaka:[],other:[]};n.forEach(I=>{if(z&&!I.label.toLowerCase().includes(z)&&!I.value.toLowerCase().includes(z))return;const _=V(I.group);(A[_]||A.other).push(I)});const m=[["nogizaka","乃木坂46","#7c4da8"],["sakurazaka","櫻坂46","#e27ba6"],["hinatazaka","日向坂46","#4aa8e0"],["other","运营 / 其他","#767087"]];let u="";c&&!z&&(u+=`<button type="button" class="gm-opt ${r?"":"active"}" data-gm-val=""><span>${p(o)}</span><span class="gm-opt-cnt">${n.length}</span></button>`);let $=!1;m.forEach(([I,_,H])=>{const O=A[I];if(!O.length)return;$=!0;const R=!z&&!!j[I];u+=`
          <button type="button" class="gm-group-hd" data-gm-g="${I}">
            <span class="gm-group-left"><span class="gdot" style="background:${H}"></span><span>${_} (${O.length})</span></span>
            <span>${R?"▸":"▾"}</span>
          </button>
        `,R||O.forEach(P=>{u+=`<button type="button" class="gm-opt ${P.value===r?"active":""}" data-gm-val="${p(P.value)}"><span>${p(P.label)}</span>${P.count?`<span class="gm-opt-cnt">${P.count}${d}</span>`:""}</button>`})}),$||(u+='<div style="padding:18px;text-align:center;color:var(--muted);font-size:12px;">无匹配结果</div>'),S.innerHTML=u,S.querySelectorAll("[data-gm-g]").forEach(I=>{I.addEventListener("click",_=>{_.stopPropagation();const H=I.getAttribute("data-gm-g");j[H]=!j[H],B(k.value)})}),S.querySelectorAll("[data-gm-val]").forEach(I=>{I.addEventListener("click",()=>{const _=I.getAttribute("data-gm-val")||"";De(),i(_)})})}E.addEventListener("click",w=>{w.stopPropagation();const z=L.classList.contains("hidden");if(De(),!z)return;L.classList.remove("hidden"),E.classList.add("open"),B(""),setTimeout(()=>k.focus(),20);const A=u=>{s.contains(u.target)||De()},m=u=>{u.key==="Escape"&&De()};ze("click",A),ze("keydown",m),Re=()=>{L.classList.add("hidden"),E.classList.remove("open"),document.removeEventListener("click",A),document.removeEventListener("keydown",m)}}),k.addEventListener("input",()=>B(k.value))}let U=null;function dt(t,a){U&&(U.disconnect(),U=null);const s=document.getElementById(t);!s||typeof IntersectionObserver>"u"||(U=new IntersectionObserver(n=>{n.some(r=>r.isIntersecting)&&!e.loadingMore&&a()},{rootMargin:"320px"}),U.observe(s))}const Qe=.25;let se=null;const le=new Map;let gt=!1,We=0;function Lt(t){if(!t)return!1;const a=document.fullscreenElement||document.webkitFullscreenElement||null;return!!(a&&(a===t||typeof a.contains=="function"&&a.contains(t))||document.pictureInPictureElement&&document.pictureInPictureElement===t)}function Ne(t,{force:a=!1}={}){if(!(!t||typeof t.pause!="function"||t.paused)&&!(!a&&Lt(t)))try{t.pause()}catch{}}function X(t=null,{force:a=!1}={}){(document.getElementById("appMain")||document).querySelectorAll("video, audio").forEach(n=>{n!==t&&Ne(n,{force:a})});for(const n of le.values())n!==t&&Ne(n,{force:a})}function wt(t){if(!t||typeof t.getBoundingClientRect!="function")return!1;const a=t.getBoundingClientRect();if(a.width<=0||a.height<=0)return!1;const s=window.innerWidth||document.documentElement.clientWidth||0,n=window.innerHeight||document.documentElement.clientHeight||0,r=Math.max(0,Math.min(a.right,s)-Math.max(a.left,0)),c=Math.max(0,Math.min(a.bottom,n)-Math.max(a.top,0));return r*c/(a.width*a.height)>=Qe}function Je(){if(We)return;We=(typeof window.requestAnimationFrame=="function"?window.requestAnimationFrame.bind(window):a=>window.setTimeout(a,16))(()=>{We=0;for(const[a,s]of le.entries())wt(a)||Ne(s)})}function xt(){return typeof IntersectionObserver=="function"?(se||(se=new IntersectionObserver(t=>{for(const a of t)if(!a.isIntersecting||a.intersectionRatio<Qe){const s=le.get(a.target);s&&Ne(s)}},{threshold:[0,Qe]})),se):(gt||(gt=!0,ne("scroll",Je,{passive:!0}),ne("resize",Je,{passive:!0})),null)}function At(t){if(!t||t.tagName!=="VIDEO"&&t.tagName!=="AUDIO")return;const a=t.tagName==="AUDIO"&&t.closest(".msg-voice-card")||t;if(le.has(a))return;le.set(a,t);const s=xt();s?s.observe(a):Je()}function Ke(){if(se)for(const t of le.keys())try{se.unobserve(t)}catch{}le.clear()}ze("visibilitychange",()=>{(document.hidden||document.visibilityState!=="visible")&&X(null,{force:!0})}),ne("pagehide",()=>X(null,{force:!0})),ne("blur",()=>X(null,{force:!1}));async function G(t=!0){Z("messages");const a=++e.msgReqVer,s=document.getElementById("appMain");t?e.messages.length||ke("messages"):e.loadingMore=!0;const n=t?Ee():void 0;try{if(!e.members.length){const d=await T("/api/archive/members").catch(()=>({members:[]}));e.members=(d.members||[]).map(de)}if(!e.selectedMember&&e.members.length){const d=e.members.find(l=>(l.count||0)>0)||e.members[0];e.selectedMember=d.name}if(t){e.msgPage=1,e.messages=[];const d=e.monthsCache[e.selectedMember];if(d)e.months=d;else{const i=await T(`/api/archive/months?member=${encodeURIComponent(e.selectedMember)}`).catch(()=>({months:[]}));if(a!==e.msgReqVer)return;e.months=i.months||[],e.monthsCache[e.selectedMember]=e.months}const l=e.months.map(Ve).filter(Boolean);(!e.selectedMonth||!l.includes(e.selectedMonth))&&(e.selectedMonth=l[0]||"")}if(!e.msgQuery.trim()&&!e.selectedMonth){e.messages=[],e.msgHasMore=!1,Ge();return}let r;if(e.msgQuery.trim()){const d=e.msgType?`&type=${encodeURIComponent(e.msgType)}`:"";r=`/api/archive/search?member=${encodeURIComponent(e.selectedMember)}&q=${encodeURIComponent(e.msgQuery.trim())}&page=${e.msgPage}&order=${e.msgOrder}${d}`}else{const d=e.selectedMonth.split("-"),l=`&year=${Number(d[0])}&month=${Number(d[1])}`,i=e.msgType?`&type=${encodeURIComponent(e.msgType)}`:"",g=e.selectedDate?120:30;r=`/api/archive/messages?member=${encodeURIComponent(e.selectedMember)}&page=${e.msgPage}&per_page=${g}&order=${e.msgOrder}${l}${i}`}const c=await T(r,n?{signal:n}:void 0);if(a!==e.msgReqVer)return;let o=c.messages||c.items||c.results||[];e.selectedDate&&(o=o.filter(d=>String(d.published_at||d.time||d.created_at||"").startsWith(e.selectedDate))),e.messages=t?o:e.messages.concat(o),e.msgHasMore=!e.selectedDate&&!!(c.total_pages&&c.total_pages>e.msgPage||c.has_more),Ge()}catch(r){if(r&&r.name==="AbortError"||a!==e.msgReqVer)return;s.innerHTML=`<div class="loading-box">加载消息失败：${p(r&&r.message?r.message:"网络错误")}</div>`}finally{e.loadingMore=!1}}function Tt(t){const a=String(t||"").match(/(\d{4})[-/](\d{2})[-/](\d{2})/);if(!a)return{key:"",label:""};const s=`${a[1]}.${a[2]}.${a[3]}`,n=new Date(Number(a[1]),Number(a[2])-1,Number(a[3])),r=["星期日","星期一","星期二","星期三","星期四","星期五","星期六"],c=Number.isNaN(n.getTime())?"":r[n.getDay()];return{key:s,label:c?`${s} · ${c}`:s}}function Ct(t){const a=V(t);return a==="nogizaka"?"NOGIZAKA46 VOICE":a==="sakurazaka"?"SAKURAZAKA46 VOICE":a==="hinatazaka"?"HINATAZAKA46 VOICE":"MEMBER VOICE"}function zt(t,a){const s=V(t)||"hinatazaka",n={nogizaka:["#8f65c4","#5c3690","#cbb2f0","N46"],sakurazaka:["#ee9fc0","#c95384","#f8d4e3","S46"],hinatazaka:["#72c3f2","#328ec9","#c8ebfc","H46"]},[r,c,o,d]=n[s]||n.hinatazaka,l=`v-${p(s)}-${p(String(a))}`;return`
      <div class="voice-vinyl-stage" aria-hidden="true">
        <svg class="voice-vinyl-disc" viewBox="0 0 88 88" fill="none">
          <defs>
            <radialGradient id="vd-${l}" cx="45%" cy="40%" r="55%">
              <stop offset="0%" stop-color="#35384a"/>
              <stop offset="55%" stop-color="#181924"/>
              <stop offset="100%" stop-color="#0d0e15"/>
            </radialGradient>
            <linearGradient id="vs-${l}" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#ffffff" stop-opacity="0.22"/>
              <stop offset="45%" stop-color="#ffffff" stop-opacity="0"/>
              <stop offset="100%" stop-color="#ffffff" stop-opacity="0.14"/>
            </linearGradient>
          </defs>
          <circle cx="44" cy="44" r="41" fill="url(#vd-${l})" stroke="rgba(255,255,255,0.18)" stroke-width="0.9"/>
          <circle cx="44" cy="44" r="36.5" stroke="rgba(255,255,255,0.09)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="32" stroke="rgba(255,255,255,0.08)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="27.5" stroke="rgba(255,255,255,0.09)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="23" stroke="rgba(255,255,255,0.07)" stroke-width="0.6"/>
          <path d="M 15,24 A 34,34 0 0 1 64,15 L 44,44 Z" fill="url(#vs-${l})"/>
          <path d="M 73,64 A 34,34 0 0 1 24,73 L 44,44 Z" fill="url(#vs-${l})"/>
          <circle cx="44" cy="44" r="15.5" fill="${r}"/>
          <circle cx="44" cy="44" r="13" stroke="${o}" stroke-opacity="0.65" stroke-width="0.8"/>
          <text x="44" y="48" text-anchor="middle" fill="#ffffff" font-family="Georgia, serif" font-size="10.5" font-style="italic" font-weight="700">46</text>
          <circle cx="44" cy="44" r="3.2" fill="#181924" stroke="#ffffff" stroke-opacity="0.7" stroke-width="0.8"/>
        </svg>
        <div class="voice-sleeve" style="background:linear-gradient(135deg, ${r}, ${c});">
          <span class="voice-sleeve-kicker">ON AIR</span>
          <span class="voice-sleeve-code">${d}</span>
        </div>
      </div>
    `}function Ge(){var S,j,B,w,z,A;X(null,{force:!0}),Ke();const t=document.getElementById("appMain");e.members.map(m=>`<option value="${p(m.name)}" ${m.name===e.selectedMember?"selected":""}>${p((m.display||m.name).replace(/_/g," "))} (${m.count||0})</option>`).join("");const a=(e.months||[]).length?(e.months||[]).map(m=>{const u=Ve(m),$=typeof m=="object"&&m&&m.count?` (${m.count})`:"";return u?`<option value="${p(u)}" ${u===e.selectedMonth?"selected":""}>${p(u)}${$}</option>`:""}).filter(Boolean).join(""):'<option value="">暂无月份</option>',s=Oe("messages"),n=e.members.find(m=>m.name===e.selectedMember);$e(n&&n.group?n.group:"tri");const c={"":"全部类型",text:"文字",picture:"图片",voice:"语音",video:"视频"}[e.msgType]||e.msgType||"全部类型",o=[n?n.display:e.selectedMember,e.selectedDate||e.selectedMonth||"全部时间",c].filter(Boolean).join(" · "),d=[],l=new Set,i=e.messages.length?(()=>{let m="";return e.messages.map((u,$)=>{const I=u.media_url||u.url||u.file_url||"",_=String(u.type||"").toLowerCase(),H=u.translated_text||u.translation||"",O=q(u.published_at||u.time||u.created_at||""),R=V(u.group||n&&n.group||"")||"hinatazaka",{key:P,label:D}=Tt(u.published_at||u.time||u.created_at||O);let W="";P&&P!==m&&(m=P,l.has(P)||(l.add(P),d.push({key:P,shortLabel:P.slice(5)})),W=`<div class="msg-date-divider" data-msg-date-anchor="${p(P)}"><span class="msg-date-pill">${p(D)}</span></div>`);let J="";I&&(_==="video"||/\.(mp4|mov|webm)(\?|$)/i.test(I)?J=`
              <div class="msg-media">
                <div class="msg-video-card">
                  <div class="msg-video-head"><span>● VIDEO · 成员影像</span><span>${p(Q(R)||"ARCHIVE")}</span></div>
                  <video src="${p(I)}#t=0.001" controls playsinline preload="metadata"></video>
                </div>
              </div>`:_==="voice"||_==="audio"||/\.(m4a|mp3|ogg|wav)(\?|$)/i.test(I)?J=`
              <div class="msg-media">
                <div class="msg-voice-card" data-group="${p(R)}">
                  ${zt(R,$)}
                  <div class="voice-deck">
                    <div class="voice-deck-head">
                      <span class="voice-eyebrow">
                        <span class="voice-live-dot"></span>
                        <span class="voice-state-text">ON AIR · 成员语音</span>
                        <span class="voice-eq" aria-hidden="true"><span></span><span></span><span></span></span>
                      </span>
                      <span class="voice-group-badge">${p(Ct(R))}</span>
                    </div>
                    <audio src="${p(I)}" controls></audio>
                  </div>
                </div>
              </div>`:J=`<div class="msg-media"><img src="${p(He(I))}" alt="" loading="lazy" data-msg-img="${$}" /></div>`);const re=e.jumpMsgId&&String(u.id||"")===String(e.jumpMsgId);return`
          ${W}
          <article class="msg-card ${re?"highlight-jump":""}" data-msgid="${p(u.id||"")}">
            <div class="msg-head">
              <span class="feed-author">${p(String(u.member_display||u.member||e.selectedMember).replace(/_/g," "))}</span>
              <span class="feed-time">${p(O)}</span>
            </div>
            ${u.text?`<div class="msg-text ${H?"":"solo"}">${te(u.text,e.msgQuery)}</div>`:""}
            ${H?`<div class="msg-zh">${te(H,e.msgQuery)}</div>`:""}
            ${J}
          </article>
        `}).join("")})():'<div class="loading-box">暂无匹配消息</div>',g=(e.months||[]).slice(0,8);let h="";const E=g.map(m=>{const u=Ve(m);if(!u)return"";const $=u.slice(0,4),I=`${Number(u.slice(5,7))||u.slice(5,7)}月`,_=typeof m=="object"&&m&&m.count!=null?m.count:"",H=u===e.selectedMonth,O=$&&$!==h?`<div class="tl-year">${p($)}</div>`:"";h=$||h;const R=H&&d.length?`<div class="tl-days">${d.slice(0,8).map((P,D)=>`<button type="button" class="tl-day ${D===0?"active":""}" data-tl-day="${p(P.key)}">${p(P.shortLabel)}</button>`).join("")}</div>`:"";return`${O}<button type="button" class="tl-month ${H?"active":""}" data-tl-month="${p(u)}"><span>${p(I)}</span>${_!==""?`<span>${p(String(_))}</span>`:""}</button>${R}`}).filter(Boolean).join(""),L=!!E;t.innerHTML=`
      <section class="filter-bar ${s?"is-collapsed-bar":""}">
        <div class="filter-collapse-hd" id="msgCollapseHd">
          <span class="filter-collapse-summary ${s?"is-summary":""}">${p(s?o:"消息筛选条件")}</span>
          <button type="button" class="filter-collapse-btn" id="msgCollapseBtn" aria-expanded="${!s}">${s?"筛选 ▾":"收起 ▴"}</button>
        </div>
        <div class="filter-body ${s?"is-collapsed":""}">
          <div class="filter-row filter-row-msg-primary">
            <div id="msgMemberMount" class="gm-host gm-host-full"></div>
            <div class="filter-inline-pair">
              <select class="ctrl-select" id="msgMonthSel">${a}</select>
              <button type="button" class="chip-btn filter-cal-btn ${e.selectedDate?"active":""}" id="msgCalBtn">📅 ${e.selectedDate||"月历定位"}</button>
              ${e.selectedDate?'<button type="button" class="chip-btn filter-clear-btn" id="msgCalClear" aria-label="清除日期">✕</button>':""}
            </div>
            <div class="filter-chip-strip filter-chip-strip-5">
              ${[["","全部"],["text","文字"],["picture","图片"],["voice","语音"],["video","视频"]].map(([m,u])=>`<button type="button" class="chip-btn ${e.msgType===m?"active":""}" data-mtype="${m}">${u}</button>`).join("")}
            </div>
          </div>
          <div class="filter-row filter-row-search-pair">
            <button type="button" class="chip-btn filter-order-btn" id="msgOrderBtn">${e.msgOrder==="desc"?"↓ 最新优先":"↑ 最早优先"}</button>
            <input type="search" class="ctrl-input" id="msgSearchInput" value="${p(e.msgQuery)}" placeholder="检索当前成员消息…" />
          </div>
        </div>
      </section>
      <div class="msg-layout ${L?"":"no-rail"}">
        <div class="msg-stream-col">
          <div class="msg-list">${i}</div>
          ${e.msgHasMore?'<div class="load-more-wrap"><button type="button" class="btn-primary" id="msgMoreBtn">加载更多消息</button></div>':""}
        </div>
        ${L?`<aside class="timeline-rail" id="msgTimelineRail" aria-label="时间标尺">${E}</aside>`:""}
      </div>
    `,t.querySelectorAll("#msgTimelineRail [data-tl-month]").forEach(m=>{m.addEventListener("click",()=>{const u=m.getAttribute("data-tl-month")||"";u&&(e.selectedMonth=u,e.selectedDate="",G(!0))})}),t.querySelectorAll("#msgTimelineRail [data-tl-day]").forEach(m=>{m.addEventListener("click",()=>{const u=m.getAttribute("data-tl-day")||"",$=t.querySelector(`[data-msg-date-anchor="${u}"]`);$&&$.scrollIntoView({behavior:"smooth",block:"start"}),t.querySelectorAll("#msgTimelineRail .tl-day").forEach(I=>I.classList.toggle("active",I===m))})}),t.querySelectorAll(".msg-list video, .msg-list audio").forEach(m=>{At(m);const u=m.tagName==="AUDIO",$=u?m.closest(".msg-voice-card"):null,I=$==null?void 0:$.querySelector(".voice-state-text");if(m.addEventListener("play",()=>{X(m,{force:!0}),$&&$.classList.add("is-playing"),I&&(I.textContent="ON AIR · 播放中")}),u){const _=()=>{$==null||$.classList.remove("is-playing"),I&&(I.textContent="ON AIR · 成员语音")};m.addEventListener("pause",_),m.addEventListener("ended",_)}}),(S=document.getElementById("msgCollapseHd"))==null||S.addEventListener("click",()=>{Ye("messages"),Ge()}),_e("msgMemberMount",{options:e.members.map(m=>({value:m.name,label:m.display||m.name,group:m.group,count:m.count||0})),value:e.selectedMember,allowAll:!1,allLabel:"选择成员",unit:"条",onChange:m=>{e.selectedMember=m,e.selectedMonth="",e.selectedDate="",Y(),G(!0)}}),(j=document.getElementById("msgMonthSel"))==null||j.addEventListener("change",m=>{e.selectedMonth=m.target.value,e.selectedDate="",G(!0)}),(B=document.getElementById("msgCalBtn"))==null||B.addEventListener("click",()=>vt("messages")),(w=document.getElementById("msgCalClear"))==null||w.addEventListener("click",()=>{e.selectedDate="",G(!0)}),(z=document.getElementById("msgOrderBtn"))==null||z.addEventListener("click",()=>{e.msgOrder=e.msgOrder==="desc"?"asc":"desc",Y(),G(!0)}),t.querySelectorAll("[data-mtype]").forEach(m=>{m.addEventListener("click",()=>{e.msgType=m.getAttribute("data-mtype")||"",Y(),G(!0)})});const k=document.getElementById("msgSearchInput");if(k){let m=!1;if(k.addEventListener("compositionstart",()=>{m=!0}),k.addEventListener("compositionend",()=>{m=!1;const u=k.value;u!==e.msgQuery&&(e.msgQuery=u,clearTimeout(e._msgSearchTimer),e._msgSearchTimer=setTimeout(()=>{e._restoreFocusId="msgSearchInput",G(!0)},280))}),k.addEventListener("input",()=>{if(m)return;const u=k.value;e.msgQuery=u,clearTimeout(e._msgSearchTimer),e._msgSearchTimer=setTimeout(()=>{e._restoreFocusId="msgSearchInput",G(!0)},u.trim()?320:80)}),k.addEventListener("keydown",u=>{u.key==="Enter"&&(clearTimeout(e._msgSearchTimer),e.msgQuery=k.value,e._restoreFocusId="msgSearchInput",G(!0))}),e._restoreFocusId==="msgSearchInput"){e._restoreFocusId="",k.focus();try{k.setSelectionRange(k.value.length,k.value.length)}catch{}}}if((A=document.getElementById("msgMoreBtn"))==null||A.addEventListener("click",()=>{e.loadingMore||(e.msgPage+=1,G(!1))}),e.msgHasMore&&dt("msgMoreBtn",()=>{e.msgPage+=1,G(!1)}),t.querySelectorAll("[data-msg-img]").forEach(m=>{m.addEventListener("click",()=>{const u=e.messages[Number(m.getAttribute("data-msg-img"))];u&&oe([{url:u.media_url||u.url||u.file_url,member:u.member,caption:u.text,_allowSource:!1}],0)})}),e.jumpMsgId){const m=t.querySelector(`[data-msgid="${CSS.escape(String(e.jumpMsgId))}"]`);m&&setTimeout(()=>m.scrollIntoView({behavior:"smooth",block:"center"}),60),e.jumpMsgId=""}}async function F(t=!0){Z("blogs");const a=++e.blogReqVer,s=document.getElementById("appMain"),n=e.blogGroup==="all"?["nogizaka","sakurazaka","hinatazaka"]:[e.blogGroup],r=typeof t=="number"?Math.max(1,Math.floor(t)):1,c=t===!0||r===1,o=Ee();e.blogPage=r,e.blogs=[],ke("blogs"),c&&e.blogAuthorsCache[e.blogGroup]&&(e.blogAuthors=e.blogAuthorsCache[e.blogGroup]);try{const d=e.blogAuthor?`&author=${encodeURIComponent(e.blogAuthor)}`:"",l=e.blogQuery.trim()?`&q=${encodeURIComponent(e.blogQuery.trim())}`:"",i=e.blogDate?`&date=${encodeURIComponent(e.blogDate)}`:"",g=e.blogAuthor?(e.blogAuthors||e.blogAuthorsCache.all||[]).find(B=>B.name===e.blogAuthor&&B.group):null,h=e.blogGroup==="all"&&g?[g.group]:n,E=e.blogDate?50:h.length>1&&!e.blogAuthor?4:12,L=await Promise.all(h.map(B=>T(`/api/archive/blogs?group=${encodeURIComponent(B)}&page=${e.blogPage}&per_page=${E}${d}${l}${i}`,o?{signal:o}:void 0).catch(()=>({posts:[],total_pages:1,total:0}))));if(a!==e.blogReqVer)return;let k=[],S=1;L.forEach(B=>{(B.posts||B.blogs||B.items||[]).forEach(A=>k.push(A));const z=Math.max(1,Number(B.total_pages||1));z>S&&(S=z)}),e.blogDate&&(k=k.filter(B=>q(B.date||B.published_at||"").startsWith(e.blogDate))),k.sort((B,w)=>String(w.date||w.published_at||"").localeCompare(String(B.date||B.published_at||""))),e.blogs=k,e.blogTotalPages=e.blogDate?1:Math.max(e.blogPage,S),e.blogHasMore=!e.blogDate&&e.blogPage<e.blogTotalPages,Ze(),typeof t=="number"&&window.scrollTo({top:0,behavior:"smooth"});const j=e.blogGroup;e.blogAuthorsCache[j]||Promise.all(n.map(B=>T(`/api/archive/blog_authors?group=${encodeURIComponent(B)}`).then(w=>({g:B,authors:w.authors||[]})).catch(()=>({g:B,authors:[]})))).then(B=>{const w=[],z=new Set;B.forEach(({g:A,authors:m})=>{m.forEach(u=>{const $=typeof u=="string"?u:u.name||u.author||"";$&&!z.has($)&&(z.add($),w.push({name:$,group:typeof u=="object"&&(u.group||u.group_key)||A,total:typeof u=="object"&&(u.total||u.count)||0}))})}),e.blogAuthorsCache[j]=w,e.blogGroup===j&&e.section==="blogs"&&(e.blogAuthors=w,_e("blogAuthorMount",{options:w.map(A=>({value:A.name,label:A.name,group:A.group||"",count:A.total||0})),value:e.blogAuthor,allowAll:!0,allLabel:`全部作者 (${w.length})`,unit:"篇",onChange:A=>{e.blogAuthor=A,e.blogDate="",F(!0)}}))})}catch(d){if(d&&d.name==="AbortError"||a!==e.blogReqVer)return;s.innerHTML=`<div class="loading-box">加载博客失败：${p(d&&d.message?d.message:"网络错误")}</div>`}finally{e.loadingMore=!1}}function jt(){const t=Math.max(1,Number(e.blogTotalPages||1)),a=Math.max(1,Number(e.blogPage||1));if(e.blogDate||t<=1)return"";const s=[];if(t<=7)for(let n=1;n<=t;n++)s.push(n);else{s.push(1);const n=Math.max(2,a-1),r=Math.min(t-1,a+1);n>2&&s.push("...");for(let c=n;c<=r;c++)s.push(c);r<t-1&&s.push("..."),s.push(t)}return`
      <nav class="pager-bar" aria-label="博客分页导航">
        <button type="button" class="pager-btn" data-bpage="${a-1}" ${a<=1?"disabled":""}>‹ 上一页</button>
        ${s.map(n=>n==="..."?'<span class="pager-dots">…</span>':`<button type="button" class="pager-btn ${n===a?"active":""}" data-bpage="${n}">${n}</button>`).join("")}
        <button type="button" class="pager-btn" data-bpage="${a+1}" ${a>=t?"disabled":""}>下一页 ›</button>
        <form class="pager-jump" id="blogJumpForm">
          <span>跳至</span>
          <input type="number" class="pager-input" id="blogJumpInput" min="1" max="${t}" placeholder="${a}" aria-label="跳转页码" />
          <span>/ ${t} 页</span>
          <button type="submit" class="pager-btn">跳转</button>
        </form>
      </nav>
    `}function Ze(){var r,c,o,d;$e(e.blogGroup==="all"?"tri":e.blogGroup);const t=document.getElementById("appMain"),a=Oe("blogs"),s=[e.blogGroup==="all"?"全部团体":Q(e.blogGroup),e.blogAuthor||"全部作者",e.blogDate||"全部日期"].join(" · ");t.innerHTML=`
      <section class="filter-bar ${a?"is-collapsed-bar":""}">
        <div class="filter-collapse-hd" id="blogCollapseHd">
          <span class="filter-collapse-summary ${a?"is-summary":""}">${p(a?s:"博客筛选条件")}</span>
          <button type="button" class="filter-collapse-btn" id="blogCollapseBtn" aria-expanded="${!a}">${a?"筛选 ▾":"收起 ▴"}</button>
        </div>
        <div class="filter-body ${a?"is-collapsed":""}">
          <div class="filter-row filter-row-blog-primary">
            <div class="filter-chip-strip filter-chip-strip-4">
              ${[["all","全部团体"],["nogizaka","乃木坂46"],["sakurazaka","櫻坂46"],["hinatazaka","日向坂46"]].map(([l,i])=>`<button type="button" class="chip-btn ${e.blogGroup===l?"active":""}" data-bgroup="${l}">${i}</button>`).join("")}
            </div>
            <div class="filter-inline-pair">
              <div id="blogAuthorMount" class="gm-host gm-host-grow"></div>
              <button type="button" class="chip-btn filter-cal-btn ${e.blogDate?"active":""}" id="blogCalBtn">📅 ${e.blogDate||"博客月历"}</button>
              ${e.blogDate?'<button type="button" class="chip-btn filter-clear-btn" id="blogCalClear" aria-label="清除日期">✕</button>':""}
            </div>
          </div>
          <div class="filter-row">
            <input type="search" class="ctrl-input" id="blogSearchInput" value="${p(e.blogQuery)}" placeholder="检索博客标题或正文…" />
          </div>
        </div>
      </section>
      <div class="blog-list">
        ${e.blogs.length?e.blogs.map(l=>{const i=l.cover?He(ot(l.cover)):"",g=String(l.excerpt||l.preview||"").replace(/【图片\d+】/g,"").trim(),h=Number(l.image_count||(Array.isArray(l.images)?l.images.length:0)||0);return`
            <article class="blog-row-card ${i?"has-cover":""}" data-open-blog="${p(l.id)}">
              <div class="blog-row-meta">
                <span class="blog-meta-who">
                  <span class="gdot" style="background:${Pe(l.group||l.group_key)}"></span>
                  <span class="blog-meta-group">${p(Q(l.group||l.group_key))}</span>
                  <span class="blog-meta-sep" aria-hidden="true">·</span>
                  <strong class="blog-meta-author">${p(l.author||"")}</strong>
                </span>
                <span class="blog-meta-sep blog-meta-sep-mid" aria-hidden="true">·</span>
                <span class="blog-meta-tail">
                  <span class="blog-meta-date">${p(l.date||l.published_at||"")}</span>
                  ${l.has_translation||l.translated?'<span class="tag-trans">已翻译</span>':""}
                </span>
              </div>
              <div class="blog-row-main">
                ${l.title_zh&&l.title_zh!==l.title?`<div class="blog-row-title-jp">${te(l.title||"",e.blogQuery)}</div>`:""}
                <h3 class="blog-row-title">${te(l.title_zh&&l.title_zh!==l.title?l.title_zh:l.title||"无标题",e.blogQuery)}</h3>
                <div class="blog-row-excerpt">${te(g,e.blogQuery)}</div>
              </div>
              ${i?`<div class="blog-cover-wrap"><img class="blog-row-cover" src="${p(i)}" alt="" loading="lazy" />${h>0?`<span class="blog-img-badge" aria-label="含 ${h} 张图片"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="2" y="3" width="12" height="10" rx="2"/><circle cx="5.8" cy="6.5" r="1"/><path d="M2.5 11.5l3.2-3 2.5 2.2 2.2-1.8 3.1 2.6"/></svg>${h}</span>`:""}</div>`:""}
            </article>
          `}).join(""):'<div class="loading-box">暂无匹配博客</div>'}
      </div>
      ${jt()}
    `,(r=document.getElementById("blogCollapseHd"))==null||r.addEventListener("click",()=>{Ye("blogs"),Ze()}),t.querySelectorAll("[data-bgroup]").forEach(l=>{l.addEventListener("click",()=>{e.blogGroup=l.getAttribute("data-bgroup")||"all",e.blogAuthor="",e.blogDate="",Y(),F(!0)})}),_e("blogAuthorMount",{options:(e.blogAuthors||[]).map(l=>({value:l.name,label:l.name,group:l.group||"",count:l.total||0})),value:e.blogAuthor,allowAll:!0,allLabel:(e.blogAuthors||[]).length?`全部作者 (${e.blogAuthors.length})`:"全部作者",unit:"篇",onChange:l=>{e.blogAuthor=l,e.blogDate="",Y(),F(!0)}}),(c=document.getElementById("blogCalBtn"))==null||c.addEventListener("click",()=>vt("blogs")),(o=document.getElementById("blogCalClear"))==null||o.addEventListener("click",()=>{e.blogDate="",F(!0)});const n=document.getElementById("blogSearchInput");if(n){let l=!1;if(n.addEventListener("compositionstart",()=>{l=!0}),n.addEventListener("compositionend",()=>{l=!1;const i=n.value;i!==e.blogQuery&&(e.blogQuery=i,clearTimeout(e._blogSearchTimer),e._blogSearchTimer=setTimeout(()=>{e._restoreFocusId="blogSearchInput",F(!0)},280))}),n.addEventListener("input",()=>{if(l)return;const i=n.value;e.blogQuery=i,clearTimeout(e._blogSearchTimer),e._blogSearchTimer=setTimeout(()=>{e._restoreFocusId="blogSearchInput",F(!0)},i.trim()?320:80)}),n.addEventListener("keydown",i=>{i.key==="Enter"&&(clearTimeout(e._blogSearchTimer),e.blogQuery=n.value,e._restoreFocusId="blogSearchInput",F(!0))}),e._restoreFocusId==="blogSearchInput"){e._restoreFocusId="",n.focus();try{n.setSelectionRange(n.value.length,n.value.length)}catch{}}}t.querySelectorAll("[data-bpage]").forEach(l=>{l.addEventListener("click",()=>{const i=Number(l.getAttribute("data-bpage")||1);i>=1&&i<=(e.blogTotalPages||1)&&i!==e.blogPage&&F(i)})}),(d=document.getElementById("blogJumpForm"))==null||d.addEventListener("submit",l=>{var h;l.preventDefault();const i=Number.parseInt((((h=document.getElementById("blogJumpInput"))==null?void 0:h.value)||"").trim(),10);if(!Number.isFinite(i)||i<1)return;const g=Math.min(e.blogTotalPages||1,i);F(g)}),t.querySelectorAll("[data-open-blog]").forEach(l=>{l.addEventListener("click",()=>qe(l.getAttribute("data-open-blog")))})}function Xe(){const t=document.getElementById("bmBody"),a=document.getElementById("bmReadProgressFill");if(!t||!a)return;const s=Math.max(0,t.scrollHeight-t.clientHeight),n=s>0?Math.min(100,Math.max(0,t.scrollTop/s*100)):0;a.style.width=`${n.toFixed(1)}%`}async function qe(t){var c;if(!t)return;X(null,{force:!0});const a=document.getElementById("blogModal"),s=document.getElementById("bmBody"),n=document.getElementById("bmReadProgress"),r=document.getElementById("bmReadProgressFill");n&&n.setAttribute("data-group",""),r&&(r.style.width="0%"),s.scrollTop=0,a.classList.remove("hidden"),s.innerHTML='<div class="loading-box">正在加载博客正文…</div>';try{e.furiganaOn=!1,e.furiganaHtml="",e.furiganaTitleHtml="",e.furiganaBlocks=[],(c=document.getElementById("bmFuriganaBtn"))==null||c.classList.remove("active");const o=await T(`/api/archive/blogs?id=${encodeURIComponent(t)}`);e.activeBlog=o.post||o.blog||o,ue(),s.scrollTop=0,Xe()}catch{s.innerHTML='<div class="loading-box">加载博客失败</div>'}}function Pt(t){const a=[];for(const s of String(t||"").split(";")){const n=s.indexOf(":");if(n<=0)continue;const r=s.slice(0,n).trim().toLowerCase(),c=s.slice(n+1).trim();r==="color"&&/^(?:#[0-9a-f]{3,8}|rgba?\(\s*\d+(?:\.\d+)?\s*(?:,\s*\d+(?:\.\d+)?\s*){2,3}\)|[a-z]{3,20})$/i.test(c)?a.push(`color:${c}`):r==="text-align"&&/^(?:left|center|right)$/i.test(c)?a.push(`text-align:${c.toLowerCase()}`):r==="font-weight"&&/^(?:bold|normal|[1-9]00)$/i.test(c)&&a.push(`font-weight:${c.toLowerCase()}`)}return a.join(";")}function me(t){const s=/\.gif(?:[?#]|$)/i.test(t)?' class="blog-inline-emoji"':"";return`<img src="${p(t)}"${s} alt="" loading="lazy" />`}function Ht(t,a){const s=String(t||"");if(!s)return"";let n=s;!/<img\b/i.test(n)&&/【图片\d+】/.test(n)&&(n=n.replace(/【图片(\d+)】/g,(g,h)=>{const E=a.resolveSlot(Number(h)-1,"");return E?`<img src="${p(E)}" />`:""}));const c=/<(?:br|p|div)\b/i.test(n)?n:n.replace(/\r?\n/g,"<br>");if(typeof DOMParser>"u")return c.replace(/<(?!\/?(?:br|p|div|span|em|strong|b|i|u|ruby|rt|rp|img)\b)[^>]*>/gi,"");const o=new Set(["P","DIV","BR","HR","SPAN","FONT","B","STRONG","I","EM","U","CENTER","RUBY","RT","RP","A","IMG","BLOCKQUOTE","UL","OL","LI"]),d=new DOMParser().parseFromString(c,"text/html");let l=0;function i(g){if(g.nodeType===Node.TEXT_NODE)return p(g.nodeValue||"");if(g.nodeType!==Node.ELEMENT_NODE)return"";const h=g.tagName.toUpperCase();if(h==="SCRIPT"||h==="STYLE"||h==="NOSCRIPT")return"";if(h==="BR"||h==="HR")return`<${h.toLowerCase()}>`;if(h==="IMG"){const S=a.resolveSlot(l,g.getAttribute("src")||"");return l+=1,S?me(S):""}const E=Array.from(g.childNodes).map(i).join("");if(!o.has(h))return E;if(h==="A"){const S=!!g.querySelector("img"),j=(g.textContent||"").replace(/\s+/g,"");if(S&&!j)return E;const B=String(g.getAttribute("href")||"").trim();return/^https?:\/\//i.test(B)?`<a href="${p(B)}" target="_blank" rel="noopener noreferrer">${E}</a>`:E}if(h==="FONT"){const S=String(g.getAttribute("color")||"").trim();return`<span${/^(?:#[0-9a-f]{3,8}|[a-z]{3,20})$/i.test(S)?` style="color:${p(S)}"`:""}>${E}</span>`}const L=Pt(g.getAttribute("style")||""),k=L?` style="${p(L)}"`:"";return`<${h.toLowerCase()}${k}>${E}</${h.toLowerCase()}>`}return Array.from(d.body.childNodes).map(i).join("")}function ue(){var w,z,A;const t=e.activeBlog;if(!t)return;const a=document.getElementById("bmReadProgress");a&&a.setAttribute("data-group",V(t.group||t.group_key)),document.getElementById("bmMeta").textContent=`${Q(t.group||t.group_key)} · ${t.author||""} · ${q(t.date||t.published_at||"")}`;const s=String(t.title||"无标题").trim(),n=String(t.title_zh||"").trim(),r=!!(n&&n!==s),c=document.getElementById("bmTitleJp"),o=document.getElementById("bmTitle"),d=e.furiganaOn&&e.furiganaTitleHtml?e.furiganaTitleHtml.replace(/<(?!\/?(?:ruby|rt|rp)\b)[^>]*>/gi,""):"";r&&e.blogReadMode!=="ja"?(c&&(d?c.innerHTML=d:c.textContent=s,c.classList.toggle("hidden",e.blogReadMode==="zh")),o&&(o.textContent=n)):(c&&(c.textContent="",c.classList.add("hidden")),o&&(d?o.innerHTML=d:o.textContent=s));let l=t.resolved_images||t.images||[];if(!l.length&&t.image_paths_json)try{l=JSON.parse(t.image_paths_json)}catch{}if(!l.length&&t.images_json)try{l=JSON.parse(t.images_json)}catch{}const i=(Array.isArray(l)?l:[]).map(ot).filter(Boolean),g=t.body_html||t.body_text||t.content||"",h=t.translation||t.translated_content||"";let E=[];if(t.content_json)try{const m=typeof t.content_json=="string"?JSON.parse(t.content_json):t.content_json;Array.isArray(m)&&m.length&&(E=m)}catch{}const L=e.furiganaOn&&Array.isArray(e.furiganaBlocks)&&e.furiganaBlocks.length?e.furiganaBlocks:E,k=!!(String(h||"").trim()||E.some(m=>m&&m.type==="text"&&String(m.zh||"").trim())),S=k?e.blogReadMode:"ja";(w=document.getElementById("bmModeGroup"))==null||w.classList.toggle("hidden",!k),(z=document.getElementById("bmTranslateBtn"))==null||z.classList.toggle("hidden",k||!e.canTranslateBlog),(A=document.getElementById("bmDelTransBtn"))==null||A.classList.toggle("hidden",!k||!e.isAdmin),document.querySelectorAll("#bmModeGroup .seg-btn").forEach(m=>{m.classList.toggle("active",m.getAttribute("data-mode")===e.blogReadMode)});let j="";if(L.length&&S!=="ja"){const m=L.filter(_=>_&&_.type==="img").length,u=kt(t,i,m),$=[];let I=0;for(const _ of L){if(_&&_.type==="img"){const P=u.resolveSlot(I,_.src||"");I+=1,P&&$.push(me(P));continue}const H=String(_&&_.jp||""),O=e.furiganaOn?H.replace(/<(?!\/?(?:br|p|em|strong|b|i|ruby|rt|rp)\b)[^>]*>/gi,"").replace(/\r?\n/g,"<br>"):p(H).replace(/\r?\n/g,"<br>"),R=p(String(_&&_.zh||"").trim()).replace(/\r?\n/g,"<br>");S==="zh"?$.push(R?`<div>${R}</div>`:O?`<em>${O}</em>`:""):$.push(R?`<em>${O}</em><div>${R}</div>`:O?`<em>${O}</em>`:"")}for(const _ of u.getUnplacedImgs())$.push(me(_));j=$.filter(Boolean).join("")}else if(S==="ja"){const m=e.furiganaOn&&e.furiganaHtml?e.furiganaHtml:g,u=(m.match(/<img\b/gi)||[]).length,$=kt(t,i,u);j=Ht(m,$);const I=$.getUnplacedImgs().map(_=>me(_)).join("");j+=I}else{let u=(S==="zh"?(h||g).replace(/<em>[\s\S]*?<\/em>/gi,""):h||g).replace(/<(?!\/?(?:br|p|em|strong|b|i|ruby|rt|rp|img)\b)[^>]*>/gi,"").replace(/\r?\n/g,"<br>").replace(/(<\/em>)(?:\s*<br\s*\/?>)+/gi,"$1").replace(/(?:<br\s*\/?>\s*)+(<em\b)/gi,"$1").replace(/^(?:\s*<br\s*\/?>)+/i,"").replace(/(?:<br\s*\/?>\s*){3,}/gi,"<br><br>");const $=new Set;u=u.replace(/【图片(\d+)】/g,(_,H)=>{const O=Number(H)-1;return i[O]?($.add(O),me(i[O])):""});const I=/<img\b/i.test(u)?"":i.filter((_,H)=>!$.has(H)).map(_=>me(_)).join("");j=u+I}const B=document.getElementById("bmBody");B.innerHTML=j,B.querySelectorAll("img").forEach(m=>{m.addEventListener("error",()=>{m.style.display="none"}),m.addEventListener("load",()=>{const u=m.naturalWidth||0,$=m.naturalHeight||0;u>0&&$>0&&(Math.min(u,$)<=60||u<=64&&$<=64)&&m.classList.add("blog-inline-emoji")}),m.addEventListener("click",()=>{if(m.classList.contains("blog-inline-emoji"))return;const u=Array.from(B.querySelectorAll("img:not(.blog-inline-emoji)")).filter(_=>_.style.display!=="none"),$=Math.max(0,u.indexOf(m)),I=u.map(_=>({url:_.src,member:t.author,caption:t.title,_allowSource:!1}));oe(I,$)})})}async function ee(t=!0){Z("gallery");const a=++e.galleryReqVer,s=document.getElementById("appMain"),n=t?Ee():void 0;t?(e.galleryPage=1,e.galleryItems=[],ke("gallery")):e.loadingMore=!0;try{const r=new URLSearchParams({source:e.gallerySource,page:String(e.galleryPage),per_page:"18",order:e.galleryOrder});e.galleryMember&&r.set("member",e.galleryMember),e.galleryYear&&r.set("year",e.galleryYear);const c=t?ut():null,[o]=await Promise.all([T(`/api/archive/gallery?${r.toString()}`,n?{signal:n}:void 0),c?c.catch(()=>null):Promise.resolve(null)]);if(a!==e.galleryReqVer)return;const d=(o.photos||o.items||[]).map(i=>{const g=i.url||i.thumb_url||i.thumb||"",h=i.member_dir||i.member||i.author||"";return{id:i.id!=null?String(i.id):"",blog_id:i.blog_id!=null?String(i.blog_id):"",source:i.source||(i.blog_id?"blog":"message"),group:i.group||i.group_key||"",url:g,thumb:i.thumb_url||i.thumb||He(g),member:ge(i.member_name||i.member_display||h),member_dir:h,published_at:q(i.published_at||i.date||""),caption:i.caption||i.title||i.text||"",w:Number(i.w||i.width||0),h:Number(i.h||i.height||0)}}),l=t?0:e.galleryItems.length;e.galleryItems=t?d:e.galleryItems.concat(d),e.galleryHasMore=!!o.has_more,t?Se():Ot(d,l)}catch(r){if(r&&r.name==="AbortError"||a!==e.galleryReqVer)return;s.innerHTML=`<div class="loading-box">加载相册失败：${p(r&&r.message?r.message:"网络错误")}</div>`}finally{e.loadingMore=!1}}let mt=0;function ut(){const t=++mt,a=!e.galleryMembers.length,s=e.gallerySource,n=e.galleryMember;return Promise.all([a?T("/api/archive/gallery_members").catch(()=>null):Promise.resolve(null),T(`/api/archive/gallery_years?source=${encodeURIComponent(s)}${n?`&member=${encodeURIComponent(n)}`:""}`).catch(()=>null)]).then(([r,c])=>{r&&Array.isArray(r.members)&&r.members.length&&(e.galleryMembers=r.members),t===mt&&c&&Array.isArray(c.years)&&(e.galleryYears=c.years),e.section==="gallery"&&ht()})}function pt(t){return(t.w&&t.h?Math.min(2.4,Math.max(.45,t.h/t.w)):1.25)+.22}function Ue(t,a,s){const n=t.source==="blog"||!!t.blog_id,r=`<span class="photo-src-tag ${n?"blog":"msg"}">${n?"博客":"Message"}</span>`,c=a<8?'loading="eager"':'loading="lazy"',o=a<4?' fetchpriority="high"':"";if(s){const d=t.w&&t.h?` style="aspect-ratio:${t.w}/${t.h};"`:"";return`
        <article class="masonry-card" data-gidx="${a}">
          <img src="${p(t.thumb||t.url)}" alt="" ${c}${o} decoding="async"${d} />
          <div class="photo-meta">
            <div class="photo-meta-top">
              <span class="photo-author-wrap">
                <span class="photo-author">${p(t.member)}</span>
                ${r}
              </span>
              <span class="photo-src">${p((t.published_at||"").slice(0,10))}</span>
            </div>
          </div>
        </article>
      `}return`
      <article class="photo-card" data-gidx="${a}">
        <div class="photo-thumb-wrap">
          <img src="${p(t.thumb||t.url)}" alt="" ${c}${o} decoding="async" />
          <span class="photo-zoom">⤢</span>
        </div>
        <div class="photo-meta">
          <div class="photo-meta-top">
            <span class="photo-author-wrap">
              <span class="photo-author">${p(t.member)}</span>
              ${r}
            </span>
            <span class="photo-src">${p((t.published_at||"").slice(0,10))}</span>
          </div>
        </div>
      </article>
    `}function ht(){_e("galMemberMount",{options:(e.galleryMembers||[]).map(a=>({value:a.name,label:ge(a.display||a.name),group:a.group||"",count:a.total_photos||a.count||0})),value:e.galleryMember,allowAll:!0,allLabel:(e.galleryMembers||[]).length?`全部成员 (${e.galleryMembers.length})`:"全部成员",unit:"张",onChange:a=>{e.galleryMember=a,e.galleryYear="",Y(),ee(!0)}});const t=document.getElementById("galYearsRow");if(t){const a=(e.galleryYears||[]).slice(0,12).map(s=>{const n=String(typeof s=="object"?s.year:s),r=typeof s=="object"&&s.count?` (${s.count})`:"";return`<button type="button" class="chip-btn ${e.galleryYear===n?"active":""}" data-gyear="${p(n)}">${p(n)}${r}</button>`}).join("");t.innerHTML=a,t.style.display=a?"":"none",t.querySelectorAll("[data-gyear]").forEach(s=>{s.addEventListener("click",()=>{const n=s.getAttribute("data-gyear")||"";e.galleryYear=e.galleryYear===n?"":n,ee(!0)})})}}function Ot(t,a){const s=document.getElementById("galGrid");if(!s||!t.length){const c=document.getElementById("galMoreWrap");c&&!e.galleryHasMore&&c.remove();return}if(e.galleryLayout==="masonry"){const c=Array.from(s.querySelectorAll(".masonry-col"));if(!c.length){Se();return}const o=Math.max(120,c[0].clientWidth||220),d=c.map(l=>(l.offsetHeight||0)/o);t.forEach((l,i)=>{const g=a+i;let h=0;for(let S=1;S<c.length;S++)d[S]<d[h]&&(h=S);const E=c[h],L=document.createElement("div");L.innerHTML=Ue(l,g,!0).trim();const k=L.firstElementChild;k&&(k.addEventListener("click",()=>oe(e.galleryItems,g)),E.appendChild(k)),d[h]+=pt(l)})}else{const c=document.createDocumentFragment();t.forEach((o,d)=>{const l=a+d,i=document.createElement("div");i.innerHTML=Ue(o,l,!1).trim();const g=i.firstElementChild;g&&(g.addEventListener("click",()=>oe(e.galleryItems,l)),c.appendChild(g))}),s.appendChild(c)}const r=document.getElementById("galMoreWrap");e.galleryHasMore||(U&&(U.disconnect(),U=null),r&&r.remove())}function Se(){var d,l,i;const t=(e.galleryMembers||[]).find(g=>typeof g=="object"?g.name===e.galleryMember||g.display===e.galleryMember:!1);$e(t&&t.group?t.group:"tri");const a=document.getElementById("appMain"),s=(e.galleryYears||[]).slice(0,12).map(g=>{const h=String(typeof g=="object"?g.year:g),E=typeof g=="object"&&g.count?` (${g.count})`:"";return`<button type="button" class="chip-btn ${e.galleryYear===h?"active":""}" data-gyear="${p(h)}">${p(h)}${E}</button>`}).join(""),n=window.innerWidth>=1024?4:window.innerWidth>=640?3:2;let r='<div class="loading-box">暂无匹配写真</div>';if(e.galleryItems.length)if(e.galleryLayout==="masonry"){const g=Array.from({length:n},()=>[]),h=Array.from({length:n},()=>0);e.galleryItems.forEach((E,L)=>{let k=0;for(let S=1;S<n;S++)h[S]<h[k]&&(k=S);g[k].push({p:E,idx:L}),h[k]+=pt(E)}),r=`
          <div class="masonry-wrap" id="galGrid">
            ${g.map(E=>`
              <div class="masonry-col">
                ${E.map(({p:L,idx:k})=>Ue(L,k,!0)).join("")}
              </div>
            `).join("")}
          </div>
        `}else r=`
          <div class="gallery-grid" id="galGrid">
            ${e.galleryItems.map((g,h)=>Ue(g,h,!1)).join("")}
          </div>
        `;const c=Oe("gallery"),o=[e.gallerySource==="all"?"全部图片":e.gallerySource==="blog"?"博客配图":"消息配图",e.galleryMember?ge(e.galleryMember):"全部成员",e.galleryYear||"全部年份"].join(" · ");a.innerHTML=`
      <section class="filter-bar ${c?"is-collapsed-bar":""}">
        <div class="filter-collapse-hd" id="galCollapseHd">
          <span class="filter-collapse-summary ${c?"is-summary":""}">${p(c?o:"相册筛选条件")}</span>
          <button type="button" class="filter-collapse-btn" id="galCollapseBtn" aria-expanded="${!c}">${c?"筛选 ▾":"收起 ▴"}</button>
        </div>
        <div class="filter-body ${c?"is-collapsed":""}">
          <div class="filter-row filter-row-gal-primary">
            <div class="filter-chip-strip filter-chip-strip-3">
              ${[["all","全部图片"],["message","消息配图"],["blog","博客配图"]].map(([g,h])=>`<button type="button" class="chip-btn ${e.gallerySource===g?"active":""}" data-gsrc="${g}">${h}</button>`).join("")}
            </div>
            <div id="galMemberMount" class="gm-host gm-host-full"></div>
          </div>
          <div class="filter-row filter-row-gal-tools">
            <button type="button" class="chip-btn filter-order-btn" id="galOrderBtn">${e.galleryOrder==="desc"?"↓ 最新优先":"↑ 最早优先"}</button>
            <button type="button" class="chip-btn ${e.galleryLayout==="masonry"?"active":""}" data-glayout="masonry">瀑布流</button>
            <button type="button" class="chip-btn ${e.galleryLayout==="grid"?"active":""}" data-glayout="grid">网格</button>
          </div>
          <div class="filter-row filter-years-row" id="galYearsRow" style="width:100%;${s?"":"display:none;"}">${s}</div>
        </div>
      </section>
      ${r}
      ${e.galleryHasMore?'<div class="load-more-wrap" id="galMoreWrap"><button type="button" class="btn-primary" id="galMoreBtn">加载更多写真</button></div>':""}
    `,(d=document.getElementById("galCollapseHd"))==null||d.addEventListener("click",()=>{Ye("gallery"),Se()}),a.querySelectorAll("[data-gsrc]").forEach(g=>{g.addEventListener("click",()=>{e.gallerySource=g.getAttribute("data-gsrc")||"all",e.galleryYear="",Y(),ee(!0)})}),ht(),(l=document.getElementById("galOrderBtn"))==null||l.addEventListener("click",()=>{e.galleryOrder=e.galleryOrder==="desc"?"asc":"desc",Y(),ee(!0)}),a.querySelectorAll("[data-glayout]").forEach(g=>{g.addEventListener("click",()=>{e.galleryLayout=g.getAttribute("data-glayout")||"masonry",Y(),Se()})}),(i=document.getElementById("galMoreBtn"))==null||i.addEventListener("click",()=>{e.loadingMore||(e.galleryPage+=1,ee(!1))}),e.galleryHasMore&&dt("galMoreBtn",()=>{e.galleryPage+=1,ee(!1)}),a.querySelectorAll("[data-gidx]").forEach(g=>{g.addEventListener("click",()=>oe(e.galleryItems,Number(g.getAttribute("data-gidx")||0)))})}async function et(t=!1){Z("letters"),ke("letters");const a=Ee();if(!e.lettersMembersLoaded||!e.members.length){const o=await T("/api/archive/members").catch(()=>null);o&&Array.isArray(o.members)&&o.members.length&&(e.members=o.members.map(de),e.lettersMembersLoaded=!0)}const s=e.members.find(o=>o.name===e.letterMember);if(!e.letterMember||t&&(!s||!(s.letters_total>0))){const o=e.members.find(d=>(d.letters_total||0)>0);e.letterMember=o?o.name:e.letterMember||e.selectedMember||(e.members[0]?e.members[0].name:"")}const n=e.letterMember||e.selectedMember,r=n?`/api/archive/letters?member=${encodeURIComponent(n)}`:"/api/archive/letters",c=await T(r,a?{signal:a}:void 0).catch(()=>({letters:[]}));if(e.letters=c.letters||[],n){const o=e.members.find(d=>d.name===n);o&&e.letters.length>(o.letters_total||0)&&(o.letters_total=e.letters.length)}ft()}function bt(t,a){try{if(document.getElementById(t))return;const s=document.createElement("link");s.id=t,s.rel="stylesheet",s.href=a,document.head.appendChild(s)}catch{}}function ft(){var c;$e("tri"),bt("sakamichi-letter-fonts","https://fontsapi.zeoseven.com/292/main/result.css");const t=document.getElementById("appMain"),a=e.letterMember||e.selectedMember,s=e.members.find(o=>o.name===a),n=`${s?s.display:a||"选择成员"} (${e.letters.length})`,r=e.letters.map(o=>{const d=o.media_url||o.file_url||o.url||o.thumbnail_url||Array.isArray(o.images)&&o.images[0]||"";return d?{url:d,thumb:o.thumbnail_url||d,member:String(o.member_name||o.member||a).replace(/_/g," "),caption:q(o.created_at||o.published_at||o.updated_at||o.date||""),_allowSource:!1,_id:o.id}:null}).filter(Boolean);t.innerHTML=`
      <section class="filter-bar filter-bar-letters">
        <div class="filter-row filter-inline-pair">
          <div id="letMemberMount" class="gm-host gm-host-grow"></div>
          <button type="button" class="btn-primary let-sync-btn" id="letSyncBtn">同步信件</button>
        </div>
        <span class="letter-count-info">共 ${e.letters.length} 封信件</span>
      </section>
      ${e.letters.length?`<div class="letter-grid">
        ${e.letters.map((o,d)=>{const l=o.media_url||o.file_url||o.url||o.thumbnail_url||Array.isArray(o.images)&&o.images[0]||"",i=q(o.created_at||o.published_at||o.updated_at||o.date||""),g=i?i.replace(/-/g,"/"):"",h=String(o.text||o.body||"").trim(),E=h.replace(/\s+/g,"").length,k=[o.id?`#${o.id}`:"",E?`${E}字`:""].filter(Boolean).join(" · "),S=!!o.is_favorite;return`
          <article class="letter-card">
            ${l?`
              <div class="letter-img-wrap" data-limg="${d}">
                <img src="${p(l)}" alt="" loading="lazy" decoding="async" />
                <span class="letter-zoom-pill"><span class="letter-zoom-dot"></span>查看大图</span>
              </div>
            `:""}
            <div class="letter-card-body">
              <div class="letter-meta">
                <span class="letter-time">${g?`📅 ${p(g)}`:""}</span>
                <div class="letter-meta-right">
                  <button type="button" class="letter-fav-btn ${S?"active":""}" data-lfav="${d}" title="${S?"取消收藏":"收藏信件"}" aria-label="${S?"取消收藏":"收藏信件"}">${S?"★":"☆"}</button>
                  ${k?`<span class="letter-stat-pill">${p(k)}</span>`:""}
                </div>
              </div>
              ${h?`<div class="letter-text-box">${p(h)}</div>`:""}
            </div>
          </article>
        `}).join("")}
      </div>`:'<div class="loading-box">暂无归档信件</div>'}
    `,_e("letMemberMount",{options:e.members.map(o=>({value:o.name,label:o.display||o.name,group:o.group,count:o.letters_total||0})),value:a,allowAll:!1,allLabel:"选择成员",unit:"封",triggerText:n,onChange:o=>{e.letterMember=o,Y(),et(!1)}}),(c=document.getElementById("letSyncBtn"))==null||c.addEventListener("click",async o=>{const d=o.target;d.disabled=!0,d.textContent="同步中…";try{await T(`/api/archive/letters_sync?member=${encodeURIComponent(a)}`,{method:"POST"}),e.lettersMembersLoaded=!1,showToast("信件同步完成","ok"),await et(!1)}catch(l){showToast(`信件同步失败：${l.message||l}`,"err")}finally{d.disabled=!1,d.textContent="同步信件"}}),t.querySelectorAll("[data-limg]").forEach(o=>{o.addEventListener("click",()=>{const d=e.letters[Number(o.getAttribute("data-limg"))];if(!d)return;const l=r.findIndex(i=>i._id===d.id);oe(r,l>=0?l:0)})}),t.querySelectorAll("[data-lfav]").forEach(o=>{o.addEventListener("click",async()=>{const d=Number(o.getAttribute("data-lfav")),l=e.letters[d];if(!l)return;const i=!!l.is_favorite,g=!i;l.is_favorite=g,o.classList.toggle("active",g),o.textContent=g?"★":"☆",o.title=g?"取消收藏":"收藏信件";try{await T("/api/archive/letters/favorite",{method:"POST",body:JSON.stringify({id:l.id,member:l.member_name||l.member||a||"",is_favorite:g})})}catch(h){l.is_favorite=i,o.classList.toggle("active",i),o.textContent=i?"★":"☆",showToast(`收藏更新失败：${h.message||h}`,"err")}})})}function yt(){const t=document.getElementById("calYearSelect"),a=document.getElementById("calMonthSelect"),s=Math.max(new Date().getFullYear(),e.calYear||2026),n=2011;if(t){if(!t.options.length){let c="";for(let o=s;o>=n;o--)c+=`<option value="${o}">${o} 年</option>`;t.innerHTML=c}t.value=String(e.calYear)}if(a){if(!a.options.length){let c="";for(let o=1;o<=12;o++)c+=`<option value="${o}">${o} 月</option>`;a.innerHTML=c}a.value=String(e.calMonth)}const r=document.getElementById("calClearDate");if(r){const c=!!(e.calMode==="messages"?e.selectedDate:e.blogDate);r.classList.toggle("hidden",!c)}}async function vt(t){if(e.calMode=t,t==="messages"&&e.selectedMonth&&e.selectedMonth.includes("-")){const[a,s]=e.selectedMonth.split("-");e.calYear=Number(a),e.calMonth=Number(s)}else if(t==="blogs"&&e.blogDate&&e.blogDate.includes("-")){const[a,s]=e.blogDate.split("-");e.calYear=Number(a),e.calMonth=Number(s)}else if(t==="blogs"&&e.blogs&&e.blogs.length){const s=q(e.blogs[0].date||e.blogs[0].published_at||"").match(/^(\d{4})-(\d{2})/);if(s)e.calYear=Number(s[1]),e.calMonth=Number(s[2]);else{const n=new Date;e.calYear=n.getFullYear(),e.calMonth=n.getMonth()+1}}else{const a=new Date;e.calYear=a.getFullYear(),e.calMonth=a.getMonth()+1}yt(),document.getElementById("calModal").classList.remove("hidden"),await Be()}async function Be(){yt();const t=document.getElementById("calTitle");if(t){const l=e.calMode==="messages"?ge(e.selectedMember)||"当前成员":e.blogAuthor||(e.blogGroup==="all"?"全部团体":Q(e.blogGroup));t.textContent=`${l} · ${e.calYear}年${e.calMonth}月`}const a=document.getElementById("calGrid");a.innerHTML='<div style="grid-column:1/-1;text-align:center;padding:24px;color:var(--muted);font-size:12px;">加载月历中…</div>';let s={};if(e.calMode==="messages"&&e.selectedMember)s=(await T(`/api/archive/calendar?member=${encodeURIComponent(e.selectedMember)}&year=${e.calYear}&month=${e.calMonth}`).catch(()=>({days:{}}))).days||{};else if(e.calMode==="blogs"){const l=e.blogGroup==="all"?["nogizaka","sakurazaka","hinatazaka"]:[e.blogGroup],i=e.blogAuthor?`&author=${encodeURIComponent(e.blogAuthor)}`:"",g=e.blogQuery.trim()?`&q=${encodeURIComponent(e.blogQuery.trim())}`:"";(await Promise.all(l.map(E=>T(`/api/archive/blog_calendar?group=${encodeURIComponent(E)}&year=${e.calYear}&month=${e.calMonth}${i}${g}`).catch(()=>({days:{}}))))).forEach(E=>{Object.entries(E.days||{}).forEach(([L,k])=>{s[L]=(s[L]||0)+Number(k||0)})})}e.calDays=s;const n=new Date(e.calYear,e.calMonth-1,1).getDay(),r=new Date(e.calYear,e.calMonth,0).getDate(),c=e.calMode==="messages"?e.selectedDate:e.blogDate,o=e.calMode==="messages"?"条":"篇";let d="";for(let l=0;l<n;l++)d+="<div></div>";for(let l=1;l<=r;l++){const i=`${e.calYear}-${String(e.calMonth).padStart(2,"0")}-${String(l).padStart(2,"0")}`,g=s[i]||s[String(l)]||0,h=c===i;d+=`<button type="button" class="cal-day ${g>0?"has-data":""} ${h?"selected":""}" data-cday="${i}" ${g>0?"":"disabled"}><span>${l}</span>${g>0?`<span class="cal-cnt">${g}${o}</span>`:""}</button>`}a.innerHTML=d,a.querySelectorAll(".cal-day.has-data").forEach(l=>{l.addEventListener("click",()=>{const i=l.getAttribute("data-cday")||"";document.getElementById("calModal").classList.add("hidden"),e.calMode==="messages"?(e.selectedMonth=i.slice(0,7),e.selectedDate=i,G(!0)):(e.blogDate=i,F(!0))})})}function tt(t){const a=String(t||"").trim();if(!a)return[];const s=a.split(/\s+/).filter(Boolean),n=[];return s.length>1&&n.push(a),s.forEach(r=>{n.includes(r)||n.push(r)}),n.sort((r,c)=>c.length-r.length)}function te(t,a){const s=String(t??""),n=tt(a);if(!n.length||!s)return p(s);const r=n.map(o=>o.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")),c=new RegExp(`(${r.join("|")})`,"gi");return s.split(c).map((o,d)=>d%2===1?`<mark class="hl-mark">${p(o)}</mark>`:p(o)).join("")}function Fe(t,a,s=68){const n=String(t||"").replace(/【图片\d+】/g," ").replace(/\s+/g," ").trim();if(!n)return"";const r=tt(a);if(!r.length)return n.length>s*2?n.slice(0,s*2)+"…":n;const c=n.toLowerCase();let o=-1,d=0;for(const g of r){const h=c.indexOf(g.toLowerCase());if(h!==-1){o=h,d=g.length;break}}if(o===-1)return n.length>s*2?n.slice(0,s*2)+"…":n;const l=Math.max(0,o-s),i=Math.min(n.length,o+d+s);return(l>0?"…":"")+n.slice(l,i)+(i<n.length?"…":"")}const y={q:"",tab:"all",blogs:[],blogTotal:0,blogPages:{nogizaka:1,sakurazaka:1,hinatazaka:1},blogHasMore:{nogizaka:!1,sakurazaka:!1,hinatazaka:!1},msgs:[],msgTotal:0,msgMemberStates:[],loadingMoreBlogs:!1,loadingMoreMsgs:!1};function Rt(t,a){const s=String(t.translation||t.translated_text||"").trim(),n=String(t.text||"").trim(),r=tt(a).map(o=>o.toLowerCase()),c=o=>r.some(d=>o.toLowerCase().includes(d));return s&&c(s)?Fe(s,a,72):n&&c(n)?Fe(n,a,72):Fe(s||n,a,72)}function pe(){var d,l;const t=document.getElementById("globalSearchResults");if(!t)return;const a=y.q,s=y.blogTotal+y.msgTotal;if(!y.blogs.length&&!y.msgs.length){t.innerHTML='<div class="loading-box" style="padding:28px;">未找到相关消息或博客</div>';return}const n=Object.values(y.blogHasMore).some(Boolean),r=y.msgMemberStates.some(i=>i.hasMore),c=y.tab==="all"||y.tab==="blogs",o=y.tab==="all"||y.tab==="messages";t.innerHTML=`
      <div class="gs-tabs">
        <button type="button" class="gs-tab ${y.tab==="all"?"active":""}" data-gs-tab="all">全部 (${s})</button>
        <button type="button" class="gs-tab ${y.tab==="blogs"?"active":""}" data-gs-tab="blogs">官方博客 (${y.blogTotal})</button>
        <button type="button" class="gs-tab ${y.tab==="messages"?"active":""}" data-gs-tab="messages">成员消息 (${y.msgTotal})</button>
      </div>
      ${c&&y.blogs.length?`
        <div class="gs-sec-head">官方博客 · 已显示 ${y.blogs.length} / ${y.blogTotal}</div>
        ${y.blogs.map(i=>{const g=String(i.title||"无标题").trim(),h=String(i.title_zh||"").trim(),E=!!(h&&h!==g),L=Fe(i.excerpt||"",a,72);return`
            <div class="feed-row" data-gs-blog="${p(i.id)}">
              ${E?`<div class="blog-row-title-jp">${te(g,a)}</div>`:""}
              <div class="feed-top">
                <span class="feed-author">${te(E?h:g,a)}</span>
                <span class="feed-time">${p(q(i.date||"").slice(0,10))}</span>
              </div>
              <div class="gs-meta">${p(Q(i.group||i.group_key))} · ${p(i.author||"")}</div>
              ${L?`<div class="gs-snippet">${te(L,a)}</div>`:""}
            </div>
          `}).join("")}
        ${n?`<div class="gs-more-wrap"><button type="button" class="gs-more-btn" id="gsMoreBlogs">${y.loadingMoreBlogs?"加载中…":`加载更多博客 (剩余 ${Math.max(0,y.blogTotal-y.blogs.length)} 篇)`}</button></div>`:""}
      `:""}
      ${o&&y.msgs.length?`
        <div class="gs-sec-head" style="margin-top:14px;">成员消息 · 已显示 ${y.msgs.length} / ${y.msgTotal}</div>
        ${y.msgs.map((i,g)=>{const h=Rt(i,a);return`
            <div class="feed-row" data-gs-midx="${g}">
              <div class="feed-top">
                <span class="feed-author">${p(ge(i._memberDisplay||i.member_display||i.member||""))} <span style="color:var(--muted);font-weight:400">${p(Q(i._group||i.group))}</span></span>
                <span class="feed-time">${p(q(i.published_at||i.time||"").slice(0,16))}</span>
              </div>
              <div class="gs-snippet">${te(h,a)}</div>
            </div>
          `}).join("")}
        ${r?`<div class="gs-more-wrap"><button type="button" class="gs-more-btn" id="gsMoreMsgs">${y.loadingMoreMsgs?"加载中…":`加载更多消息 (剩余 ${Math.max(0,y.msgTotal-y.msgs.length)} 条)`}</button></div>`:""}
      `:""}
    `,t.querySelectorAll("[data-gs-tab]").forEach(i=>{i.addEventListener("click",()=>{y.tab=i.getAttribute("data-gs-tab")||"all",pe()})}),(d=document.getElementById("gsMoreBlogs"))==null||d.addEventListener("click",Dt),(l=document.getElementById("gsMoreMsgs"))==null||l.addEventListener("click",Nt),t.querySelectorAll("[data-gs-blog]").forEach(i=>{i.addEventListener("click",()=>{document.getElementById("searchModal").classList.add("hidden"),qe(i.getAttribute("data-gs-blog"))})}),t.querySelectorAll("[data-gs-midx]").forEach(i=>{i.addEventListener("click",()=>{const g=y.msgs[Number(i.getAttribute("data-gs-midx"))];if(document.getElementById("searchModal").classList.add("hidden"),!g)return;const h=q(g.published_at||g.time||"");e.selectedMember=g._member||g.member||e.selectedMember,e.selectedMonth=h.length>=7?h.slice(0,7):"",e.selectedDate=h.length>=10?h.slice(0,10):"",e.msgType="",e.msgQuery="",e.jumpMsgId=String(g.id||""),G(!0)})})}async function Dt(){if(y.loadingMoreBlogs)return;const t=["nogizaka","sakurazaka","hinatazaka"].filter(n=>y.blogHasMore[n]);if(!t.length)return;y.loadingMoreBlogs=!0,pe();const a=await Promise.all(t.map(n=>{const r=(y.blogPages[n]||1)+1;return T(`/api/archive/blogs?group=${n}&page=${r}&per_page=25&q=${encodeURIComponent(y.q)}`).then(c=>({g:n,nextPage:r,r:c})).catch(()=>({g:n,nextPage:r,r:{posts:[],total_pages:1}}))})),s=new Set(y.blogs.map(n=>String(n.id)));a.forEach(({g:n,nextPage:r,r:c})=>{y.blogPages[n]=r,y.blogHasMore[n]=r<Number(c.total_pages||1),(c.posts||[]).forEach(o=>{s.has(String(o.id))||(s.add(String(o.id)),y.blogs.push(o))})}),y.blogs.sort((n,r)=>String(r.date||"").localeCompare(String(n.date||""))),y.loadingMoreBlogs=!1,pe()}async function Nt(){if(y.loadingMoreMsgs)return;const t=y.msgMemberStates.filter(n=>n.hasMore);if(!t.length)return;y.loadingMoreMsgs=!0,pe();const a=await Promise.all(t.map(n=>{const r=n.page+1;return T(`/api/archive/search?member=${encodeURIComponent(n.member.name)}&q=${encodeURIComponent(y.q)}&page=${r}&per_page=25`).then(c=>({ms:n,nextPage:r,r:c})).catch(()=>({ms:n,nextPage:r,r:{messages:[],total_pages:1}}))})),s=new Set(y.msgs.map(n=>`${n._member}:${n.id}`));a.forEach(({ms:n,nextPage:r,r:c})=>{n.page=r,n.hasMore=r<Number(c.total_pages||1),(c.messages||c.results||[]).forEach(o=>{const d=`${n.member.name}:${o.id}`;s.has(d)||(s.add(d),y.msgs.push(Object.assign({},o,{_member:n.member.name,_memberDisplay:n.member.display||n.member.name,_group:n.member.group||""})))})}),y.msgs.sort((n,r)=>String(r.published_at||r.time||"").localeCompare(String(n.published_at||n.time||""))),y.loadingMoreMsgs=!1,pe()}async function $t(){const t=document.getElementById("globalSearchInput"),a=document.getElementById("globalSearchResults"),s=(t.value||"").trim();if(!s)return;if(y.q=s,y.tab="all",y.blogs=[],y.blogTotal=0,y.blogPages={nogizaka:1,sakurazaka:1,hinatazaka:1},y.blogHasMore={nogizaka:!1,sakurazaka:!1,hinatazaka:!1},y.msgs=[],y.msgTotal=0,y.msgMemberStates=[],y.loadingMoreBlogs=!1,y.loadingMoreMsgs=!1,a.innerHTML='<div class="loading-box" style="padding:28px;">正在全站检索消息与官方博客…</div>',!e.members.length){const d=await T("/api/archive/members").catch(()=>({members:[]}));e.members=(d.members||[]).map(de)}const n=e.members.filter(d=>(d.count||0)>0),r=n.length?n:e.members,[c,o]=await Promise.all([Promise.all(["nogizaka","sakurazaka","hinatazaka"].map(d=>T(`/api/archive/blogs?group=${d}&page=1&per_page=25&q=${encodeURIComponent(s)}`).then(l=>({g:d,r:l})).catch(()=>({g:d,r:{posts:[],total:0,total_pages:1}})))),Promise.all(r.map(d=>T(`/api/archive/search?member=${encodeURIComponent(d.name)}&q=${encodeURIComponent(s)}&page=1&per_page=20`).then(l=>({m:d,r:l})).catch(()=>({m:d,r:{messages:[],total:0,total_pages:1}}))))]);y.q===s&&(c.forEach(({g:d,r:l})=>{y.blogTotal+=Number(l.total||(l.posts||[]).length||0),y.blogHasMore[d]=1<Number(l.total_pages||1),(l.posts||[]).forEach(i=>y.blogs.push(i))}),y.blogs.sort((d,l)=>String(l.date||"").localeCompare(String(d.date||""))),o.forEach(({m:d,r:l})=>{const i=l.messages||l.results||[],g=Number(l.total||i.length||0);y.msgTotal+=g,g>0&&y.msgMemberStates.push({member:d,page:1,hasMore:1<Number(l.total_pages||1)}),i.forEach(h=>{y.msgs.push(Object.assign({},h,{_member:d.name,_memberDisplay:d.display||d.name,_group:d.group||""}))})}),y.msgs.sort((d,l)=>String(l.published_at||l.time||"").localeCompare(String(d.published_at||d.time||""))),pe())}let at=0;function Mt(t){if(!t)return"";if(t.blog_id)return String(t.blog_id);if(t.source==="blog"&&t.id){const a=String(t.id).match(/^blog_(\d+)/i);if(a)return a[1];if(/^\d+$/.test(String(t.id)))return String(t.id)}return""}function oe(t,a){!t||!t.length||(X(null,{force:!0}),e.lbItems=t,e.lbIndex=Math.max(0,Math.min(a,t.length-1)),st(),document.getElementById("lightbox").classList.remove("hidden"))}function st(){var i;const t=e.lbItems[e.lbIndex];if(!t)return;const a=++at,s=document.getElementById("lbImg"),n=document.getElementById("lbHdBadge"),r=t.url||t.thumb||"",c=t.thumb||"";if(c&&r&&c!==r){s.src=c,n==null||n.classList.remove("hidden");const g=new Image;try{g.fetchPriority="high"}catch{}g.decoding="async",g.onload=()=>{a===at&&(s.src=r,n==null||n.classList.add("hidden"))},g.onerror=()=>{a===at&&(n==null||n.classList.add("hidden"))},g.src=r}else{try{s.fetchPriority="high"}catch{}s.src=r,n==null||n.classList.add("hidden")}const o=document.getElementById("lbCount");o&&(e.lbItems.length>1?(o.textContent=`${e.lbIndex+1} / ${e.lbItems.length}`,o.classList.remove("hidden")):(o.textContent="",o.classList.add("hidden")));const d=[t.member||t.author||"",t.caption||t.title||""].filter(Boolean).join(" · ");document.getElementById("lbCaption").textContent=d;const l=document.getElementById("lbSourceBtn");if(l){const g=!((i=document.getElementById("blogModal"))!=null&&i.classList.contains("hidden")),h=t._allowSource!==!1&&!g&&(e.section==="gallery"||e.section==="home"),E=Mt(t),L=!!(t.member_dir||t.member);h&&(E||L)?(l.textContent=E?"↗ 前往原博客":"↗ 前往原消息",l.classList.remove("hidden")):l.classList.add("hidden")}}async function Gt(){var c;const t=e.lbItems[e.lbIndex];if(!t)return;(c=document.getElementById("lightbox"))==null||c.classList.add("hidden");const a=Mt(t);if(a){await qe(a);return}const s=t.member_dir||t.member||"";if(!s)return;if(!e.members.length){const o=await T("/api/archive/members").catch(()=>({members:[]}));e.members=(o.members||[]).map(de)}const n=rt(s),r=q(t.published_at||"");n&&(e.selectedMember=n),e.selectedMonth=r.length>=7?r.slice(0,7):"",e.selectedDate=r.length>=10?r.slice(0,10):"",e.msgType="",e.msgQuery="",e.jumpMsgId=t.id?String(t.id).replace(/^msg_/i,""):"",await G(!0)}function Et(t){if(X(null,{force:!0}),Ke(),it(),U&&(U.disconnect(),U=null),window.scrollTo({top:0,behavior:"instant"}),t==="messages"){if(e.messages.length){Z("messages"),Ge();return}return G(!0)}if(t==="blogs"){if(e.blogs.length){Z("blogs"),Ze();return}return F(!0)}if(t==="gallery"){if(e.galleryItems.length){Z("gallery"),Se(),(!e.galleryMembers.length||!e.galleryYears.length)&&ut();return}return ee(!0)}if(t==="letters"){if(e.letters.length&&e.lettersMembersLoaded){Z("letters"),ft();return}return et(!0)}return ct()}async function qt(){var k,S,j,B,w,z,A,m,u,$,I,_,H,O,R,P,D,W,J,re,Le,we,xe,Ae,Te,Ce,f;bt("sakamichi-editorial-fonts","https://fonts.loli.net/css2?family=Cormorant+Garamond:ital,wght@1,500;1,600&family=JetBrains+Mono:wght@500;600;700&family=Noto+Serif+SC:wght@500;700&family=Shippori+Mincho:wght@500;700&display=swap"),_t(),St(),document.querySelectorAll("[data-nav]").forEach(b=>{b.addEventListener("click",v=>{v.preventDefault(),Et(b.getAttribute("data-nav"))})}),(k=document.getElementById("bmClose"))==null||k.addEventListener("click",()=>{document.getElementById("blogModal").classList.add("hidden")}),(S=document.getElementById("blogModal"))==null||S.addEventListener("click",b=>{b.target.id==="blogModal"&&b.target.classList.add("hidden")}),document.querySelectorAll("#bmModeGroup .seg-btn").forEach(b=>{b.addEventListener("click",()=>{e.blogReadMode=b.getAttribute("data-mode")||"ja-zh",Y(),document.querySelectorAll("#bmModeGroup .seg-btn").forEach(v=>v.classList.toggle("active",v===b)),ue()})}),(j=document.getElementById("bmFuriganaBtn"))==null||j.addEventListener("click",async b=>{const v=b.currentTarget,M=e.activeBlog;if(M){if(e.furiganaOn){e.furiganaOn=!1,v.classList.remove("active"),ue();return}v.disabled=!0,v.textContent="注音中…";try{const N=await T("/api/archive/blogs/furigana",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:M.id,title:M.title})});if(e.furiganaHtml=N.furigana_html||N.html||"",e.furiganaTitleHtml=N.title||"",e.furiganaBlocks=[],N.furigana_content_json)try{const x=JSON.parse(N.furigana_content_json);Array.isArray(x)&&(e.furiganaBlocks=x)}catch{}(e.furiganaHtml||e.furiganaBlocks.length)&&(e.furiganaOn=!0,v.classList.add("active"),ue())}finally{v.disabled=!1,v.textContent="振假名"}}});let t=null;function a(b,v=!1){const M=document.getElementById("appToast");M&&(M.textContent=String(b||""),M.classList.toggle("err",!!v),M.classList.remove("hidden"),t&&clearTimeout(t),t=setTimeout(()=>M.classList.add("hidden"),v?3600:2400))}function s(b,v){const M=document.createElement("a");M.href=b,v&&(M.download=v),M.rel="noopener",M.style.display="none",document.body.appendChild(M),M.click(),setTimeout(()=>M.remove(),1200)}(B=document.getElementById("bmTranslateBtn"))==null||B.addEventListener("click",async b=>{var N;const v=b.currentTarget,M=e.activeBlog;if(M){v.disabled=!0,v.textContent="翻译中…";try{const x=await T("/api/archive/blogs/translate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:M.id})});if(e.activeBlog&&String(e.activeBlog.id)===String(M.id)){(x.html||x.translation)&&(e.activeBlog.translation=x.html||x.translation),x.content_json&&(e.activeBlog.content_json=x.content_json),x.title_zh&&(e.activeBlog.title_zh=x.title_zh),e.activeBlog.has_translation=!0,e.furiganaOn=!1,e.furiganaBlocks=[],(N=document.getElementById("bmFuriganaBtn"))==null||N.classList.remove("active"),e.blogReadMode="ja-zh",ue();const C=(e.blogs||[]).find(ae=>String(ae.id)===String(M.id));C&&(C.has_translation=!0,x.title_zh&&(C.title_zh=x.title_zh))}a("翻译已完成")}catch(x){a(`翻译失败：${x&&x.message?x.message:"请稍后重试"}`,!0)}finally{v.disabled=!1,v.textContent="✨ 翻译"}}});let n=null;function r(b){var v;if((v=document.getElementById("confirmModal"))==null||v.classList.add("hidden"),n){const M=n;n=null,M(!!b)}}function c({title:b="确认操作",message:v="",confirmText:M="确认",danger:N=!1}={}){const x=document.getElementById("confirmModal"),C=document.getElementById("confirmTitle"),ae=document.getElementById("confirmMsg"),he=document.getElementById("confirmOk");return!x||!C||!ae||!he?Promise.resolve(!1):(C.textContent=b,ae.textContent=v,he.textContent=M,he.className=N?"btn-danger":"btn-primary",x.classList.remove("hidden"),new Promise(ie=>{n=ie}))}(w=document.getElementById("confirmCancel"))==null||w.addEventListener("click",()=>r(!1)),(z=document.getElementById("confirmClose"))==null||z.addEventListener("click",()=>r(!1)),(A=document.getElementById("confirmOk"))==null||A.addEventListener("click",()=>r(!0)),(m=document.getElementById("confirmModal"))==null||m.addEventListener("click",b=>{b.target&&b.target.id==="confirmModal"&&r(!1)}),ze("keydown",b=>{b.key==="Escape"&&n&&r(!1)}),(u=document.getElementById("bmDelTransBtn"))==null||u.addEventListener("click",async b=>{var x;const v=b.currentTarget,M=e.activeBlog;if(!(!M||!await c({title:"确认删除译文",message:`确认删除「${(M.title||"该篇博客").slice(0,40)}」的中文翻译吗？删除后如需译文将需要重新触发 AI 翻译。`,confirmText:"确认删除",danger:!0}))){v.disabled=!0,v.textContent="删除中…";try{if(await T("/api/archive/blogs/delete_translation",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:M.id})}),e.activeBlog&&String(e.activeBlog.id)===String(M.id)){e.activeBlog.translation="",e.activeBlog.translated_content="",e.activeBlog.content_json="",e.activeBlog.title_zh="",e.activeBlog.has_translation=!1,e.furiganaOn=!1,e.furiganaBlocks=[],(x=document.getElementById("bmFuriganaBtn"))==null||x.classList.remove("active"),ue();const C=(e.blogs||[]).find(ae=>String(ae.id)===String(M.id));C&&(C.has_translation=!1,C.title_zh="")}a("已删除译文")}catch(C){a(`删除失败：${C&&C.message?C.message:"请稍后重试"}`,!0)}finally{v.disabled=!1,v.textContent="删译"}}}),($=document.getElementById("bmCardBtn"))==null||$.addEventListener("click",async b=>{const v=b.currentTarget,M=e.activeBlog;if(!M)return;v.disabled=!0,v.textContent="生成中…";const N=document.documentElement.getAttribute("data-theme")==="dark",x=e.blogReadMode==="ja"?"ja-only":e.blogReadMode==="zh"?"zh-only":"ja-zh";try{const C=await T("/api/archive/blogs/card",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:M.id,mode:x,style:N?"editorial-dark":"editorial"})});if(!C.job_id)throw new Error(C.error||"未返回任务 ID");const ae=`/api/archive/blogs/card_file?job_id=${encodeURIComponent(C.job_id)}`;if(C.status==="ready"||C.status==="done"){s(ae,`blog-${M.id}.jpg`),a("博客长图已开始下载");return}for(let he=0;he<40;he++){await new Promise(Ut=>setTimeout(Ut,900));const ie=await T(`/api/archive/blogs/card_status?job_id=${encodeURIComponent(C.job_id)}`);if(ie.status==="done"||ie.status==="ready"){s(ae,`blog-${M.id}.jpg`),a("博客长图已开始下载");return}if(ie.status==="failed"||ie.status==="error")throw new Error(ie.error||"长图生成失败")}throw new Error("长图生成超时，请稍后重试")}catch(C){a(`长图下载失败：${C&&C.message?C.message:"请稍后重试"}`,!0)}finally{v.disabled=!1,v.textContent="长图"}});const o=document.getElementById("bmBody");o&&(o.addEventListener("scroll",Xe,{passive:!0}),ve.push([o,"scroll",Xe,{passive:!0}])),(I=document.getElementById("calClose"))==null||I.addEventListener("click",()=>document.getElementById("calModal").classList.add("hidden")),(_=document.getElementById("calModal"))==null||_.addEventListener("click",b=>{b.target.id==="calModal"&&document.getElementById("calModal").classList.add("hidden")}),(H=document.getElementById("calPrev"))==null||H.addEventListener("click",()=>{e.calMonth-=1,e.calMonth<1&&(e.calMonth=12,e.calYear-=1),Be()}),(O=document.getElementById("calNext"))==null||O.addEventListener("click",()=>{e.calMonth+=1,e.calMonth>12&&(e.calMonth=1,e.calYear+=1),Be()}),(R=document.getElementById("calYearSelect"))==null||R.addEventListener("change",b=>{e.calYear=Number(b.target.value)||e.calYear,Be()}),(P=document.getElementById("calMonthSelect"))==null||P.addEventListener("change",b=>{e.calMonth=Number(b.target.value)||e.calMonth,Be()}),(D=document.getElementById("calClearDate"))==null||D.addEventListener("click",()=>{document.getElementById("calModal").classList.add("hidden"),e.calMode==="messages"?(e.selectedDate="",G(!0)):(e.blogDate="",F(!0))});const d=()=>{document.getElementById("searchModal").classList.remove("hidden"),setTimeout(()=>{var b;return(b=document.getElementById("globalSearchInput"))==null?void 0:b.focus()},40)};(W=document.getElementById("searchFab"))==null||W.addEventListener("click",d),(J=document.getElementById("searchClose"))==null||J.addEventListener("click",()=>document.getElementById("searchModal").classList.add("hidden")),(re=document.getElementById("searchModal"))==null||re.addEventListener("click",b=>{b.target.id==="searchModal"&&document.getElementById("searchModal").classList.add("hidden")}),(Le=document.getElementById("globalSearchGo"))==null||Le.addEventListener("click",$t),(we=document.getElementById("globalSearchInput"))==null||we.addEventListener("keyup",b=>{b.key==="Enter"&&$t()}),ne("keydown",b=>{(b.ctrlKey||b.metaKey)&&b.key.toLowerCase()==="k"&&(b.preventDefault(),d())}),(xe=document.getElementById("lbClose"))==null||xe.addEventListener("click",()=>document.getElementById("lightbox").classList.add("hidden")),(Ae=document.getElementById("lbSourceBtn"))==null||Ae.addEventListener("click",()=>{Gt()}),(Te=document.getElementById("lightbox"))==null||Te.addEventListener("click",b=>{b.target.id==="lightbox"&&b.target.classList.add("hidden")}),(Ce=document.getElementById("lbPrev"))==null||Ce.addEventListener("click",()=>{e.lbIndex=(e.lbIndex-1+e.lbItems.length)%e.lbItems.length,st()}),(f=document.getElementById("lbNext"))==null||f.addEventListener("click",()=>{e.lbIndex=(e.lbIndex+1)%e.lbItems.length,st()}),ne("keydown",b=>{const v=document.getElementById("lightbox"),M=document.getElementById("blogModal");v.classList.contains("hidden")?!M.classList.contains("hidden")&&b.key==="Escape"&&M.classList.add("hidden"):(b.key==="Escape"&&v.classList.add("hidden"),b.key==="ArrowLeft"&&document.getElementById("lbPrev").click(),b.key==="ArrowRight"&&document.getElementById("lbNext").click())});const l=ct();T("/api/auth/me").then(b=>{var M,N,x,C;const v=b.user||null;e.user=v,e.isAdmin=!!(v&&v.role==="admin")||b.auth_enabled===!1,e.canTranslateBlog=!!(e.isAdmin||Array.isArray(b.capabilities)&&b.capabilities.includes("archive.blog.translate")||v&&Array.isArray(v.capabilities)&&v.capabilities.includes("archive.blog.translate")),e.isAdmin?((M=document.getElementById("adminBtn"))==null||M.classList.remove("hidden"),(N=document.getElementById("navLettersDesktop"))==null||N.classList.remove("hidden"),(x=document.getElementById("navLettersMobile"))==null||x.classList.remove("hidden")):v||(C=document.getElementById("loginBtn"))==null||C.classList.remove("hidden")}).catch(()=>{document.getElementById("adminBtn").classList.remove("hidden")});let i=null;const g=document.getElementById("searchFab"),h=document.getElementById("backTopFab");h==null||h.addEventListener("click",()=>{window.scrollTo({top:0,behavior:"smooth"})}),ne("scroll",()=>{h&&h.classList.toggle("show",(window.scrollY||0)>360),g&&(g.classList.add("scrolling"),clearTimeout(i),i=setTimeout(()=>g.classList.remove("scrolling"),420))},{passive:!0});let E=0;const L=document.getElementById("lightbox");L==null||L.addEventListener("touchstart",b=>{E=b.changedTouches[0].clientX},{passive:!0}),L==null||L.addEventListener("touchend",b=>{var M;const v=b.changedTouches[0].clientX-E;Math.abs(v)>45&&((M=document.getElementById(v>0?"lbPrev":"lbNext"))==null||M.click())},{passive:!0}),await l}return qt(),function(){if(document.documentElement.removeAttribute("data-aura"),X(null,{force:!0}),Ke(),se){try{se.disconnect()}catch{}se=null}if(U){try{U.disconnect()}catch{}U=null}ce.abort();try{Ee()}catch{}ve.forEach(([a,s,n,r])=>{try{a.removeEventListener(s,n,r)}catch{}}),ve.length=0}}const Xt="/v2/assets/hero-cards-Bu_dY6Ux.svg",ea={class:"hidden","data-sakamichi-engine-mounted":"1"},sa=Ft({__name:"SakamichiArchiveView",setup(be){const fe=Yt();let ce=null;return Vt(()=>{ce=Zt({triSlash:Kt,heroCards:Xt},{onThemeChange(ye){fe.colorScheme!==ye&&fe.setColorScheme(ye)}})}),Qt(()=>{ce&&(ce(),ce=null)}),(ye,nt)=>(Wt(),Jt("span",ea))}});export{sa as default};
