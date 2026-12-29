'use strict';
// Convert bt/1 actions into notated beats without retriggering sustained notes.
const assert = require('node:assert/strict');
const {model: m} = require(process.env.NODE_PATH ? require('node:path').join(process.env.NODE_PATH,'@coderline/alphatab') : '@coderline/alphatab');
const midi = n => Number.isInteger(n) && n >= 0 && n <= 127;
const shortText = (s, where) => {
  assert(typeof s === 'string' && !s.includes(']]>') && !/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(s), where + ' invalid GP text');
  return s;
};

const values = [];
for (const duration of [1, 2, 4, 8, 16, 32, 64, 128]) {
  const d = 3840 / duration;
  values.push({duration,d,dots:0}, {duration,d:d*2/3,dots:0,triplet:true});
  if (duration <= 64) values.push({duration,d:d*1.5,dots:1});
}
values.sort((a,b)=>b.d-a.d);

// A bar can mix binary notes and triplets. Minimise ties and favour pulse boundaries.
// No nearest-note rounding: an unrepresentable boundary must identify the source.
function spell(gap, at, pulse, where) {
  const exact = values.find(x=>x.d===gap);
  if (exact) return [exact];
  const best = new Map([[gap,{cost:0}]]);
  for (let pos=gap-10; pos>=0; pos-=10) {
    for (const v of values) {
      const tail = best.get(pos+v.d);
      if (!tail) continue;
      const cost = 10 + tail.cost + (v.triplet ? 2 : 0) +
        ((at+pos) % Math.min(pulse,v.d) ? 1 : 0);
      if (!best.has(pos) || cost<best.get(pos).cost) best.set(pos,{cost,v});
    }
  }
  assert(best.has(0), where+' unsupported GP duration '+gap+' ticks');
  const out=[];
  for (let pos=0; pos<gap; pos+=best.get(pos).v.d) out.push(best.get(pos).v);
  return out;
}

// Standalone spelling can put a binary value between members of a triplet.
// If the same gap also closes an open group, prefer that ordering without
// introducing more ties. Never move an onset, chord edge or barline.
const triplets=values.filter(v=>v.triplet);
const spans=new Set(triplets.map(v=>3*v.d));
function groupSpelling(gap,at,pulse,where,open) {
  const parts=spell(gap,at,pulse,where);
  if (!open || parts[0].triplet || !parts.some(v=>v.triplet)) return parts;
  for (const first of triplets) {
    const rest=gap-first.d;
    if (!spans.has(open+first.d) || rest<30 || rest%30) continue;
    const tail=spell(rest,at+first.d,pulse,where);
    if (tail.length<parts.length && tail.every(v=>!v.triplet)) return [first,...tail];
  }
  return parts;
}

// GPIF permits a start, two points at the same middle height and an end.
// Crop to this tied fragment; encode the arrival as the end for a held bend,
// since readers often flatten middle points on monotone curves.
function bendPoints(e, at, d) {
  const x0=(at-e.t)/e.d, x1=(at+d-e.t)/e.d;
  const sourcePeak=Math.max(...e.bend.map(([,y])=>y));
  const curve=e.bendTarget && sourcePeak>0
    ? e.bend.map(([x,y])=>[x,y*e.bendTarget/sourcePeak]) : e.bend;
  if (e.bendTiming) {
    const timing=e.bendTiming;
    const peak=Math.round(2*Math.max(...curve.map(p=>p[1])));
    assert(d===e.d && [2,4].includes(timing.length) && timing.every((v,i)=>
      Number.isInteger(v) && v>=0 && v<=60 && (!i || v>timing[i-1])),
      e.id+' explicit bend timing needs one unsplit note and 2 or 4 ascending positions');
    return timing.map((v,i)=>[v,i===0 || i===3 ? 0 : peak]);
  }
  function sample(t) {
    const i=curve.findIndex(([x])=>x>=t);
    if (i<0) return curve.at(-1)[1];
    if (!i) return curve[0][1];
    const [x,y]=curve[i-1], [u,v]=curve[i];
    return y+(v-y)*(t-x)/(u-x);
  }
  const points=[[x0,sample(x0)],...curve.filter(([x])=>x>x0 && x<x1),[x1,sample(x1)]]
    .map(([x,y])=>[Math.round((x-x0)/(x1-x0)*60), Math.round(y*2)]);
  const first=points[0], last=points.at(-1);
  const peak=Math.max(...points.map(p=>p[1]));
  if (!peak) return null;
  if (peak>Math.max(first[1],last[1])) {
    const top=points.filter(p=>p[1]===peak);
    return [first,top[0],top.at(-1),last];
  }
  if (first[1]===last[1]) return [first,last];
  const begin=points[points.findIndex(p=>p[1]!==first[1])-1];
  const end=points[points.findLastIndex(p=>p[1]!==last[1])+1];
  assert(begin[0]<end[0],e.id+' GP bend too short');
  return [begin,end];
}

