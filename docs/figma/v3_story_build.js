// Figma "엘리스 공모전" 파일(zfcR6cjomlHFHtpKrxvqZy)에 v3 스토리형 화면을 만드는 use_figma 스크립트.
// 현재 웹(static/)과 맞춤: 동그라미 트레이 없음 · 세로로 긴 스토리(스크롤) · 판정 안내 문구 · 챗봇 결과 카드 · PC 좌우 버튼.
// 기존 "v3 ·" 섹션이 있으면 지우고 다시 만든다.
// 재사용: 색 변수 컬렉션 VariableCollectionId:8:2, Badge 8:28, Button 9:11, Filter Tab 9:16,
//         Chat Launcher 23:258, Illust/house 26:550, money 26:555, job 26:561, Icon/heart 23:224, Icon/share 23:234
for (const n of figma.currentPage.children.filter(n=>n.type==="SECTION"&&n.name.startsWith("v3 ·"))) n.remove();
await Promise.all([["Noto Sans KR","Regular"],["Noto Sans KR","Medium"],["Noto Sans KR","Bold"]].map(([f,s])=>figma.loadFontAsync({family:f,style:s})));
const col=(await figma.variables.getLocalVariableCollectionsAsync()).find(c=>c.id==="VariableCollectionId:8:2");
const V={}; for (const id of col.variableIds){const v=await figma.variables.getVariableByIdAsync(id); V[v.name.replace("color/","")]=v;}
const paint=k=>figma.variables.setBoundVariableForPaint({type:"SOLID",color:{r:0,g:0,b:0}},"color",V[k]);
const hex=h=>({r:parseInt(h.slice(1,3),16)/255,g:parseInt(h.slice(3,5),16)/255,b:parseInt(h.slice(5,7),16)/255});
const txt=(s,size,weight,color,w)=>{const t=figma.createText();t.fontName={family:"Noto Sans KR",style:weight};t.characters=s;t.fontSize=size;t.lineHeight={unit:"PERCENT",value:150};t.fills=[paint(color)];if(w){t.textAutoResize="HEIGHT";t.resize(w,t.height);}return t;};
const ids=["8:28","9:11","9:16","23:258","26:550","26:555","26:561","23:224","23:234"];
const [badgeSet,btnSet,tabSet,launcher,ilHouse,ilMoney,ilJob,iHeart,iShare]=await Promise.all(ids.map(id=>figma.getNodeByIdAsync(id)));
const v=(set,n)=>set.children.find(c=>c.name===n);
const AL=(dir,props)=>{const f=figma.createAutoLayout(dir,props); f.fills=[]; return f;};
const tone=(top,mid)=>({type:"GRADIENT_LINEAR",gradientTransform:[[0,1,0],[-1,0,1]],gradientStops:[{position:0,color:{...hex(top),a:1}},{position:0.6,color:{...hex(mid),a:1}},{position:1,color:{r:1,g:1,b:1,a:1}}]});
const svgIcon=(body,size=18)=>figma.createNodeFromSvg(`<svg width="${size}" height="${size}" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">${body}</svg>`);
const fixed=(f,w,h)=>{f.resize(w,h); f.primaryAxisSizingMode="FIXED"; f.counterAxisSizingMode="FIXED"; f.primaryAxisAlignItems="CENTER"; f.counterAxisAlignItems="CENTER"; return f;};
const fillW=(p,n)=>{p.appendChild(n); n.layoutSizingHorizontal="FILL"; return n;};
const white=(o)=>[{type:"SOLID",color:{r:1,g:1,b:1},opacity:o}];
const badge=(st,lb)=>{const b=v(badgeSet,`Status=${st}`).createInstance(); b.setProperties({"Label#8:0":lb}); return b;};
const NOTICE="최종 수급 자격은 해당 기관의 심사로 결정돼요.";
const notice=(w)=>{const n=AL("HORIZONTAL",{name:"Notice",paddingTop:8,paddingBottom:8,paddingLeft:12,paddingRight:12}); n.cornerRadius=10; n.fills=[paint("surface-2")];
  const t=txt("ⓘ "+NOTICE,12,"Medium","muted",w); n.appendChild(t); t.layoutSizingHorizontal="FILL"; return n;};

const sec=figma.createSection(); sec.name="v3 · 혜택길잡이 AI (스토리형 피드 + 챗봇)"; sec.x=1600; sec.y=4600; sec.resizeWithoutConstraints(3300,1560);

