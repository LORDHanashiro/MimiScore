'use strict';
// node gp.cjs INPUT.json OUTPUT.gp REPORT.json [--verify]
// Reports are new files even during verification. Existing scores are read-only.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createHash}=require('node:crypto');
const a=require(process.env.NODE_PATH ? require('node:path').join(process.env.NODE_PATH,'@coderline/alphatab') : '@coderline/alphatab');
const m=a.model;
const {prepare,bendPoints}=require('./gp-plan.cjs');
const {unpack,checkRaw,instrumentTypes,bendOffset,singleVoice}=require('./gp-container.cjs');
const hash=data=>createHash('sha256').update(data).digest('hex');

function drumMap(staff,track) {
  // Resolve GM numbers through alphaTab's own articulation table, not track indices.
  const pitches=[...new Set(staff.items.map(x=>x.n))];
  if (!pitches.length) pitches.push(38);
  const tex='\\tempo 120 . \\track "GM" "GM" \\instrument percussion '+pitches.join(' ');
  track.percussionArticulations=a.importer.ScoreLoader.loadAlphaTex(tex).tracks[0].percussionArticulations;
  const map=new Map(track.percussionArticulations.map((art,i)=>[art.outputMidiNumber,i]));
  for (const n of pitches) assert(map.has(n),'unsupported GM percussion '+n);
  return map;
}

function render(plan) {
  // AlphaTex resets alphaTab's shared serialization counters. Resolve drum
  // articulations before assigning any IDs to bars, beats or notes.
  const drums=new Map();
  for (const part of plan.parts.filter(p=>p.drums)) {
    const tr=new m.Track();
    const map=drumMap(part.staves[0],tr);
    drums.set(part,{map,articulations:tr.percussionArticulations});
  }
  const score=Object.assign(new m.Score(),plan.meta);
  const settings=new a.Settings();
  for (const [index,bar] of plan.bars.entries()) {
    const mb=Object.assign(new m.MasterBar(),{
      timeSignatureNumerator:bar.num,timeSignatureDenominator:bar.den,isAnacrusis:bar.pickup
    });
    if (bar.bpm!==plan.bars[index-1]?.bpm)
      mb.tempoAutomations.push(m.Automation.buildTempoAutomation(false,0,bar.bpm,2));
    if (bar.label) mb.section=Object.assign(new m.Section(),{marker:'',text:bar.label});
    score.addMasterBar(mb);
  }
  for (const p of plan.parts) {
    const track=new m.Track();
    score.addTrack(track);
    track.name=p.name;
    track.shortName=Array.from(p.name).slice(0,5).join('');
    Object.assign(track.playbackInfo,{program:p.program,volume:11,primaryChannel:p.channel,secondaryChannel:p.secondary});
    for (const [j,s] of p.staves.entries()) {
      const staff=new m.Staff();
      track.addStaff(staff);
      staff.showStandardNotation=true;
      staff.showTablature=p.tab;
      staff.displayTranspositionPitch=p.tab?-12:0;
      staff.isPercussion=p.drums;
      staff.stringTuning.tunings=p.tab?[...s.slots].reverse():s.slots.slice();
      const drum=drums.get(p)?.map;
      if (drum) track.percussionArticulations=drums.get(p).articulations;
      const twoVoices=s.bars.some(layers=>layers.length===2);
      for (const [k,layers] of s.bars.entries()) {
        const bar=new m.Bar();
        staff.addBar(bar);
        bar.clef=s.clef;
        bar.keySignature=plan.input.key;
        for (const [v,beats] of layers.entries()) {
          const voice=new m.Voice();
          bar.addVoice(voice);
          for (const r of beats) {
            const beat=new m.Beat();
            voice.addBeat(beat);
            if (!j && !k && !v && !beat.index)
              beat.automations.push(m.Automation.buildInstrumentAutomation(false,0,p.program));
            beat.duration=r.duration;
            beat.dots=r.dots;
            if (r.triplet) { beat.tupletNumerator=3; beat.tupletDenominator=2; }
            beat.dynamics=r.dynamics;
            if (r.lyrics.length) beat.lyrics=r.lyrics.slice();
            beat.isLegatoOrigin=r.slur;
            for (const x of r.notes) {
              const {item}=x, e=item.event;
              const n=new m.Note();
              if (p.drums) n.percussionArticulation=drum.get(item.n);
              else {
                n.string=s.slots.length-item.slot;
                n.fret=p.tab?e.fret:item.n-s.slots[item.slot];
              }
              n.dynamics=beat.dynamics;
              n.isTieDestination=x.tie;
              n.isPalmMute=!!e.palmMute;
              n.isDead=!!e.dead;
              n.isGhost=!!e.ghost;
              n.isStaccato=x.staccato;
              n.isHammerPullOrigin=x.legatoToNext;
              n.accentuated=x.accent;
              n.slideOutType=x.slide;
              if (x.bend) {
                n.bendType=x.bend.length===4?m.BendType.BendRelease:m.BendType.Bend;
                for (const [pos,height] of x.bend) n.addBendPoint(new m.BendPoint(pos,height));
              }
              beat.addNote(n);
            }
          }
        }
        // alphaTab chains voice indices across measures. Empty slots are
        // omitted from GPIF, with no printed rest or extra sounding notes.
        if (twoVoices && layers.length===1) {
          const empty=new m.Voice();
          bar.addVoice(empty);
          empty.addBeat(Object.assign(new m.Beat(),{isEmpty:true}));
        }
      }
    }
  }
  score.finish(settings);
  return Buffer.from(new a.exporter.Gp7Exporter().export(score,settings));
}

