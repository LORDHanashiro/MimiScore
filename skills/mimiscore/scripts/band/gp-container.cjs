'use strict';
// Independent checks on the serialized GPIF. alphaTab may repair a held note's
// fret, rebuild tie origins or discard intermediate bend points during import.
const assert=require('node:assert/strict');
const zlib=require('node:zlib');

function unpack(bytes) {
  const u32=i=>bytes.readUInt32LE(i), u16=i=>bytes.readUInt16LE(i);
  const end=bytes.lastIndexOf(Buffer.from([80,75,5,6]));
  assert(end>=0 && end+22+u16(end+20)===bytes.length,'invalid GP ZIP directory');
  let pos=u32(end+16), total=0, gpif, version;
  const names=new Set();
  for (let i=0;i<u16(end+10);i++) {
    assert(u32(pos)===0x02014b50,'invalid GP ZIP member');
    const method=u16(pos+10), size=u32(pos+24), local=u32(pos+42);
    const name=bytes.toString('utf8',pos+46,pos+46+u16(pos+28));
    total+=size;
    assert(!names.has(name) && total<=128*1024*1024,'duplicate GP ZIP name or content over 128 MiB');
    names.add(name);
    assert(u32(local)===0x04034b50 && (method===0 || method===8),'unsupported GP ZIP entry');
    const start=local+30+u16(local+26)+u16(local+28);
    const data=bytes.subarray(start,start+u32(pos+20));
    const plain=method===8?zlib.inflateRawSync(data,{maxOutputLength:size||1}):data;
    assert(plain.length===size && zlib.crc32(plain)===u32(pos+16),'bad GP ZIP checksum '+name);
    if (name==='Content/score.gpif') gpif=plain;
    if (name==='VERSION') version=plain.toString('ascii').trim();
    pos+=46+u16(pos+28)+u16(pos+30)+u16(pos+32);
  }
  assert(version && gpif,'missing GPIF or VERSION');
  const path=require('node:path');
  const python=process.env.BT_PYTHON || path.resolve(path.dirname(process.execPath),'../python/python.exe');
  const result=require('node:child_process').spawnSync(python,
    ['-I','-B','-X','utf8',path.join(__dirname,'gpif.py')],
    {input:gpif,maxBuffer:192*1024*1024,windowsHide:true,timeout:40000});
  if (result.error) throw result.error;
  assert(result.status===0,'invalid GPIF XML: '+result.stderr.toString('utf8').slice(0,300));
  return {xml:JSON.parse(result.stdout.toString('utf8')),version};
}

// The XML decoder preserves direct children and decoded character data.
// In particular, InstrumentSet/Type is independent of Elements/Element/Type.
const blocks=(node,tag)=>(node?.[3]??[]).filter(child=>child[0]===tag);
function unique(node,tag,where,required=false) {
  const found=blocks(node,tag);
  assert(found.length<=1 && (!required || found.length),where+'expected one '+tag+', got '+found.length);
  return found[0];
}
const sole=(node,tag,where)=>unique(node,tag,where,true);
function scalar(node,where) {
  assert(node[3].length===0,where+'unexpected markup in '+node[0]);
  return node[2];
}
const one=(node,tag,where)=>scalar(sole(node,tag,where),where);
function field(node,tag,where='GPIF ') {
  const child=unique(node,tag,where);
  return child?scalar(child,where):'';
}
function index(xml,tag) {
  const result=new Map();
  for (const e of blocks(sole(xml,tag+'s','GPIF '),tag)) {
    const id=e[1].id;
    assert(/^\d+$/.test(id),'invalid GPIF '+tag+' ID');
    assert(!result.has(id),'duplicate GPIF '+tag+' ID '+id);
    result.set(id,e);
  }
  return result;
}
function refs(xml,tag) {
  const s=field(xml,tag);
  return s?s.split(/\s+/):[];
}
function properties(xml,where) {
  const out=new Map();
  for (const prop of blocks(unique(xml,'Properties',where),'Property')) {
    const name=prop[1].name;
    assert(name && !out.has(name),where+'missing or duplicate '+name);
    out.set(name,prop);
  }
  return out;
}
function flag(node,name,where) {
  const value=node?.[1][name]??'false';
  assert(['true','false'].includes(value),where+'invalid '+name);
  return value==='true';
}