// ---- 컴포넌트: Story Progress, Result Card ----
const compBoard=AL("HORIZONTAL",{name:"🧩 Components v3",itemSpacing:32,paddingTop:24,paddingBottom:24,paddingLeft:24,paddingRight:24}); compBoard.fills=[paint("bg")]; compBoard.cornerRadius=16; compBoard.counterAxisAlignItems="MIN";
sec.appendChild(compBoard); compBoard.x=100; compBoard.y=60;
const progVars=[];
for (const step of [1,2,3]) {
  const c=figma.createComponent(); c.name=`Step=${step}`;
  c.layoutMode="HORIZONTAL"; c.resize(326,3); c.primaryAxisSizingMode="FIXED"; c.counterAxisSizingMode="AUTO"; c.itemSpacing=4; c.fills=[];
  for (let i=1;i<=3;i++){ const seg=figma.createRectangle(); seg.name=`Seg ${i}`; seg.resize(100,3); seg.cornerRadius=2;
    seg.fills = i<=step ? [paint("text")] : [{type:"SOLID",color:hex("#1b1f24"),opacity:0.18}]; c.appendChild(seg); seg.layoutGrow=1; }
  progVars.push(c);
}
const progSet=figma.combineAsVariants(progVars,compBoard); progSet.name="Story Progress";
progSet.layoutMode="VERTICAL"; progSet.itemSpacing=10; progSet.paddingTop=progSet.paddingBottom=progSet.paddingLeft=progSet.paddingRight=12; progSet.primaryAxisSizingMode="AUTO"; progSet.counterAxisSizingMode="AUTO";
progSet.description="혜택 1개 = 3장. 현재 장까지 채워짐(6초 자동 넘김).";

// Result Card: 챗봇 판정 결과 카드 (혜택명 + 종합 배지 + 조건 칩 + 근거 한 줄)
const rc=figma.createComponent(); rc.name="Result Card"; rc.layoutMode="VERTICAL"; rc.resize(320,10); rc.primaryAxisSizingMode="AUTO"; rc.counterAxisSizingMode="FIXED";
rc.itemSpacing=8; rc.paddingTop=rc.paddingBottom=12; rc.paddingLeft=rc.paddingRight=14; rc.cornerRadius=14; rc.fills=[paint("surface")]; rc.strokes=[paint("line")];
const rh=AL("HORIZONTAL",{name:"Head",itemSpacing:8}); rh.counterAxisAlignItems="CENTER"; rh.primaryAxisAlignItems="SPACE_BETWEEN";
const rn=txt("청년미래적금",15,"Bold","text"); rn.name="Name"; rh.appendChild(rn); rh.appendChild(badge("CHECK","확인 필요")); fillW(rc,rh);
const chips=AL("HORIZONTAL",{name:"Conditions",itemSpacing:6}); chips.layoutWrap="WRAP"; chips.counterAxisSpacing=6;
for (const [st,l] of [["PASS","연령 충족"],["CHECK","소득 신고 여부 확인 필요"],["CHECK","청년도약계좌 보유 여부 확인 필요"]]) chips.appendChild(badge(st,l));
fillW(rc,chips);
const src=txt("근거 · \"가입일 기준 만 19세 이상 34세 이하인 자\"",11,"Regular","muted",292); src.name="Source"; fillW(rc,src);
compBoard.appendChild(rc);
const pName=rc.addComponentProperty("Name","TEXT","청년미래적금"), pSrc=rc.addComponentProperty("Source","TEXT",src.characters);
rn.componentPropertyReferences={characters:pName}; src.componentPropertyReferences={characters:pSrc};
rc.description="챗봇 판정 결과 카드. 조건 칩은 최대 3개, 근거는 공고문 원문 한 줄. 누르면 상세 시트.";