function same(actual,expected,field) {
  try { assert.deepEqual(actual,expected); }
  catch {
    const error=new Error(field+' expected '+JSON.stringify(expected)+', got '+JSON.stringify(actual));
    error.difference={field,expected,actual};
    throw error;
  }
}

// Observe alphaTab's own scheduling of the decoded score, separately from
// the notation check. No MIDI file is written or GP8 playback inferred.
function playback(plan,score,rows) {
  const played=new Map(), wheels=new Map(), review=[];
  const key=(i,t,n)=>[i,t,n].join('/');
  class Monitor extends a.midi.AlphaSynthMidiFileHandler {
    addNoteBend(i,t,channel,n,value) {
      const id=key(i,channel,n);
      if (!wheels.has(id)) wheels.set(id,[]);
      const wheel=a.midi.MidiFileGenerator.getPitchWheel;
      wheels.get(id).push([t+this.tickShift,(value-wheel(0))/(wheel(2)-wheel(0))]);
    }
    addNote(i,t,d,n,v,channel) {
      const id=key(i,t+this.tickShift,n);
      if (!played.has(id)) played.set(id,[]);
      played.get(id).push({alphaTicks:d,alphaVelocity:v,channel});
    }
  }
  new a.midi.MidiFileGenerator(score,null,new Monitor(new a.midi.MidiFile())).generate();
  const tracks=new Map(plan.parts.map((p,i)=>[p.id,i]));
  const occurrences=new Map();
  for (const row of rows.values()) for (const n of row.notes) if (!n.tie) {
    const k=key(tracks.get(row.track),n.t,n.n);
    occurrences.set(k,(occurrences.get(k)??0)+1);
  }
  for (const e of plan.input.events) {
    const i=tracks.get(e.track), notes=rows.get(e.id).notes;
    const at={id:e.id,track:e.track,bar:notes[0].bar,t:e.t,n:e.n};
    const flag=(reason,extra={})=>review.push({...at,reason,...extra});
    if (e.slide) flag('slideOut',{direction:e.slide,curveInMaster:!!e.bend?.length});
    if (e.bend?.length && !notes.some(n=>n.bend)) flag('curveNotEncoded');
    if (e.sweep?.length) flag('sweepNotEncoded');
    for (const n of notes.filter(n=>!n.tie)) {
      const id=key(i,n.t,n.n), list=played.get(id)??[];
      if (occurrences.get(id)!==1 || list.length!==1) {
        flag('unresolvedPlayback',{bar:n.bar,t:n.t,n:n.n,expected:occurrences.get(id),played:list.length});
        continue;
      }
      const {channel,...scheduled}=list[0];
      Object.assign(n,scheduled);
      if (e.slide || e.bend?.length) {
        const values=(wheels.get(key(i,channel,n.n))??[])
          .filter(([t])=>t>=n.t && t<=n.t+n.alphaTicks).map(([,v])=>v);
        if (values.length) n.alphaPitch={low:Math.min(...values),high:Math.max(...values)};
      }
      if (n.alphaVelocity!==e.v)
        flag('velocity',{bar:n.bar,t:n.t,n:n.n,masterVelocity:e.v,alphaVelocity:n.alphaVelocity});
    }
    if (e.sweep?.length || e.targets?.length>1 || notes[0].alphaTicks===undefined) continue;
    const capped=e.staccato && !plan.parts[i].drums && !e.dead && !e.bend;
    const value=e.d*Math.min(e.gate??1,capped?0.5:1);
    // Same ties-to-even convention as Python round.
    const masterTicks=Math.max(1,value%2===0.5?Math.floor(value):Math.round(value));
    if (masterTicks!==notes[0].alphaTicks)
      flag('duration',{masterTicks,alphaTicks:notes[0].alphaTicks,staccato:!!e.staccato});
  }
  return review;
}