// A partial chord tied into the next beat can
// attach to a different drum on import. Give each hit one note and leave its
// sounding duration in the master. Never stretch a hit or cross another onset.
function spellDrums(items,bars,changes) {
  const groups=new Map();
  for (const item of items) {
    if (!groups.has(item.start)) groups.set(item.start,[]);
    groups.get(item.start).push(item);
  }
  const starts=[...groups.keys()].sort((a,b)=>a-b);
  let bar=0;
  for (const [i,t] of starts.entries()) {
    while (bars[bar].t+bars[bar].ticks<=t) bar++;
    const hits=groups.get(t);
    const gap=Math.min(starts[i+1]??Infinity,bars[bar].t+bars[bar].ticks)-t;
    const limit=Math.min(gap,...hits.map(it=>it.end-t));
    // The smallest rest values are 20 and 30 ticks. Every multiple of 10
    // from 20 onward can be written, but a leftover 10 cannot.
    const value=values.find(({d})=>d<=limit && gap%10===0 && gap-d!==10);
    assert(value,hits[0].event.id+' m.'+(bar+1)+' unsupported GP drum duration at '+t);
    for (const item of hits) {
      if (item.end===t+value.d) continue;
      const {id,track}=item.event;
      changes.push({id,track,t,sourceTicks:item.end-t,gpTicks:value.d});
      item.end=t+value.d;
    }
  }
}

// Hidden slots keep the same sounding pitch tied on non-TAB staves when a chord
// changes. AlphaTab's automatic assignment can otherwise move a sustained note.
function assignSlots(staff, part) {
  const {items,slots}=staff;
  const held=new Map(), legato=new Map();
  for (const item of [...items].sort((a,b)=>a.start-b.start || b.n-a.n)) {
    const {event:e,start,end,n}=item;
    if (part.drums) {
      assert(n>=35 && n<=81,e.id+' unsupported GM drum '+n);
      item.slot=n;
    } else if (part.tab) {
      assert(Number.isInteger(e.string) && e.string>=1 && e.string<=slots.length &&
        Number.isInteger(e.fret) && e.fret>=0 && e.fret<=24 &&
        n===slots[slots.length-e.string]+e.fret,e.id+' tuning/string/fret mismatch at '+start);
      item.slot=e.string-1;
    } else {
      item.slot=slots.findIndex((open,i)=>open<=n && n-open<=24 && (held.get(i)??0)<=start);
      if (item.slot===-1) {
        assert(slots.length<10,e.id+' too many simultaneous voices for GP at '+start);
        item.slot=slots.length;
        slots.push(Math.max(0,n-7));
      }
    }
    assert((held.get(item.slot)??0)<=start,e.id+' overlapping string/drum '+part.id+' tick '+start);
    const from=legato.get(item.slot);
    if (from) {
      assert(from.end===start && from.event.fret!==e.fret && !from.event.dead && !e.dead,
        from.event.id+' legatoToNext needs consecutive pitched notes at different frets on the same string');
      item.legatoFrom=from.event.id;
      legato.delete(item.slot);
    }
    if (e.legatoToNext) legato.set(item.slot,item);
    held.set(item.slot,end);
  }
  for (const item of legato.values()) assert.fail(item.event.id+' legatoToNext missing destination on same string');
}

