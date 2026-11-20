// v3 보강 ① — 혜택 상세 시트 2종 (조건부 가능 / 미충족 → 대안) + Condition Item 컴포넌트.
// __DATA__ 자리에 실제 서버 응답(/api/chat 최종 판정)에서 뽑은 JSON을 넣어서 실행한다.
const DATA = __DATA__;
for (const n of figma.currentPage.children.filter(n=>n.type==="SECTION"&&n.name.startsWith("v3 · 상세"))) n.remove();
await Promise.all([["Noto Sans KR","Regular"],["Noto Sans KR","Medium"],["Noto Sans KR","Bold"]].map(([f,s])=>figma.loadFontAsync({family:f,style:s})));
const col=(await figma.variables.getLocalVariableCollectionsAsync()).find(c=>c.id==="VariableCollectionId:8:2");
const V={}; for (const id of col.variableIds){const v=await figma.variables.getVariableByIdAsync(id); V[v.name.replace("color/","")]=v;}
const paint=k=>figma.variables.setBoundVariableForPaint({type:"SOLID",color:{r:0,g:0,b:0}},"color",V[k]);
const txt=(s,size,weight,color,w)=>{const t=figma.createText();t.fontName={family:"Noto Sans KR",style:weight};t.characters=s;t.fontSize=size;t.lineHeight={unit:"PERCENT",value:155};t.fills=[paint(color)];if(w){t.textAutoResize="HEIGHT";t.resize(w,t.height);}return t;};
const [badgeSet,btnSet]=await Promise.all(["8:28","9:11"].map(id=>figma.getNodeByIdAsync(id)));
const v=(set,n)=>set.children.find(c=>c.name===n);
const AL=(dir,props)=>{const f=figma.createAutoLayout(dir,props); f.fills=[]; return f;};
const fillW=(p,n)=>{p.appendChild(n); n.layoutSizingHorizontal="FILL"; return n;};
const ST={PASS:"PASS",FAIL:"FAIL",CHECK_REQUIRED:"CHECK",MISSING:"MISSING"};
const ICON={PASS:"✅",FAIL:"❌",CHECK_REQUIRED:"🟡",MISSING:"⚪"};
const COLOR={PASS:"pass",FAIL:"fail",CHECK:"check",MISSING:"missing"};
const badge=(code,lb)=>{const b=v(badgeSet,`Status=${ST[code]}`).createInstance(); b.setProperties({"Label#8:0":lb}); return b;};
const btn=(variant,label)=>{const b=v(btnSet,`Variant=${variant}`).createInstance(); b.setProperties({"Label#9:0":label}); return b;};
const W=342; // 시트 안쪽 콘텐츠 폭 (390 - 좌우 24)

const sec=figma.createSection(); sec.name="v3 · 상세 시트 · 대화 흐름 · SNS 검증"; sec.x=1600; sec.y=6300; sec.resizeWithoutConstraints(4200,3400);