// Track the producer's narrow vocabulary rather than guessing whether an
// unsupported instruction is harmless. Explicit performance edits fail,
// unfamiliar extensions require a host review. Metadata remains advisory.
const beatTags=new Set(['Dynamic','Notes','Legato','Rhythm','Lyrics','Properties','XProperties',
  'ConcertPitchStemOrientation','TransposedPitchStemOrientation']);
const noteTags=new Set(['Tie','Accent','AntiAccent','InstrumentArticulation','Properties']);
const beatProps=new Set(['PrimaryPickupTone','PrimaryPickupVolume']);
const noteProps=new Set(['ConcertPitch','TransposedPitch','Midi','String','Fret','Muted','PalmMuted',
  'HopoOrigin','HopoDestination','Slide','Bended','BendOriginOffset','BendMiddleOffset1','BendMiddleOffset2',
  'BendDestinationOffset','BendOriginValue','BendMiddleValue','BendDestinationValue']);
const extraTags=new Set(['Tremolo','Fadding','Fading','Trill','Vibrato','LetRing','Ornament',
  'AntiAccent','GraceNotes','Arpeggio','Hairpin']);
const extraProps=new Set(['BarreFret','BarreString','Brush','PickStroke',
  'Slapped','Popped','VibratoWTremBar','WhammyBar','Tapped','HarmonicType','Rasgueado']);
function performance(node,props,where,warnings) {
  const beat=node[0]==='Beat';
  const tags=beat?beatTags:noteTags, allowed=beat?beatProps:noteProps;
  const visited=new Set();
  function check(name,set,unexpected) {
    if (set.has(name)) return;
    assert(!unexpected.has(name),where+'unexpected '+node[0]+' instruction '+name);
    if (warnings.length<100) warnings.push(where+'unverified '+node[0]+' field '+name+' (verify in GP8)');
  }
  for (const [name] of node[3]) {
    assert(!visited.has(name),where+'duplicate '+name);
    visited.add(name);
    check(name,tags,extraTags);
  }
  for (const name of props.keys()) check(name,allowed,extraProps);
}

function number(xml,tag,where) {
  const s=one(xml,tag,where);
  assert(/^-?\d+$/.test(s) && Number.isSafeInteger(+s),where+'invalid '+tag);
  return +s;
}

const steps=new Map([['C',0],['D',2],['E',4],['F',5],['G',7],['A',9],['B',11]]);
const accidentals=new Map([['bb',-2],['b',-1],['',0],['#',1],['x',2],['##',2]]);
function pitch(props,key,tag) {
  const where=tag+key+' ';
  assert(props.has(key),where+'missing');
  const p=sole(props.get(key),'Pitch',where);
  const step=steps.get(one(p,'Step',where)), alter=accidentals.get(one(p,'Accidental',where));
  assert(step!==undefined && alter!==undefined,where+'invalid spelling');
  // GPIF numbers octaves from MIDI 0 = C0. Preserve enharmonic spellings,
  // including accidentals which cross the octave boundary.
  return number(p,'Octave',where)*12+step+alter;
}

function masterBars(xml,plan,same) {
  const columns=plan.parts.reduce((n,p)=>n+p.staves.length,0);
  return blocks(sole(xml,'MasterBars','GPIF '),'MasterBar').map((body,i)=>{
    const where='m.'+(i+1)+' GPIF ';
    const prohibited=['Repeat','AlternateEndings','Directions','Jump','Target','FreeTime','Fermatas'];
    for (const name of prohibited)
      assert(!blocks(body,name).length,where+'unsupported '+name+' on linear timeline');
    if (unique(body,'TripletFeel',where)) same(one(body,'TripletFeel',where),'NoTripletFeel',where+'TripletFeel');
    const ids=refs(body,'Bars');
    same(ids.length,columns,where+'staff references');
    return ids;
  });
}