// ---- 모바일 스토리 화면 (세로로 긴 화면: 스크롤해서 봄) ----
const H=960, VIEW_H=820;
function topBar(){
  const top=AL("VERTICAL",{name:"Top Bar (sticky)",itemSpacing:8,paddingTop:12,paddingBottom:6,paddingLeft:16,paddingRight:16}); top.fills=[paint("surface")];
  const br=AL("HORIZONTAL",{name:"Brand",itemSpacing:8}); br.counterAxisAlignItems="CENTER";
  const lg=fixed(AL("HORIZONTAL",{name:"Logo"}),32,32); lg.cornerRadius=9; lg.fills=[paint("brand")];
  lg.appendChild(txt("✓",16,"Bold","brand-ink")); br.appendChild(lg); br.appendChild(txt("혜택길잡이 AI",17,"Bold","text")); top.appendChild(br);
  const cats=AL("HORIZONTAL",{name:"Categories",itemSpacing:6});
  for (const [l,on] of [["전체 8",1],["주거 4",0],["자산형성 3",0],["취업 1",0],["♥ 저장 0",0]]){const i=v(tabSet,`State=${on?"on":"off"}`).createInstance(); i.setProperties({"Label#9:3":l}); cats.appendChild(i);}
  top.appendChild(cats); return top;
}
function viewer(parent, slide){
  const wrap=AL("VERTICAL",{name:"Viewer Wrap",paddingTop:10,paddingBottom:12,paddingLeft:10,paddingRight:10}); fillW(parent,wrap);
  const vw=AL("VERTICAL",{name:"Story Viewer",itemSpacing:10,paddingTop:12,paddingBottom:12,paddingLeft:16,paddingRight:16}); vw.cornerRadius=20; vw.clipsContent=true; vw.fills=[tone("#e3dcff","#f3f0ff")];
  wrap.appendChild(vw); vw.layoutSizingHorizontal="FILL"; vw.resize(vw.width,VIEW_H); vw.layoutSizingVertical="FIXED";
  fillW(vw,v(progSet,`Step=${slide.step}`).createInstance());
  const hd=AL("HORIZONTAL",{name:"Story Head",itemSpacing:8}); hd.counterAxisAlignItems="CENTER";
  const av=fixed(AL("HORIZONTAL",{name:"Avatar"}),34,34); av.cornerRadius=17; av.fills=[paint("surface")];
  const ai=ilMoney.createInstance(); ai.resize(22,22); av.appendChild(ai); hd.appendChild(av);
  const ht=AL("VERTICAL",{name:"Text"}); ht.appendChild(txt("금융위원회 (가상 예시)",14,"Bold","text")); ht.appendChild(txt("4 / 8 · 샘플 데이터",12,"Regular","muted")); hd.appendChild(ht); ht.layoutGrow=1;
  const pause=svgIcon('<rect x="6" y="4.5" width="4" height="15" rx="1" fill="#1B1F24"/><rect x="14" y="4.5" width="4" height="15" rx="1" fill="#1B1F24"/>',16); pause.name="Pause"; hd.appendChild(pause);
  fillW(vw,hd);
  const body=AL("VERTICAL",{name:"Slide",itemSpacing:12}); body.primaryAxisAlignItems="CENTER";
  vw.appendChild(body); body.layoutSizingHorizontal="FILL"; body.layoutSizingVertical="FILL";
  slide.build(body);
  const ft=AL("HORIZONTAL",{name:"Story Foot",itemSpacing:6,paddingRight:slide.footPad??66}); ft.counterAxisAlignItems="CENTER";
  const ask=AL("HORIZONTAL",{name:"Ask Pill",paddingTop:10,paddingBottom:10,paddingLeft:14,paddingRight:14}); ask.cornerRadius=999; ask.fills=white(0.75); ask.strokes=[{type:"SOLID",color:hex("#1b1f24"),opacity:0.25}];
  ask.appendChild(txt("💬 AI에게 이 혜택 물어보기",14,"Regular","text")); ft.appendChild(ask); ask.layoutGrow=1;
  ft.appendChild(iHeart.createInstance()); ft.appendChild(iShare.createInstance());
  fillW(vw,ft);
  return vw;
}
function screen(name,x,slide){
  const s=AL("VERTICAL",{name}); s.resize(390,H); s.primaryAxisSizingMode="FIXED"; s.counterAxisSizingMode="FIXED"; s.clipsContent=true; s.fills=[paint("surface")];
  sec.appendChild(s); s.x=x; s.y=440;
  fillW(s,topBar()); viewer(s,slide);
  const ln=launcher.createInstance(); s.appendChild(ln); ln.layoutPositioning="ABSOLUTE"; ln.x=310; ln.y=620; // 화면에 고정(fixed)된 런처
  return s;
}
const SLIDES={
  cover:{step:1,build(b){
    b.counterAxisAlignItems="CENTER";
    const il=ilMoney.createInstance(); il.resize(88,88); b.appendChild(il);
    const chip=AL("HORIZONTAL",{name:"Chip",paddingLeft:10,paddingRight:10,paddingTop:2,paddingBottom:2}); chip.cornerRadius=999; chip.fills=[paint("text")]; chip.appendChild(txt("#자산형성",12,"Bold","surface")); b.appendChild(chip);
    const t=txt("청년미래적금",26,"Bold","text",300); t.textAlignHorizontal="CENTER"; fillW(b,t);
    const a=txt("매달 저축하면 정부 기여금을 더해줘요",20,"Bold","brand",300); a.textAlignHorizontal="CENTER"; fillW(b,a);
    const sm=txt("청년이 매달 저축하면 정부가 기여금을 더해주는 적금이에요.",14,"Regular","muted",300); sm.textAlignHorizontal="CENTER"; fillW(b,sm);
    const pill=AL("HORIZONTAL",{name:"Period",paddingLeft:12,paddingRight:12,paddingTop:2,paddingBottom:2}); pill.cornerRadius=999; pill.fills=white(0.88); pill.strokes=[paint("line")];
    pill.appendChild(txt("신청 기간 · 공고 확인 (가상 예시)",13,"Bold","text")); b.appendChild(pill);
  }},
  why:{step:2,build(b){
    fillW(b,txt("이 혜택을 보여드린 이유",13,"Bold","muted"));
    const why=AL("VERTICAL",{name:"Why",paddingTop:12,paddingBottom:12,paddingLeft:14,paddingRight:14}); why.cornerRadius=14; why.fills=white(0.9); why.strokes=[paint("line")];
    why.appendChild(txt("추천 이유",12,"Bold","brand")); const r=txt("만 19~34세 청년이고 '자산형성'에 관심 있다고 하셔서 골랐어요.",15,"Regular","text",300); why.appendChild(r); fillW(b,why); r.layoutSizingHorizontal="FILL";
    fillW(b,txt("공고문 핵심 조건",13,"Bold","muted"));
    for (const [l,st,lb] of [["만 19~34세 청년","PASS","충족"],["직전 연도 소득 신고 이력","CHECK","확인 필요"],["청년도약계좌 미보유","CHECK","확인 필요"]]){
      const row=AL("HORIZONTAL",{name:"Check",paddingTop:8,paddingBottom:8,paddingLeft:12,paddingRight:12}); row.cornerRadius=12; row.fills=white(0.9); row.strokes=[paint("line")]; row.primaryAxisAlignItems="SPACE_BETWEEN"; row.counterAxisAlignItems="CENTER";
      row.appendChild(txt(l,14,"Regular","text")); row.appendChild(badge(st,lb)); fillW(b,row);
    }
  }},
  verdict:{step:3,build(b){
    fillW(b,txt("지금까지 알려주신 정보로 보면",13,"Bold","muted"));
    const vb=AL("HORIZONTAL",{name:"Verdict",paddingTop:14,paddingBottom:14,paddingLeft:16,paddingRight:16}); vb.cornerRadius=16; vb.fills=[paint("check-bg")]; vb.primaryAxisAlignItems="CENTER";
    vb.appendChild(txt("확인 필요",24,"Bold","check")); fillW(b,vb);
    fillW(b,txt("연령은 충족해요. '소득 신고 이력'과 '청년도약계좌 보유 여부' 2가지만 확인하면 돼요.",15,"Regular","text",300));
    const p=v(btnSet,"Variant=primary").createInstance(); p.setProperties({"Label#9:0":"♡ 저장하고 자격 진단하기"}); fillW(b,p);
    const g=v(btnSet,"Variant=ghost").createInstance(); g.setProperties({"Label#9:0":"조건별 근거 · 신청 방법 보기"}); fillW(b,g);
    fillW(b,notice(300));
  }},
};
const s1=screen("Mobile · 스토리 ① 표지",100,SLIDES.cover);
const s2=screen("Mobile · 스토리 ② 추천 이유 · 조건",530,SLIDES.why);
const s3=screen("Mobile · 스토리 ③ 판정 · 다음 행동",960,SLIDES.verdict);