// ---- Condition Item 컴포넌트 (Status 3종, Title/Reason/Source 텍스트 + 근거 펼침 여부) ----
const board=AL("HORIZONTAL",{name:"🧩 Components v3 · 상세",itemSpacing:24,paddingTop:24,paddingBottom:24,paddingLeft:24,paddingRight:24}); board.fills=[paint("bg")]; board.cornerRadius=16; board.counterAxisAlignItems="MIN";
sec.appendChild(board); board.x=100; board.y=60;
const variants=[];
for (const st of ["PASS","FAIL","CHECK"]) {
  const c=figma.createComponent(); c.name=`Status=${st}`; c.layoutMode="VERTICAL"; c.resize(W,10); c.primaryAxisSizingMode="AUTO"; c.counterAxisSizingMode="FIXED";
  c.itemSpacing=6; c.paddingTop=c.paddingBottom=12; c.paddingLeft=14; c.paddingRight=12; c.cornerRadius=12;
  c.fills=[paint(st==="CHECK"?"check-bg":"surface")]; c.strokes=[paint(COLOR[st])]; c.strokeLeftWeight=4; c.strokeTopWeight=0; c.strokeRightWeight=0; c.strokeBottomWeight=0;
  const top=AL("HORIZONTAL",{name:"Top",itemSpacing:8}); top.counterAxisAlignItems="MIN";
  const tt=txt("1번 조건 · 만 19~34세 청년",14,"Bold","text",230); tt.name="Title"; top.appendChild(tt); tt.layoutGrow=1;
  top.appendChild(badge(st==="CHECK"?"CHECK_REQUIRED":st, st==="PASS"?"✅ 충족":st==="FAIL"?"❌ 미충족":"🟡 확인 필요"));
  fillW(c,top);
  const rs=txt("1번 조건에 부합해요. 만 나이: 26세 — 기준(19세 ~ 34세)에 맞아요.",13,"Regular","text",W-26); rs.name="Reason"; fillW(c,rs);
  if (st==="CHECK") {
    const how=txt("확인 방법: 공식 사이트에서 확인해주세요.",13,"Medium","check",W-26); how.name="How"; fillW(c,how);
    const cb=AL("HORIZONTAL",{name:"Confirm",paddingTop:6,paddingBottom:6,paddingLeft:12,paddingRight:12}); cb.cornerRadius=10; cb.fills=[paint("surface")]; cb.strokes=[paint("pass")];
    cb.appendChild(txt("확인했어요, 조건에 맞아요",13,"Bold","pass")); c.appendChild(cb);
  }
  const link=txt("원문 근거 보기",13,"Medium","brand"); link.name="Source Link"; c.appendChild(link);
  const q=AL("HORIZONTAL",{name:"Source Quote",paddingTop:8,paddingBottom:8,paddingLeft:12,paddingRight:12}); q.fills=[paint("surface-2")]; q.cornerRadius=8;
  q.strokes=[paint("line")]; q.strokeLeftWeight=3; q.strokeTopWeight=0; q.strokeRightWeight=0; q.strokeBottomWeight=0;
  const qt=txt("“만 19세 이상 만 34세 이하 세대주(예비 세대주 포함)”",12,"Regular","muted",W-50); qt.name="Source"; q.appendChild(qt); qt.layoutSizingHorizontal="FILL"; fillW(c,q);
  variants.push(c);
}
const condSet=figma.combineAsVariants(variants,board); condSet.name="Condition Item";
condSet.layoutMode="VERTICAL"; condSet.itemSpacing=12; condSet.paddingTop=condSet.paddingBottom=condSet.paddingLeft=condSet.paddingRight=12; condSet.primaryAxisSizingMode="AUTO"; condSet.counterAxisSizingMode="AUTO";
const pT=condSet.addComponentProperty("Title","TEXT","1번 조건 · 만 19~34세 청년");
const pR=condSet.addComponentProperty("Reason","TEXT","1번 조건에 부합해요.");
const pS=condSet.addComponentProperty("Source","TEXT","“공고문 원문”");
const pH=condSet.addComponentProperty("How","TEXT","확인 방법: 공식 사이트에서 확인해주세요.");
const pOpen=condSet.addComponentProperty("Show source","BOOLEAN",false);
for (const c of condSet.children){
  c.findOne(n=>n.name==="Title").componentPropertyReferences={characters:pT};
  c.findOne(n=>n.name==="Reason").componentPropertyReferences={characters:pR};
  c.findOne(n=>n.name==="Source").componentPropertyReferences={characters:pS};
  c.findOne(n=>n.name==="Source Quote").componentPropertyReferences={visible:pOpen};
  const h=c.findOne(n=>n.name==="How"); if(h) h.componentPropertyReferences={characters:pH};
}
condSet.description="상세 시트의 조건 순차 판정 한 줄. 왼쪽 색 띠 = 판정. CHECK는 확인 방법 + '확인했어요' 버튼. Show source로 원문 근거 펼침.";