function masterTempo(master,plan,same) {
  const changes=new Set();
  for (const change of blocks(sole(master,'Automations','GPIF master '),'Automation')) {
    const bar=number(change,'Bar','GPIF master ');
    const where='m.'+(bar+1)+' GPIF master ';
    assert(plan.bars[bar],where+'invalid automation bar');
    same(one(change,'Type',where),'Tempo',where+'automation type');
    same(one(change,'Linear',where),'false',where+'linear tempo');
    const pos=one(change,'Position',where);
    assert(pos!=='' && +pos===0,where+'tempo position');
    const pair=one(change,'Value',where).split(/\s+/).map(Number);
    same(pair,[plan.bars[bar].bpm,2],where+'quarter-note tempo');
    changes.add(bar);
  }
  for (const [i,bar] of plan.bars.entries()) {
    if (bar.bpm!==plan.bars[i-1]?.bpm) assert(changes.has(i),'m.'+(i+1)+' GPIF missing tempo');
  }
}

function instrument(track,where) {
  const body=unique(track,'InstrumentSet',where);
  return {type:field(body,'Type',where),name:field(body,'Name',where)};
}
function instrumentTypes(container) {
  return [...index(container.xml,'Track').values()].map(t=>instrument(t,'GPIF template '));
}

function trackPlayback(track,p,barCount,expected,warnings,advisories,same) {
  const tag=p.id+' GPIF ';
  const strip=sole(sole(track,'RSE',tag),'ChannelStrip',tag);
  const mixer=one(strip,'Parameters',tag).split(/\s+/).map(Number);
  same(mixer,[.5,.5,.5,.5,.5,.5,.5,.5,.5,1,.5,.5,.6875,.5,.5,.5],tag+'mixer parameters');
  const transpose=sole(track,'Transpose',tag);
  same([number(transpose,'Chromatic',tag),number(transpose,'Octave',tag)],[0,p.tab?-1:0],tag+'Transpose');
  assert(!blocks(track,'PartSounding').length,tag+'unsupported PartSounding transposition');
  if (p.tab) {
    const props=properties(sole(sole(track,'Staves',tag),'Staff',tag),tag);
    const pitches=one(props.get('Tuning'),'Pitches',tag).split(/\s+/).map(Number);
    same(pitches,p.tuning,tag+'Tuning/Pitches');
    for (const name of ['CapoFret','PartialCapoFret']) {
      if (props.has(name)) same(number(props.get(name),'Fret',tag),0,tag+name);
    }
    if (props.has('PartialCapoStringFlags'))
      assert(/^0+$/.test(one(props.get('PartialCapoStringFlags'),'Bitset',tag)),tag+'unsupported partial capo');
  }
  const connection=sole(track,'MidiConnection',tag);
  same([number(connection,'Port',tag),number(connection,'PrimaryChannel',tag),number(connection,'SecondaryChannel',tag)],
    [1,p.channel,p.secondary],tag+'MIDI port/channels');
  const playbackState=blocks(track,'PlaybackState').map(v=>scalar(v,tag));
  const {type,name}=instrument(track,tag);
  const short=field(track,'ShortName',tag);
  if (short!==Array.from(p.name).slice(0,5).join('').trim()) advisories.push(tag+'ShortName differs: '+short);
  if (name!==expected.name) advisories.push(tag+'template name differs: '+name);
  if (playbackState.length!==1 || playbackState[0]!=='Default')
    warnings.push(tag+'PlaybackState expected Default, got '+JSON.stringify(playbackState)+' (verify in GP8)');
  if (!type || type!==expected.type)
    warnings.push(tag+'InstrumentSet expected '+expected.type+', got '+JSON.stringify(type)+' (verify in GP8)');
  for (const [name,expected] of [['AudioEngineState','MIDI'],['ForcedSound','-1']]) {
    const values=blocks(track,name).map(v=>scalar(v,tag));
    if (values.length!==1 || values[0]!==expected)
      warnings.push(tag+name+' expected '+expected+', got '+JSON.stringify(values)+' (verify in GP8)');
  }
  // GP8 may remap Midi/N to a named library path. Resolve the actual
  // Path;Name;Role reference before checking the bank and program.
  const sounds=new Map();
  for (const sound of blocks(sole(track,'Sounds',tag),'Sound')) {
    const path=one(sound,'Path',tag);
    const ref=[path,one(sound,'Name',tag),one(sound,'Role',tag)].join(';');
    assert(!sounds.has(ref),tag+'duplicate Sound reference '+ref);
    const midi=sole(sound,'MIDI',tag);
    const program=number(midi,'Program',tag);
    if (/^Midi\/\d+$/.test(path)) same(+path.slice(5),program,tag+'Sound path/program');
    sounds.set(ref,[program,number(midi,'MSB',tag),number(midi,'LSB',tag)]);
  }
  const assignments=blocks(sole(track,'Automations',tag),'Automation');
  assert(assignments.length,tag+'missing initial Sound automation');
  let initial;
  for (const [i,change] of assignments.entries()) {
    const bar=number(change,'Bar',tag);
    const where=tag+'m.'+(bar+1)+' ';
    assert(bar>=0 && bar<barCount,where+'invalid automation bar');
    same(one(change,'Type',where),'Sound',where+'automation type');
    const pos=one(change,'Position',where);
    assert(pos!=='' && +pos>=0 && +pos<1,where+'invalid Sound position');
    const ref=one(change,'Value',where);
    assert(sounds.has(ref),where+'unresolved Sound reference '+ref);
    same(sounds.get(ref),[p.program,0,0],where+'Sound program/MSB/LSB');
    if (!i) {
      same([bar,+pos],[0,0],where+'initial Sound position');
      initial=ref;
    } else same(ref,initial,where+'unsupported Sound switch');
  }
  return {id:p.id,playbackState:playbackState[0],instrumentSet:type,program:p.program,assignments:assignments.length};
}