// Compare turning heights in quarter tones across the whole tied action,
// independently of the fragment encoder. Reversal loss needs human review.
function turns(heights) {
  const distinct=heights.filter((h,i)=>!i || h!==heights[i-1]);
  return distinct.filter((h,i,a)=>!i || i===a.length-1 || (h-a[i-1])*(a[i+1]-h)<0);
}
function bendReview(plan,rows) {
  const issues=[];
  const strings=new Set(plan.parts.filter(p=>p.tab).map(p=>p.id));
  for (const e of plan.input.events) {
    if (!strings.has(e.track) || !e.bend?.length || e.slide) continue;
    const notes=rows.get(e.id).notes;
    const printed=notes.some(n=>n.bend);
    if (e.bendTarget===0 && !printed) continue;
    const peak=Math.max(...e.bend.map(p=>p[1]));
    const scale=e.bendTarget && peak>0?e.bendTarget/peak:1;
    const expected=turns(e.bend.map(([,h])=>Math.round(2*h*scale)));
    const actual=turns(notes.flatMap(n=>n.bend?n.bend.map(p=>p[1]):[0]));
    if (e.bendTarget===0 || JSON.stringify(expected)!==JSON.stringify(actual)) {
      issues.push({id:e.id,track:e.track,bar:notes[0].bar,t:e.t,
        reason:e.bendTarget===0?'legacyBendAgainstZeroTarget':'bendTurnsChanged',
        sourceQuarterTones:expected,gpQuarterTones:actual,curve:e.bend});
    } else {
      // A monotonic two-stage bend can lose a held intermediate pitch
      // without losing a reversal. Verify both interior ends on the GP grid.
      const heightAt=t=>{
        const note=notes.find(x=>x.t<=t && t<x.t+x.d);
        if (!note?.bend) return 0;
        const pts=note.bend, u=(t-note.t)*60/note.d;
        const j=pts.findIndex(([pos])=>pos>=u);
        if (j<0) return pts.at(-1)[1];
        if (j===0) return pts[0][1];
        const [a,y]=pts[j-1], [b,z]=pts[j];
        return y+(z-y)*(u-a)/(b-a);
      };
      for (let k=1;k<e.bend.length;k++) {
        const [a,p]=e.bend[k-1],[b,q]=e.bend[k], level=Math.round(p*scale*2);
        if (p!==q || level===0 || level===Math.round(peak*scale*2)) continue;
        const from=e.t+a*e.d, to=e.t+b*e.d;
        // GP offsets are quantized per tied fragment. Trim one grid unit
        // at either end, then check *constancy*, not just pitch tolerance.
        const tolerance=Math.max(...notes.map(n=>n.d/60));
        const lo=from+tolerance,hi=to-tolerance;
        const checkpoints=[lo,hi];
        for (const n of notes) {
          for (const [u] of [[0],...(n.bend||[]),[60]]) {
            const x=n.t+u*n.d/60;
            if (lo<x && x<hi) checkpoints.push(x-.00001,x);
          }
        }
        if (lo>=hi || checkpoints.some(t=>Math.abs(heightAt(t)-level)>.0001)) {
          issues.push({id:e.id,track:e.track,bar:notes[0].bar,t:e.t,reason:'bendHoldChanged',
                       span:[a,b],sourceQuarterTones:level,curve:e.bend});
          break;
        }
      }
    }
  }
  return issues;
}