// ---- 모바일 챗봇 (전체 화면 패널) + 결과 카드 ----
const c=AL("VERTICAL",{name:"Mobile · 챗봇 진단 결과"}); c.resize(390,960); c.primaryAxisSizingMode="FIXED"; c.counterAxisSizingMode="FIXED"; c.clipsContent=true; c.fills=[paint("surface")];
sec.appendChild(c); c.x=1390; c.y=440;
const ch=AL("HORIZONTAL",{name:"Chat Head",itemSpacing:8,paddingTop:12,paddingBottom:12,paddingLeft:14,paddingRight:10}); ch.counterAxisAlignItems="CENTER";
ch.strokes=[paint("line")]; ch.strokeTopWeight=0; ch.strokeLeftWeight=0; ch.strokeRightWeight=0; ch.strokeBottomWeight=1;
const clg=fixed(AL("HORIZONTAL",{name:"Logo"}),30,30); clg.cornerRadius=9; clg.fills=[paint("brand")]; clg.appendChild(txt("✓",14,"Bold","brand-ink")); ch.appendChild(clg);
const ctt=AL("VERTICAL",{name:"Title"}); ctt.appendChild(txt("혜택길잡이 AI",15,"Bold","text")); ctt.appendChild(txt("AI 모드 · Claude",11,"Regular","muted")); ch.appendChild(ctt); ctt.layoutGrow=1;
for (const l of ["내 정보 4","↺","✕"]) ch.appendChild(txt(l,14,"Medium","muted"));
fillW(c,ch);
const log=AL("VERTICAL",{name:"Log",itemSpacing:10,paddingTop:16,paddingBottom:16,paddingLeft:16,paddingRight:16}); log.fills=[paint("bg")];
c.appendChild(log); log.layoutSizingHorizontal="FILL"; log.layoutSizingVertical="FILL";
const bubble=(s,me)=>{const m=AL("HORIZONTAL",{name:me?"Msg · user":"Msg · bot",paddingTop:10,paddingBottom:10,paddingLeft:14,paddingRight:14}); m.cornerRadius=16;
  m.fills=[paint(me?"brand":"surface")]; if(!me) m.strokes=[paint("line")]; m.appendChild(txt(s,14,"Regular",me?"brand-ink":"text",me?240:300)); log.appendChild(m); if(me) m.layoutAlign="MAX"; return m;};