const dynamic=v=>Math.max(0,Math.min(7,Math.round((v-15)/16)));
function splitBeats(staff, part, bars) {
  assignSlots(staff,part);
  const edges=new Set(), starts=new Map();
  for (const item of staff.items) {
    edges.add(item.start); edges.add(item.end);
    if (!starts.has(item.start)) starts.set(item.start,[]);
    starts.get(item.start).push(item);
  }
  for (const bar of bars) edges.add(bar.t+bar.ticks);
  // A single GPIF bend cannot dip then rise again. Split isolated bends
  // at written binary valleys only. A tie preserves the single attack.
  for (const item of staff.items) {
    const e=item.event;
    if (!item.nativeBend || e.bendTiming || e.staccato || e.dead || e.palmMute ||
        staff.items.some(other=>other!==item && other.start<item.end && item.start<other.end)) continue;
    const turns=e.bend.filter((p,i,a)=>!i || p[1]!==a[i-1][1]);
    for (let i=1;i<turns.length-1;i++) {
      const [pos,y]=turns[i];
      const t=e.t+pos*e.d;
      if (turns[i-1][1]>y && turns[i+1][1]>y && t%120===0 && e.t%120===0 && e.d%120===0)
        edges.add(t);
    }
  }
  const boundaries=[...edges].sort((a,b)=>a-b);
  let next=0, active=[], dynamics=m.DynamicValue.MF;
  return bars.map((bar,i)=>{
    const beats=[];
    let t=bar.t, open=0;
    const pulse=3840/bar.den*(bar.den===8 && bar.num%3===0 ? 3:1);
    while (t<bar.t+bar.ticks) {
      active=active.filter(it=>it.end>t);
      const attacks=starts.get(t)??[];
      active.push(...attacks);
      if (attacks.length) dynamics=dynamic(Math.max(...attacks.map(it=>it.event.v)));
      while (boundaries[next]<=t) next++;
      const tag=part.id+' m.'+(i+1)+' tick '+t+' '+active.map(x=>x.event.id).join(',');
      const gap=boundaries[next]-t;
      const grouping=active.some(it=>it.nativeBend)||part.drums && active.length?0:open;
      for (const rhythm of groupSpelling(gap,t-bar.t,pulse,tag,grouping)) {
        open=rhythm.triplet?open+rhythm.d:0;
        if (spans.has(open)) open=0;
        const notes=active.map(item=>{
          const e=item.event;
          const tie=item.start<t, last=t+rhythm.d===item.end;
          const bend=item.nativeBend ? bendPoints(e,t,rhythm.d) : null;
          return {item,tie,last,bend,
            staccato:t===e.t && !!e.staccato,
            legatoToNext:last && !!e.legatoToNext,
            legatoFrom:!tie ? item.legatoFrom : undefined,
            slide:last && e.slide ? (e.slide==='up'?m.SlideOutType.OutUp:m.SlideOutType.OutDown) : m.SlideOutType.None,
            accent:t===e.t && e.accent ? m.AccentuationType.Normal:m.AccentuationType.None};
        });
        const lyrics=notes.filter(x=>x.item.event.t===t && x.item.event.lyric).map(x=>x.item.event.lyric);
        assert(lyrics.length<=1,tag+' simultaneous lyrics need separate tracks');
        const slur=notes.some(x=>x.last && x.item.slur);
        assert(!slur || notes.length===1,tag+' ambiguous legato across voices');
        beats.push({...rhythm,t,notes,lyrics,slur,dynamics});
        t+=rhythm.d;
      }
    }
    return beats;
  });
}

// One Dynamic per beat. Keep cymbals above bass drum on the same staff.
// In each bar, group snare with the line that loses fewer dynamic steps.
// Spell each voice independently so rests do not mirror every other hit.
const cymbals=new Set([42,44,46,49,51,52,53,55,57,59]);
function voicePlan(staff,part,bars) {
  const single=splitBeats(staff,part,bars);
  if (!part.drums) return single.map(beats=>[beats]);
  staff.single=single.map(beats=>[beats]);
  const upperItems=new Set();
  const separate=single.map(beats=>{
    const upper=(x,snare)=>cymbals.has(x.item.n) || snare && [37,38,40].includes(x.item.n);
    function loss(snare) {
      let sum=0;
      for (const b of beats) for (const x of b.notes) {
        const peers=snare===null?b.notes:b.notes.filter(y=>upper(y,snare)===upper(x,snare));
        sum+=Math.max(...peers.map(y=>dynamic(y.item.event.v)))-dynamic(x.item.event.v);
      }
      return sum;
    }
    const down=loss(false), up=loss(true);
    if (Math.min(down,up)>=loss(null)) return false;
    for (const b of beats) for (const x of b.notes)
      if (upper(x,up<down)) upperItems.add(x.item);
    return true;
  });
  if (!separate.some(Boolean)) return staff.single;
  const layers=[true,false].map(upper=>
    splitBeats({...staff,items:staff.items.filter(item=>upperItems.has(item)===upper)},part,bars));
  return single.map((beats,k)=>separate[k]?layers.map(layer=>layer[k]):[beats]);
}