function readback(plan,bytes,verify=false) {
  const score=a.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(bytes));
  for (const [field,value] of Object.entries(plan.meta)) same(score[field],value,field);
  same(score.tracks.length,plan.parts.length,'track count');
  same(score.masterBars.length,plan.bars.length,'bar count');
  let bpm;
  const bars=score.masterBars.map((mb,i)=>{
    const tag='m.'+(i+1)+' ', ref=plan.bars[i];
    for (const change of mb.tempoAutomations) {
      same(change.ratioPosition,0,tag+'tempo position');
      bpm=change.value;
    }
    same(bpm,ref.bpm,tag+'BPM');
    same([mb.timeSignatureNumerator,mb.timeSignatureDenominator],[ref.num,ref.den],tag+'meter');
    same(mb.isAnacrusis,ref.pickup,tag+'pickup');
    same(mb.start,ref.t,tag+'start');
    same(mb.section?.text??'',ref.label,tag+'label');
    return {num:mb.timeSignatureNumerator,den:mb.timeSignatureDenominator,t:mb.start,bpm,pickup:mb.isAnacrusis};
  });
  const rows=new Map(plan.input.events.map(e=>[e.id,{id:e.id,track:e.track,source:e.source,notes:[]}]));
  const chain=new Map(), legato=new Map();
  const tracks=[];
  const totals={};
  for (const [i,p] of plan.parts.entries()) {
    const track=score.tracks[i];
    const tag=p.id+' ';
    same(track.name,p.name,tag+'name');
    same(track.playbackInfo.program,p.program,tag+'program');
    same(track.playbackInfo.volume,11,tag+'volume');
    same(track.playbackInfo.balance,8,tag+'balance');
    same(track.staves.length,p.staves.length,tag+'staves');
    const count={events:plan.input.events.filter(e=>e.track===p.id).length,pitches:0,fragments:0,
      ties:0,acrossBar:0,lyrics:0,slurs:0,bends:0,slides:0,dead:0,palmMute:0,accents:0,tripletBeats:0,
      staccato:0,hammerPull:0,ghost:0};
    for (const [j,s] of p.staves.entries()) {
      const st=track.staves[j];
      same(st.isPercussion,p.drums,tag+'drums');
      same(st.showTablature,p.tab,tag+'TAB');
      same(st.showStandardNotation,true,tag+'staff');
      same(st.displayTranspositionPitch,p.tab?-12:0,tag+'display transposition');
      same(st.transpositionPitch,0,tag+'concert transposition');
      if (p.tab) same([...st.tuning].reverse(),p.tuning,tag+'tuning');
      same(st.bars.length,s.bars.length,tag+'bar count');
      for (const [k,layers] of s.bars.entries()) {
        const bar=st.bars[k], base=tag+'staff '+(j+1)+' m.'+(k+1)+' ';
        same(bar.clef,s.clef,base+'clef');
        if (!p.drums) same(bar.keySignature,plan.input.key,base+'key');
        same(bar.voices.slice(layers.length).some(v=>v.beats.some(b=>b.notes.length)),false,base+'extra voice');
        for (const [v,refs] of layers.entries()) {
          same(!!bar.voices[v],true,base+'voice '+(v+1));
          const beats=bar.voices[v].beats;
          for (const [l,r] of refs.entries()) {
            const b=beats[l];
            const at=base+'tick '+r.t+' '+r.notes.map(x=>x.item.event.id).join(',')+' ';
            same(!!b,true,at+'beat');
            same(b.absolutePlaybackStart,r.t,at+'onset');
            same(b.playbackDuration,r.d,at+'duration');
            same(b.hasTuplet,!!r.triplet,at+'tuplet');
            if (r.triplet) { same([b.tupletNumerator,b.tupletDenominator],[3,2],at+'triplet'); count.tripletBeats++; }
            same(b.dynamics,r.dynamics,at+'dynamic');
            // GP8 expands one verse into five slots on save. Never erase internal or populated verses.
            const verses=[...(b.lyrics??[])];
            while(verses.at(-1)==='') verses.pop();
            same(verses,r.lyrics,at+'lyric');
            same(b.isLegatoOrigin,r.slur,at+'slur start');
            same(b.isLegatoDestination,r.notes.some(x=>x.item.j>0 && !x.tie),at+'slur end');
            if (b.isLegatoOrigin) count.slurs++;
            if (verses.length) count.lyrics++;
            same(b.notes.length,r.notes.length,at+'chord size');
            const unused=new Set(b.notes);
            for (const x of r.notes) {
              const {item}=x, e=item.event;
              const key=base+'tick '+r.t+' '+e.id+' ';
              const n=[...unused].find(n=>p.tab ? st.tuning.length+1-n.string===e.string:n.realValue===item.n);
              same(!!n,true,key+'missing '+(p.tab?'string '+e.string:'pitch '+item.n));
              unused.delete(n);
              const fragment={bar:k+1,staff:j+1,voice:v+1,t:b.absolutePlaybackStart,d:b.playbackDuration,n:n.realValue,tie:n.isTieDestination};
              if (p.drums) same(n.isPercussion,true,key+'GM articulation');
              if (p.tab) {
                fragment.string=st.tuning.length+1-n.string;
                fragment.fret=n.fret;
                same(n.fret,e.fret,key+'fret');
              }
              same(n.realValue,item.n,key+'pitch');
              same(n.isTieDestination,x.tie,key+'tie in');
              same(n.isTieOrigin,!x.last,key+'tie out');
              if (x.tie) {
                const previous=chain.get(item);
                same(!!previous && n.tieOrigin===previous && previous.tieDestination===n,true,key+'tie link');
                count.ties++;
                if (!l) count.acrossBar++;
              } else count.pitches++;
              if (x.last) chain.delete(item);
              else chain.set(item,n);
              same(n.accentuated,x.accent,key+'accent');
              same(n.isDead,!!e.dead,key+'dead');
              same(n.isGhost,!!e.ghost,key+'ghost');
              if (n.isGhost) { fragment.ghost=true; count.ghost++; }
              same(n.isPalmMute,!!e.palmMute,key+'palm mute');
              same(n.slideOutType,x.slide,key+'slide');
              same(n.isStaccato,x.staccato,key+'staccato');
              same(n.isHammerPullOrigin,x.legatoToNext,key+'hammer/pull start');
              same(n.isHammerPullDestination,x.legatoFrom!==undefined,key+'hammer/pull end');
              if (n.isStaccato) { fragment.staccato=true; count.staccato++; }
              if (n.isHammerPullDestination) {
                const previous=legato.get(x.legatoFrom);
                same(!!previous && n.hammerPullOrigin===previous && previous.hammerPullDestination===n,true,key+'hammer/pull link');
                legato.delete(x.legatoFrom);
                fragment.legatoFrom=x.legatoFrom;
              }
              if (n.isHammerPullOrigin) {
                legato.set(e.id,n);
                fragment.legatoToNext=true;
                count.hammerPull++;
              }
              if (n.accentuated) { fragment.accent=true; count.accents++; }
              if (n.isDead) { fragment.dead=true; count.dead++; }
              if (n.isPalmMute) { fragment.palmMute=true; count.palmMute++; }
              if (n.slideOutType) { fragment.slide=e.slide; count.slides++; }
              if (!x.tie && !item.j && e.lyric) fragment.lyric=b.lyrics[0];
              if (b.isLegatoOrigin) fragment.slur=true;
              const points=n.hasBend?n.bendPoints.map(pt=>[bendOffset(pt.offset),pt.value]):null;
              // Older exports used the positive peak despite a zero target.
              // Validate the historical shape and flag it for review below.
              if (verify && points && e.bendTarget===0 && e.bend?.length && !e.slide && p.kind==='guitar')
                x.bend=bendPoints(e,r.t,r.d);
              same(points,x.bend,key+'bend (position /60, height in quarter tones)');
              if (points) { count.bends++; fragment.bend=points; }
              count.fragments++;
              rows.get(e.id).notes.push(fragment);
            }
        }
        same(beats.length,refs.length,base+'beat count');
        same(beats.reduce((sum,b)=>sum+b.playbackDuration,0),plan.bars[k].ticks,base+'bar duration');
        }
      }
    }
    tracks.push({id:p.id,name:track.name,program:track.playbackInfo.program,staves:p.staves.length,tuning:p.tuning,count});
    for (const [k,v] of Object.entries(count)) totals[k]=(totals[k]??0)+v;
  }
  same(chain.size,0,'unclosed ties');
  same(legato.size,0,'unclosed hammer/pull');
  // Independently reconstruct attacks and complete action spans from the decoded score.
  const drumTracks=new Set(plan.parts.filter(p=>p.drums).map(p=>p.id));
  const drumTicks=new Map(plan.drumDurations.map(d=>[d.id,d.gpTicks]));
  for (const e of plan.input.events) {
    const notes=rows.get(e.id).notes;
    same(notes.filter(n=>!n.tie).map(n=>[n.t-e.t,n.n]),e.targets??[[0,e.n]],e.id+' targets');
    same(notes.filter(n=>n.lyric).map(n=>[n.t,n.lyric]),e.lyric?[[e.t,e.lyric]]:[],e.id+' syllables');
    let cursor=e.t;
    for (const n of notes) {
      same(n.t,cursor,e.id+' gap');
      cursor+=n.d;
    }
    if (drumTracks.has(e.track)) same(notes.length,1,e.id+' single drum attack');
    same(cursor,e.t+(drumTicks.get(e.id)??e.d),e.id+' end');
  }
  const playbackReview=playback(plan,score,rows);
  const reviewIssues=bendReview(plan,rows);
  playbackReview.push(...reviewIssues);
  return {bars:bars.length,barMap:bars,trackCount:tracks.length,tracks,totals,events:[...rows.values()],playbackReview,reviewIssues};
}