bubble("25살이고 회사 다니면서 적금 들 만한 거 있을까요? 월 230 정도 벌어요",true);
bubble("나이와 소득으로 먼저 판정해 봤어요. 확실하지 않은 조건은 '확인 필요'로 남겨둘게요.",false);
const rich=AL("VERTICAL",{name:"Msg · results",itemSpacing:10,paddingTop:12,paddingBottom:12,paddingLeft:12,paddingRight:12}); rich.cornerRadius=16; rich.fills=[paint("surface")]; rich.strokes=[paint("line")];
fillW(log,rich);
fillW(rich,txt("조건별 판정 결과 · 카드를 누르면 근거 문장과 신청 방법을 볼 수 있어요",13,"Bold","text",320));
const card=rc.createInstance(); fillW(rich,card);
const card2=rc.createInstance(); card2.setProperties({[pName]:"청년도약계좌",[pSrc]:"근거 · \"가입 신청일 기준 만 19세 이상 34세 이하\""}); fillW(rich,card2);
const c2badges=card2.findAll(n=>n.type==="INSTANCE");
// 헤드 배지 → 신청 가능, 조건 칩 → 충족/충족/확인 필요
const setB=(b,st,l)=>{ b.swapComponent(v(badgeSet,`Status=${st}`)); b.setProperties({"Label#8:0":l}); };
setB(c2badges[0],"PASS","신청 가능"); setB(c2badges[1],"PASS","연령 충족"); setB(c2badges[2],"PASS","개인소득 충족"); setB(c2badges[3],"CHECK","가구소득 확인 필요");
fillW(rich,notice(300));
const chipRow=AL("HORIZONTAL",{name:"Chips",itemSpacing:6,paddingTop:8,paddingBottom:8,paddingLeft:14,paddingRight:14});
for (const l of ["소득 신고했어요","도약계좌 없어요","잘 모르겠어요"]){const k=AL("HORIZONTAL",{name:"Chip",paddingTop:6,paddingBottom:6,paddingLeft:12,paddingRight:12}); k.cornerRadius=999; k.strokes=[paint("brand")]; k.fills=[paint("surface")]; k.appendChild(txt(l,13,"Medium","brand")); chipRow.appendChild(k);}
fillW(c,chipRow);
const comp=AL("HORIZONTAL",{name:"Composer",itemSpacing:8,paddingTop:10,paddingBottom:14,paddingLeft:12,paddingRight:12}); comp.counterAxisAlignItems="CENTER";
comp.strokes=[paint("line")]; comp.strokeTopWeight=1; comp.strokeLeftWeight=0; comp.strokeRightWeight=0; comp.strokeBottomWeight=0;
const att=svgIcon('<rect x="3" y="5" width="18" height="14" rx="3" stroke="#5D6673" stroke-width="2" fill="none"/><circle cx="9" cy="10" r="1.8" fill="#5D6673"/><path d="m4 17 5-4.5 3.5 3 3-2.5L20 17" stroke="#5D6673" stroke-width="2" fill="none" stroke-linejoin="round"/>',22); att.name="Attach (SNS 캡처)"; comp.appendChild(att);
const inp=AL("HORIZONTAL",{name:"Input",paddingTop:9,paddingBottom:9,paddingLeft:14,paddingRight:14}); inp.cornerRadius=20; inp.fills=[paint("bg")]; inp.strokes=[paint("line")];
inp.appendChild(txt("상황을 말하거나 캡처를 올려보세요",14,"Regular","muted")); comp.appendChild(inp); inp.layoutGrow=1;
const send=fixed(AL("HORIZONTAL",{name:"Send"}),40,40); send.cornerRadius=20; send.fills=[paint("brand")];
send.appendChild(svgIcon('<path d="M4 12 20 4l-6 16-2.5-6.5L4 12Z" fill="#FFFFFF"/>',20)); comp.appendChild(send);
fillW(c,comp);