// GP8 writes single precision percentages with six decimals. Near 100%,
// half a float32 unit plus decimal formatting is below 0.000003 / 60.
// Only snap offsets to the exporter's half-position grid, never heights.
function bendOffset(value) {
  const snapped=Math.round(value*2)/2;
  return Math.abs(value-snapped)<=3e-6?snapped:value;
}

function singleVoice(container) {
  return [...index(container.xml,'Bar').values()].every(bar=>
    refs(bar,'Voices').slice(1).every(id=>id==='-1'));
}

function checkRaw(plan,container,same,expectedTypes) {
  const {xml,version}=container;
  const tracks=index(xml,'Track'), bars=index(xml,'Bar'), voices=index(xml,'Voice');
  const beats=index(xml,'Beat'), notes=index(xml,'Note');
  const rhythms=index(xml,'Rhythm');
  const master=masterBars(xml,plan,same);
  const masterTrack=sole(xml,'MasterTrack','GPIF ');
  const ids=refs(masterTrack,'Tracks');
  masterTempo(masterTrack,plan,same);
  const used=new Set();
  const warnings=[],advisories=[],playback=[];
  let col=0,ties=0,bends=0,occurrences=0;
  same(master.length,plan.bars.length,'GPIF bar count');
  same(ids.length,plan.parts.length,'GPIF track count');
  same(tracks.size,ids.length,'GPIF track definitions');
  same(new Set(ids).size,ids.length,'GPIF unique track references');
  for (const [i,p] of plan.parts.entries()) {
    const track=tracks.get(ids[i]);
    assert(track,p.id+' GPIF missing track '+ids[i]);
    playback.push(trackPlayback(track,p,master.length,expectedTypes[i],warnings,advisories,same));
    for (const staff of p.staves) {
      for (const [k,layers] of staff.bars.entries()) {
        const bar=bars.get(master[k][col]);
        const voiceIds=refs(bar,'Voices');
        same(voiceIds.filter(id=>id!=='-1').length,layers.length,p.id+' m.'+(k+1)+' GPIF voices');
        for (const [v,expected] of layers.entries()) {
          const voice=voices.get(voiceIds[v]);
          const beatIds=refs(voice,'Beats');
          const where=p.id+' m.'+(k+1)+' GPIF ';
          assert(!blocks(bar,'SimileMark').length,where+'unsupported SimileMark on linear timeline');
          assert(!blocks(bar,'Ottavia').length,where+'unexpected clef Ottavia');
          same(beatIds.length,expected.length,where+'beat count');
          for (const [l,b] of expected.entries()) {
            const row=beats.get(beatIds[l]);
            const beatTag=where+'tick '+b.t+' ';
            assert(row,beatTag+'unknown beat');
            assert(!blocks(row,'Ottavia').length,where+'tick '+b.t+' unexpected beat Ottavia');
            performance(row,properties(row,beatTag),beatTag,warnings);
            const rhythm=rhythms.get(sole(row,'Rhythm',beatTag)[1].ref);
            assert(rhythm,beatTag+'unknown Rhythm');
            one(rhythm,'NoteValue',beatTag);
            unique(rhythm,'PrimaryTuplet',beatTag);
            unique(rhythm,'AugmentationDot',beatTag);
            // GP8 interns note descriptions across beats. Verify every occurrence and reject duplicates within a chord.
            const localIds=new Set();
            const fragments=refs(row,'Notes').map(id=>{
              assert(notes.has(id) && !localIds.has(id),where+'missing or repeated chord note '+id);
              localIds.add(id);occurrences++;
              used.add(id);
              const raw=notes.get(id), props=properties(raw,where+'tick '+b.t+' note '+id+' ');
              return {raw,props,midi:one(props.get('Midi')??'','Number',where+'note '+id+' MIDI '),
                string:p.tab?one(props.get('String')??'','String',where+'note '+id+' '):''};
            });
            same(fragments.length,b.notes.length,where+'tick '+b.t+' note count');
            for (const x of b.notes) {
              const e=x.item.event;
              const tag=where+'tick '+b.t+' '+e.id+' ';
              const idx=fragments.findIndex(f=>p.tab ? f.string===String(p.tuning.length-e.string) : f.midi===String(x.item.n));
              same(idx>=0,true,tag+'pitch/string');
              const [{raw,props,midi}]=fragments.splice(idx,1);
              performance(raw,props,tag,warnings);
              same(midi,String(x.item.n),tag+'MIDI');
              // Drum notes use a placeholder pitch. GM identity is checked
              // by the MIDI field and the decoded percussion articulation.
              if (!p.drums) {
                same(pitch(props,'ConcertPitch',tag),x.item.n,tag+'ConcertPitch');
                same(pitch(props,'TransposedPitch',tag),x.item.n+(p.tab?12:0),tag+'TransposedPitch');
              }
              if (p.tab) same(one(props.get('Fret')??'','Fret',tag),String(e.fret),tag+'fret');
              const tie=unique(raw,'Tie',tag);
              same(flag(tie,'origin',tag),!x.last,tag+'tie out');
              same(flag(tie,'destination',tag),x.tie,tag+'tie in');
              if (x.tie) ties++;
              // alphaTab can infer the destination even if its GPIF flag was lost.
              const enabled=name=>!!unique(props.get(name),'Enable',tag);
              same(enabled('HopoOrigin'),x.legatoToNext,tag+'hammer/pull start');
              same(enabled('HopoDestination'),x.legatoFrom!==undefined,tag+'hammer/pull end');
              const accent=unique(raw,'Accent',tag)?number(raw,'Accent',tag):0;
              const ghost=unique(raw,'AntiAccent',tag);
              same(ghost?scalar(ghost,tag).toLowerCase():null,e.ghost?'normal':null,tag+'ghost');
              same((accent&1)!==0,x.staccato,tag+'staccato');
              same(accent,(x.staccato?1:0)+(x.accent?8:0),tag+'Accent');
              same(props.has('Bended'),!!x.bend,tag+'bend');
              same(enabled('Bended'),!!x.bend,tag+'bend enabled');
              if (x.bend) {
                const [start,end]=[x.bend[0],x.bend.at(-1)];
                const mid=x.bend.length===4 ? x.bend[1] : start.map((v,i)=>(v+end[i])/2);
                const ref=[start[0],mid[0],x.bend[2]?.[0]??mid[0],end[0],start[1],mid[1],end[1]];
                const got=['OriginOffset','MiddleOffset1','MiddleOffset2','DestinationOffset','OriginValue','MiddleValue','DestinationValue']
                  .map((name,i)=>{
                    const value=field(props.get('Bend'+name),'Float',tag);
                    if (!/^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(value)) return null;
                    return i<4?bendOffset(+value*0.6):+value/25;
                  });
                same(got,ref,tag+'bend offsets and values');
                bends++;
              }
            }
          }
        }
      }
      col++;
    }
  }
  same(used.size,notes.size,'GPIF orphan notes');
  return {version,crc:true,notes:occurrences,descriptions:used.size,ties,bends,playback,warnings,advisories};
}
module.exports={unpack,checkRaw,instrumentTypes,bendOffset,singleVoice};