function main() {
  const [input,output,reportPath,option,...extra]=process.argv.slice(2);
  assert(input && output && reportPath && !extra.length && (!option || option==='--verify'),
    'node gp.cjs INPUT.json OUTPUT.gp REPORT.json [--verify]');
  const verify=option==='--verify';
  assert(new Set([input,output,reportPath].map(x=>path.resolve(x).toLowerCase())).size===3,'paths must differ');
  assert(!fs.existsSync(reportPath),'report exists, choose a new report path');
  const report={ok:false,mode:verify?'verify':'export',software:{node:process.version,alphaTab:a.meta.version},
    status:{alphaTabRoundTrip:'not tested',gp8Native:'not tested',listening:'not tested'}};
  try {
    if (!verify) assert(!fs.existsSync(output),'GP exists, choose a new output path');
    const inputBytes=fs.readFileSync(input);
    report.input={file:path.basename(input),sha256:hash(inputBytes)};
    const plan=prepare(JSON.parse(inputBytes.toString('utf8').replace(/^\uFEFF/,'')));
    report.warnings=plan.warnings;
    for (const p of plan.input.tracks)
      if (p.pan!==undefined) report.warnings.push(p.id+' explicit pan is WAV-only, GP uses track defaults');
    report.drumDurations=plan.drumDurations;
    report.limits=[
      'GP 7 container. GP8 application playback, editing and page layout require separate tests.',
      'Bars must be written in playback order. Repeats and jumps are unsupported. One MIDI sound per track.',
      'InstrumentSet and playback overrides are reported for GP8 review. Host precedence is untested.',
      'Timeline starts at notated tick 0. Audio offset, gate and individual velocities stay in the master.',
      'Up to two drum voices per bar. Within a voice, the loudest attack sets the dynamic.',
      'alphaPitch reports pitch wheel extrema in semitones in the note window. Simultaneous or adjacent notes on the same pitch may share controls.',
      'playbackReview compares alphaTab note schedules with the master, excluding sweep and multi-target duration. Slide directions do not specify a target pitch.',
      'Fretted bends use 60 positions and quarter tones. Multi-peak curves are reduced to one plateau per fragment.',
      'Keyboard staff follows hand L/R. Without a hand, pitches below MIDI 60 use the lower staff.',
      'Each drum attack uses one shared note value, bounded by the shortest hit, next attack and barline. Original lengths stay in the master.',
      'Staccato marks the first fragment. Hammer/pull links consecutive notes at different frets on the same string. Playback requires listening.'
    ];
    const bytes=verify?fs.readFileSync(output):render(plan);
    report.gp={file:path.basename(output),sha256:hash(bytes),length:bytes.length};
    report.status.rawGpif='failed';
    const container=unpack(bytes);
    if (verify && singleVoice(container)) {
      for (const p of plan.parts.filter(p=>p.drums)) for (const s of p.staves) {
        if (!s.bars.some(layers=>layers.length>1)) continue;
        s.bars=s.single;
        report.warnings.push(p.id+' legacy single-voice percussion, check simultaneous velocities');
      }
    }
    report.status.rawGpif='not tested';
    Object.assign(report,readback(plan,bytes,verify));
    for (const issue of report.reviewIssues)
      report.warnings.push(issue.id+' '+issue.track+' m.'+issue.bar+' tick '+issue.t+' '+issue.reason+' (verify bend in GP8)');
    report.status.alphaTabRoundTrip='passed';
    report.status.rawGpif='failed';
    // Obtain the exporter-specific template types without maintaining a
    // second GM mapping. Verification uses an empty one-bar reference.
    const reference=unpack(render(prepare({...plan.input,events:[],bars:[plan.input.bars[0]]})));
    report.gpif=checkRaw(plan,container,same,instrumentTypes(reference));
    report.warnings.push(...report.gpif.warnings);
    report.reviewRequired=!!(report.reviewIssues.length || report.gpif.warnings.length);
    report.status.playbackMetadata=report.gpif.warnings.length?'review required':'checked';
    if (!verify && report.gpif.warnings.length) throw Error('GP export metadata: '+report.gpif.warnings.join(' | '));
    report.status.rawGpif='passed';
    if (!verify) {
      fs.writeFileSync(output,bytes,{flag:'wx'});
      same(hash(fs.readFileSync(output)),report.gp.sha256,'GP write');
    }
    report.ok=true;
  } catch (error) {
    report.error=error.message;
    if (error.difference) report.difference=error.difference;
    if (report.gp && report.status.rawGpif==='not tested') report.status.alphaTabRoundTrip='failed';
    process.exitCode=1;
    console.error(error.message);
  }
  fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n',{flag:'wx'});
  if (report.ok) console.log(JSON.stringify({ok:true,bars:report.bars,tracks:report.trackCount,totals:report.totals}));
}
if (require.main===module) {
  try { main(); } catch (error) { console.error(error.message); process.exitCode=1; }
}
module.exports={render,readback};