// ---- 상세 시트 빌더 ----
function sectionTitle(p,s){ fillW(p,txt(s,13,"Bold","muted")); }
function sheet(name,x,b,opts){
  const outer=AL("VERTICAL",{name,paddingTop:44}); outer.resize(390,100); outer.counterAxisSizingMode="FIXED"; outer.primaryAxisSizingMode="AUTO";
  outer.fills=[{type:"SOLID",color:{r:0.1,g:0.12,b:0.14},opacity:0.45}];
  sec.appendChild(outer); outer.x=x; outer.y=520;
  const panel=AL("VERTICAL",{name:"Sheet Panel",itemSpacing:18,paddingTop:10,paddingBottom:28,paddingLeft:24,paddingRight:24}); panel.fills=[paint("surface")];
  panel.topLeftRadius=20; panel.topRightRadius=20; fillW(outer,panel);
  const grip=figma.createRectangle(); grip.name="Grip"; grip.resize(40,4); grip.cornerRadius=2; grip.fills=[paint("line")]; panel.appendChild(grip); grip.layoutAlign="CENTER";
  // 헤드
  const head=AL("HORIZONTAL",{name:"Head",itemSpacing:10}); head.counterAxisAlignItems="MIN";
  const ht=AL("VERTICAL",{name:"Title",itemSpacing:4}); ht.appendChild(txt(b.name,20,"Bold","text",230));
  const ag=AL("HORIZONTAL",{name:"Agency",itemSpacing:6}); ag.counterAxisAlignItems="CENTER"; ag.appendChild(txt(b.agency,13,"Regular","muted"));
  const sm=AL("HORIZONTAL",{name:"Sample",paddingLeft:6,paddingRight:6}); sm.cornerRadius=6; sm.fills=[paint("surface-2")]; sm.appendChild(txt("샘플 데이터",11,"Medium","muted")); ag.appendChild(sm);
  ht.appendChild(ag); head.appendChild(ht); ht.layoutGrow=1;
  head.appendChild(badge(b.overall,`${ICON[b.overall]} ${b.overall_text}`));
  head.appendChild(txt("✕",16,"Medium","muted"));
  fillW(panel,head);
  fillW(panel,txt(b.summary,14,"Regular","text",W));
  // 실질 수혜자
  const who=AL("VERTICAL",{name:"Recipient",itemSpacing:10}); sectionTitle(who,"누가, 어떻게 받나요");
  const call=AL("VERTICAL",{name:"Callout",paddingTop:12,paddingBottom:12,paddingLeft:14,paddingRight:14}); call.cornerRadius=12; call.fills=[paint("surface-2")];
  const ct=txt(`이 혜택의 실질 수혜자는 ${b.recipient.who}이며, ${b.recipient.payment} 방식이에요.`,14,"Medium","text",W-28); call.appendChild(ct); ct.layoutSizingHorizontal="FILL"; fillW(who,call);
  for (const [k,val] of [["금액",b.recipient.amount],["받는 방법",b.recipient.how_received]]){
    const r=AL("VERTICAL",{name:k,itemSpacing:2,paddingTop:10,paddingBottom:10,paddingLeft:14,paddingRight:14}); r.cornerRadius=12; r.fills=[paint("surface-2")];
    r.appendChild(txt(k,12,"Regular","muted")); const vt=txt(val,14,"Bold","text",W-28); r.appendChild(vt); vt.layoutSizingHorizontal="FILL"; fillW(who,r);
  }
  fillW(panel,who);
  const nt=AL("HORIZONTAL",{name:"Notice",paddingTop:8,paddingBottom:8,paddingLeft:12,paddingRight:12}); nt.cornerRadius=10; nt.fills=[paint("surface-2")];
  const ntt=txt("ⓘ 최종 수급 자격은 해당 기관의 심사로 결정돼요. 이 화면은 공고문 조건과 입력하신 정보를 비교한 결과예요.",12,"Medium","muted",W-24); nt.appendChild(ntt); ntt.layoutSizingHorizontal="FILL"; fillW(panel,nt);
  // 조건 순차 판정
  const cl=AL("VERTICAL",{name:"Conditions",itemSpacing:10}); sectionTitle(cl,"조건 순차 판정 (공고문 순서)");
  b.results.forEach((c,i)=>{
    const st=c.verdict==="FAIL"?"FAIL":c.verdict==="PASS"?"PASS":"CHECK";
    const it=v(condSet,`Status=${st}`).createInstance();
    const props={[pT]:`${c.no}번 조건 · ${c.label}`,[pR]:(c.verdict==="PASS"?`${c.no}번 조건에 부합해요. `:"")+c.reason,[pS]:`“${c.source_text}”`,[pOpen]:i===opts.openSource};
    if(st==="CHECK") props[pH]=`확인 방법: ${c.how_to_check||"공식 사이트에서 확인해주세요."}`;
    it.setProperties(props);
    if(st==="CHECK" && b.overall==="FAIL"){ const cf=it.findOne(n=>n.name==="Confirm"); if(cf) cf.visible=false; } // 미충족 혜택에는 확인 버튼 없음
    const bd=it.findOne(n=>n.type==="INSTANCE"); if(bd) bd.setProperties({"Label#8:0":`${ICON[c.verdict]} ${c.verdict_text}`});
    fillW(cl,it);
  });
  const tot=AL("HORIZONTAL",{name:"Total",paddingTop:12,paddingBottom:12,paddingLeft:14,paddingRight:14}); tot.cornerRadius=12;
  const tc=b.overall==="FAIL"?"fail":b.overall==="PASS"?"pass":"check"; tot.fills=[paint(tc+"-bg")];
  const tt=txt(`종합 결과: ${b.overall_reason}`,14,"Bold",tc,W-28); tot.appendChild(tt); tt.layoutSizingHorizontal="FILL"; fillW(cl,tot);
  fillW(panel,cl);
  if (b.check_items.length){
    const ck=AL("VERTICAL",{name:"Check Items",itemSpacing:6}); sectionTitle(ck,"직접 확인해야 할 조건");
    for (const c of b.check_items) fillW(ck,txt(`• ${c.no}번 · ${c.label}\n  ${c.how_to_check}`,14,"Regular","text",W));
    fillW(panel,ck);
  }
  if (b.alternatives.length){
    const al=AL("VERTICAL",{name:"Alternatives",itemSpacing:10,paddingTop:14,paddingBottom:14,paddingLeft:14,paddingRight:14}); al.cornerRadius=14; al.fills=[paint("pass-bg")];
    fillW(al,txt(`대신 받을 수 있는 혜택 ${b.alternatives.length}개가 있어요`,15,"Bold","pass"));
    for (const a of b.alternatives){
      const card=AL("VERTICAL",{name:"Alt Card",itemSpacing:6,paddingTop:12,paddingBottom:12,paddingLeft:14,paddingRight:14}); card.cornerRadius=12; card.fills=[paint("surface")]; card.strokes=[paint("line")];
      const m=AL("HORIZONTAL",{name:"Meta",itemSpacing:6}); m.primaryAxisAlignItems="SPACE_BETWEEN"; m.counterAxisAlignItems="CENTER";
      m.appendChild(txt(a.agency,12,"Regular","muted")); m.appendChild(badge(a.overall,`${ICON[a.overall]} ${a.overall_text}`)); fillW(card,m);
      fillW(card,txt(a.name,16,"Bold","text",W-56)); fillW(card,txt(a.text,13,"Regular","muted",W-56));
      fillW(al,card);
    }
    fillW(panel,al);
  }
  if (b.overall!=="FAIL"){
    const inf=AL("VERTICAL",{name:"Input Fields",itemSpacing:4}); sectionTitle(inf,"신청 시 입력할 정보");
    for (const f of b.input_fields) fillW(inf,txt(`• ${f}`,14,"Regular","text",W)); fillW(panel,inf);
    const docs=AL("VERTICAL",{name:"Documents"}); sectionTitle(docs,"제출 서류와 발급처"); docs.itemSpacing=6;
    const tbl=AL("VERTICAL",{name:"Table"}); tbl.strokes=[paint("line")]; tbl.cornerRadius=10; tbl.clipsContent=true;
    const row=(a,bb,head,link)=>{const r=AL("HORIZONTAL",{name:head?"Head Row":"Row",itemSpacing:10,paddingTop:9,paddingBottom:9,paddingLeft:12,paddingRight:12});
      r.fills=[paint(head?"surface-2":"surface")]; r.strokes=[paint("line")]; r.strokeTopWeight=head?0:1; r.strokeBottomWeight=0; r.strokeLeftWeight=0; r.strokeRightWeight=0;
      const ta=txt(a,13,head?"Bold":"Regular","text",150); r.appendChild(ta); ta.layoutGrow=1; r.appendChild(txt(bb,13,head?"Bold":"Regular",link?"brand":"text",150)); fillW(tbl,r);};
    row("서류","발급처",true); for (const dd of b.documents) row(dd.name,dd.issuer,false,!!dd.url);
    fillW(docs,tbl); fillW(panel,docs);
    const sp=AL("VERTICAL",{name:"Steps",itemSpacing:10}); sectionTitle(sp,`단계별 신청 방법 (${b.apply_site} 기준)`);
    b.steps.forEach((s,i)=>{ const r=AL("HORIZONTAL",{name:`Step ${i+1}`,itemSpacing:10}); r.counterAxisAlignItems="MIN";
      const n=AL("HORIZONTAL",{name:"No"}); n.resize(26,26); n.primaryAxisSizingMode="FIXED"; n.counterAxisSizingMode="FIXED"; n.primaryAxisAlignItems="CENTER"; n.counterAxisAlignItems="CENTER"; n.cornerRadius=13; n.fills=[paint("brand")];
      n.appendChild(txt(String(i+1),13,"Bold","brand-ink")); r.appendChild(n); const st=txt(s,14,"Regular","text",W-36); r.appendChild(st); st.layoutGrow=1; fillW(sp,r); });
    fillW(panel,sp);
    const pd=AL("VERTICAL",{name:"Period",itemSpacing:4}); sectionTitle(pd,"신청 기간");
    fillW(pd,txt(`연중 상시 신청 · ${b.period.note||""}`,14,"Regular","text",W)); fillW(panel,pd);
    const ap=AL("VERTICAL",{name:"Apply",itemSpacing:8,paddingTop:14,paddingBottom:14,paddingLeft:14,paddingRight:14}); ap.cornerRadius=14; ap.fills=[paint("surface-2")];
    fillW(ap,btn("primary",`신청하러 가기 · ${b.apply_site} ↗`));
    fillW(ap,txt("개인정보 보호를 위해 대리 신청은 하지 않아요. 공식 사이트로 이동만 도와드려요.",12,"Regular","muted",W-28));
    fillW(panel,ap);
  }
  fillW(panel,txt(`출처: ${b.source}`,11,"Regular","muted",W));
  return outer;
}
const A=sheet("Mobile · 혜택 상세 시트 (조건부 가능 → 신청 안내)",100,DATA.pass,{openSource:4});
const B=sheet("Mobile · 혜택 상세 시트 (미충족 → 대안)",540,DATA.fail,{openSource:5});

const counts={}; for (const n of sec.findAll(()=>true)) counts[n.type]=(counts[n.type]||0)+1;
return {section:sec.id, condSet:condSet.id, sheetPass:A.id, sheetFail:B.id, hPass:Math.round(A.height), hFail:Math.round(B.height), counts};