function prepare(input) {
  assert(input.schema==='bt/1' && input.ppq===960,'GP requires bt/1, ppq=960');
  assert(input.bars.length && input.tracks.length,'empty GP score');
  assert(Number.isInteger(input.key) && Math.abs(input.key)<=7,'invalid key');
  const meta={title:input.title,artist:input.artist??'',subTitle:input.edition??'',tab:input.transcriber??''};
  for (const [k,v] of Object.entries(meta)) shortText(v,k);
  let total=0;
  const warnings=[];
  const bars=input.bars.map((bar,i)=>{
    const {num,den,ticks,bpm}=bar;
    const full=3840*num/den;
    const tag='m.'+(i+1);
    assert(Number.isInteger(num) && num>0 && num<=64 && [1,2,4,8,16,32,64].includes(den) &&
      Number.isInteger(ticks) && ticks>0 && (ticks===full || (!i && ticks<full)),tag+' invalid GP meter or bar length');
    assert(Number.isFinite(bpm) && bpm>=1,tag+' invalid BPM');
    if (!Number.isInteger(bpm)) warnings.push(tag+' GP tempo rounded to '+Math.round(bpm)+' BPM from '+bpm);
    const t=total; total+=ticks;
    return {...bar,t,bpm:Math.round(bpm),pickup:ticks<full,label:shortText(bar.label??'',tag)};
  });
  const channels=Array.from({length:16},(_,i)=>i).filter(i=>i!==9);
  const parts=input.tracks.map(tr=>{
    const drums=tr.kind==='drums', tab=['guitar','bass'].includes(tr.kind);
    const tuning=tr.tuning??[];
    assert(drums || tab || ['voice','keys'].includes(tr.kind),tr.id+' unsupported kind');
    assert(!tab || (tuning.length && tuning.every(midi)),tr.id+' missing tuning');
    assert(midi(tr.program),tr.id+' invalid program');
    shortText(tr.name,tr.id);
    const clefs=drums?[m.Clef.Neutral]:tr.kind==='bass'?[m.Clef.F4]:
      tr.kind==='keys'?[m.Clef.G2,m.Clef.F4]:[m.Clef.G2];
    const staves=clefs.map(clef=>({clef,items:[],slots:tab?[...tuning]:drums?[]:
      clef===m.Clef.F4?[43,38,33,28,23]:[64,59,55,50,45,40]}));
    const channel=drums?9:channels.shift();
    assert(channel!==undefined,tr.id+' too many pitched MIDI channels');
    return {...tr,drums,tab,tuning,channel,staves};
  });
  const byId=new Map(parts.map(p=>[p.id,p]));
  assert(byId.size===parts.length,'duplicate track ID');
  for (const p of parts) p.secondary=p.tab && channels.length?channels.shift():p.channel;
  const ids=new Set();
  for (const e of input.events) {
    const p=byId.get(e.track);
    const tag=e.id+' '+e.track+' tick '+e.t;
    assert(p && e.id && !ids.has(e.id),tag+' duplicate ID or unknown track');
    ids.add(e.id);
    assert(Number.isInteger(e.t) && e.t>=0 && Number.isInteger(e.d) && e.d>0 && e.t+e.d<=total &&
      midi(e.n) && midi(e.v) && e.v>0,tag+' invalid event');
    if (e.lyric) shortText(e.lyric,tag);
    if (e.slide) assert(['up','down'].includes(e.slide),tag+' invalid slide');
    if ('ghost' in e) assert(p.drums && typeof e.ghost==='boolean',tag+' ghost requires a drum boolean');
    let nativeBend=false;
    if (p.tab && e.bend?.length && !e.slide) {
      assert(e.bend.every(([x,y],i)=>Number.isFinite(x) && Number.isFinite(y) && x>=0 && x<=1 &&
        (!i || x>e.bend[i-1][0])),tag+' invalid bend');
      const target=e.bendTarget??Math.max(...e.bend.map(([,y])=>y));
      nativeBend=(p.kind==='guitar' || !!e.bendTiming || !!e.bendTarget) && e.bend.every(([,y])=>y>=0)
        && e.bend.some(([,y])=>y>0) && target<=6 && target>=0.25;
      if (!nativeBend) warnings.push(tag+' continuous pitch retained in source, no GP bend');
    }
    if ('hand' in e) assert(p.kind==='keys' && ['L','R'].includes(e.hand),tag+' invalid hand');
    for (const f of ['staccato','legatoToNext'])
      if (f in e) assert(typeof e[f]==='boolean',tag+' invalid '+f);
    if (e.legatoToNext) assert(p.tab,tag+' legatoToNext requires guitar or bass');
    const left=p.kind==='keys' && (e.hand ? e.hand==='L' : e.n<60);
    const staff=p.staves[left?1:0];
    const targets=e.targets??[[0,e.n]];
    if (p.drums || e.legatoToNext) assert(targets.length===1,tag+' requires a single target');
    assert.deepEqual(targets[0],[0,e.n],tag+' wrong first target');
    for (const [j,[offset,n]] of targets.entries()) {
      const stop=targets[j+1]?.[0]??e.d;
      assert(Number.isInteger(offset) && offset<stop && stop<=e.d && midi(n),tag+' invalid target '+j);
      staff.items.push({event:e,start:e.t+offset,end:e.t+stop,n,j,slur:j+1<targets.length,nativeBend});
    }
  }
  const drumDurations=[];
  for (const p of parts) for (const staff of p.staves) {
    if (p.drums) spellDrums(staff.items,bars,drumDurations);
    staff.bars=voicePlan(staff,p,bars);
  }
  if (drumDurations.length) warnings.push(drumDurations.length+' drum durations shortened in GP notation. See drumDurations for original and engraved ticks.');
  return {input,meta,bars,parts,warnings,drumDurations};
}

module.exports={prepare,bendPoints};