// ---- 데스크톱: 가운데 폰 폭 컬럼 + 양옆 ‹ › 버튼 + 오른쪽 아래 런처 ----
const d=figma.createFrame(); d.name="Desktop · 스토리형 피드"; d.resize(1280,960); d.clipsContent=true; d.fills=[paint("bg")]; sec.appendChild(d); d.x=1880; d.y=440;
const colm=AL("VERTICAL",{name:"Phone Column"}); colm.resize(480,960); colm.primaryAxisSizingMode="FIXED"; colm.counterAxisSizingMode="FIXED"; colm.fills=[paint("surface")];
colm.strokes=[paint("line")]; colm.strokeTopWeight=0; colm.strokeBottomWeight=0; colm.strokeLeftWeight=1; colm.strokeRightWeight=1;
d.appendChild(colm); colm.x=400; colm.y=0;
fillW(colm,topBar()); viewer(colm,{...SLIDES.cover,footPad:0});
for (const [l,x] of [["‹",336],["›",900]]){ const b=fixed(AL("HORIZONTAL",{name:l==="‹"?"Prev Benefit":"Next Benefit"}),44,44); b.cornerRadius=22; b.fills=[paint("surface")]; b.strokes=[paint("line")];
  b.effects=[{type:"DROP_SHADOW",color:{r:16/255,g:24/255,b:40/255,a:0.08},offset:{x:0,y:1},radius:3,spread:0,visible:true,blendMode:"NORMAL"}];
  b.appendChild(txt(l,24,"Medium","text")); d.appendChild(b); b.x=x; b.y=458; }
const dl=launcher.createInstance(); d.appendChild(dl); dl.x=1200; dl.y=880;

// 메모
const memo=txt("· 스토리 화면은 세로로 길어요(뷰어 820px). 위아래로 드래그/스크롤해서 봐요. 상단 바는 고정.\n· 탭: 왼쪽 1/3 이전 장, 나머지 다음 장 · 길게 누르기: 일시정지 · PC는 ‹ ›로 혜택 이동\n· 저장(♡) → 바로 상세 자격 진단으로 연결 · 판정 화면엔 항상 '"+NOTICE+"'\n· 청년미래적금은 기획안 예시용 가상 데이터",14,"Regular","muted",1200);
sec.appendChild(memo); memo.x=100; memo.y=1440;

const counts={}; let imgs=0;
for (const n of sec.findAll(()=>true)){ counts[n.type]=(counts[n.type]||0)+1; if(Array.isArray(n.fills)&&n.fills.some(f=>f.type==="IMAGE")) imgs++; }
return {section:sec.id, comps:{progress:progSet.id,resultCard:rc.id}, s1:s1.id, s2:s2.id, s3:s3.id, chat:c.id, desktop:d.id, counts, imageFills:imgs};
