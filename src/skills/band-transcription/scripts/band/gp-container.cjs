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
    if (name==='Content/score.gpif') gpif=plain.toString('utf8');
    if (name==='VERSION') version=plain.toString('ascii').trim();
    pos+=46+u16(pos+28)+u16(pos+30)+u16(pos+32);
  }
  assert(version && gpif && gpif.includes('<GPIF>'),'missing GPIF or VERSION');
  // GP7 and GP8 store some Sound identifiers as CDATA. Keep those values
  // comparable with escaped XML, but never treat text as structural markup.
  const xml=gpif.replace(/<!\[CDATA\[([\s\S]*?)\]\]>|<!--[\s\S]*?-->/g,(_,s)=>
    s===undefined?'':s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'));
  return {xml,version};
}

function index(xml,tag) {
  const result=new Map();
  const pattern=new RegExp('<'+tag+'\\b[^>]*\\bid=["\'](\\d+)["\'][^>]*>([\\s\\S]*?)</'+tag+'>','g');
  for (const [,id,body] of xml.matchAll(pattern)) {
    assert(!result.has(id),'duplicate GPIF '+tag+' ID '+id);
    result.set(id,body);
  }
  return result;
}
function field(xml,tag) {
  return xml?.match(new RegExp('<'+tag+'>([^<]*)</'+tag+'>'))?.[1].trim()??'';
}
function refs(xml,tag) {
  const s=field(xml,tag);
  return s?s.split(/\s+/):[];
}
function properties(xml,where) {
  const out=new Map();
  for (const [,name,body] of xml.matchAll(/<Property\s+name=["']([^"']+)["']\s*>([\s\S]*?)<\/Property>/g)) {
    if (['ConcertPitch','TransposedPitch','Midi','String','Fret','CapoFret','PartialCapoFret','PartialCapoStringFlags'].includes(name))
      assert(!out.has(name),where+'duplicate '+name);
    out.set(name,body);
  }
  return out;
}

// Read the scalar fields of the BT GPIF profile. These tags never nest
// inside a tag of the same name. Reject ambiguous repeated fields.
function blocks(xml,tag) {
  const re=new RegExp('<'+tag+'(?=[\\s/>])[^>]*?(?:/>|>([\\s\\S]*?)</'+tag+'\\s*>)','g');
  return [...xml.matchAll(re)].map(m=>m[1]?.trim()??'');
}
function one(xml,tag,where) {
  const found=blocks(xml,tag);
  assert(found.length===1,where+'expected one '+tag+', got '+found.length);
  return found[0];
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
  const p=one(props.get(key),'Pitch',where);
  const step=steps.get(one(p,'Step',where)), alter=accidentals.get(one(p,'Accidental',where));
  assert(step!==undefined && alter!==undefined,where+'invalid spelling');
  // GPIF numbers octaves from MIDI 0 = C0. Preserve enharmonic spellings,
  // including accidentals which cross the octave boundary.
  return number(p,'Octave',where)*12+step+alter;
}

function masterBars(xml,plan,same) {
  const columns=plan.parts.reduce((n,p)=>n+p.staves.length,0);
  return blocks(xml,'MasterBar').map((body,i)=>{
    const where='m.'+(i+1)+' GPIF ';
    const mark=body.match(/<(Repeat|AlternateEndings|Directions|Jump|Target|FreeTime|Fermatas)\b/);
    assert(!mark,where+'unsupported '+mark?.[1]+' on linear timeline');
    for (const feel of blocks(body,'TripletFeel')) same(feel,'NoTripletFeel',where+'TripletFeel');
    const ids=refs(body,'Bars');
    same(ids.length,columns,where+'staff references');
    return ids;
  });
}

function masterTempo(master,plan,same) {
  const changes=new Set();
  for (const change of blocks(one(master,'Automations','GPIF master '),'Automation')) {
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

function instrumentType(track) {
  // Type precedes Elements, whose own nested Type has a different meaning.
  const body=blocks(track,'InstrumentSet');
  return body.length===1?field(body[0].split('<Elements',1)[0],'Type'):'';
}
function instrumentTypes(container) {
  return [...index(container.xml,'Track').values()].map(instrumentType);
}

function trackPlayback(track,p,barCount,expectedType,warnings,same) {
  const tag=p.id+' GPIF ';
  const transpose=one(track,'Transpose',tag);
  same([number(transpose,'Chromatic',tag),number(transpose,'Octave',tag)],[0,p.tab?-1:0],tag+'Transpose');
  assert(!/<PartSounding\b/.test(track),tag+'unsupported PartSounding transposition');
  if (p.tab) {
    const props=properties(one(one(track,'Staves',tag),'Staff',tag),tag);
    for (const name of ['CapoFret','PartialCapoFret']) {
      if (props.has(name)) same(number(props.get(name),'Fret',tag),0,tag+name);
    }
    if (props.has('PartialCapoStringFlags'))
      assert(/^0+$/.test(one(props.get('PartialCapoStringFlags'),'Bitset',tag)),tag+'unsupported partial capo');
  }
  const connection=one(track,'MidiConnection',tag);
  same([number(connection,'Port',tag),number(connection,'PrimaryChannel',tag),number(connection,'SecondaryChannel',tag)],
    [1,p.channel,p.secondary],tag+'MIDI port/channels');
  const playbackState=blocks(track,'PlaybackState'), type=instrumentType(track);
  if (playbackState.length!==1 || playbackState[0]!=='Default')
    warnings.push(tag+'PlaybackState expected Default, got '+JSON.stringify(playbackState)+' (verify in GP8)');
  if (!type || type!==expectedType)
    warnings.push(tag+'InstrumentSet expected '+expectedType+', got '+JSON.stringify(type)+' (verify in GP8)');
  for (const [name,expected] of [['AudioEngineState','MIDI'],['ForcedSound','-1']]) {
    const values=blocks(track,name);
    if (values.length!==1 || values[0]!==expected)
      warnings.push(tag+name+' expected '+expected+', got '+JSON.stringify(values)+' (verify in GP8)');
  }
  // GP8 may remap Midi/N to a named library path. Resolve the actual
  // Path;Name;Role reference before checking the bank and program.
  const sounds=new Map();
  for (const sound of blocks(one(track,'Sounds',tag),'Sound')) {
    const path=one(sound,'Path',tag);
    const ref=[path,one(sound,'Name',tag),one(sound,'Role',tag)].join(';');
    assert(!sounds.has(ref),tag+'duplicate Sound reference '+ref);
    const midi=one(sound,'MIDI',tag);
    const program=number(midi,'Program',tag);
    if (/^Midi\/\d+$/.test(path)) same(+path.slice(5),program,tag+'Sound path/program');
    sounds.set(ref,[program,number(midi,'MSB',tag),number(midi,'LSB',tag)]);
  }
  const assignments=blocks(one(track,'Automations',tag),'Automation');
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

function checkRaw(plan,container,same,expectedTypes) {
  const {xml,version}=container;
  const tracks=index(xml,'Track'), bars=index(xml,'Bar'), voices=index(xml,'Voice');
  const beats=index(xml,'Beat'), notes=index(xml,'Note');
  const master=masterBars(xml,plan,same);
  const masterTrack=one(xml,'MasterTrack','GPIF ');
  const ids=refs(masterTrack,'Tracks');
  masterTempo(masterTrack,plan,same);
  const used=new Set();
  const warnings=[],playback=[];
  let col=0,ties=0,bends=0,occurrences=0;
  same(master.length,plan.bars.length,'GPIF bar count');
  same(ids.length,plan.parts.length,'GPIF track count');
  same(tracks.size,ids.length,'GPIF track definitions');
  same(new Set(ids).size,ids.length,'GPIF unique track references');
  for (const [i,p] of plan.parts.entries()) {
    const track=tracks.get(ids[i]);
    assert(track,p.id+' GPIF missing track '+ids[i]);
    playback.push(trackPlayback(track,p,master.length,expectedTypes[i],warnings,same));
    for (const staff of p.staves) {
      for (const [k,expected] of staff.bars.entries()) {
        const bar=bars.get(master[k][col]), voice=voices.get(refs(bar,'Voices')[0]);
        const beatIds=refs(voice,'Beats');
        const where=p.id+' m.'+(k+1)+' GPIF ';
        assert(!/<SimileMark\b/.test(bar),where+'unsupported SimileMark on linear timeline');
        assert(!/<Ottavia\b/.test(bar),where+'unexpected clef Ottavia');
        same(beatIds.length,expected.length,where+'beat count');
        for (const [l,b] of expected.entries()) {
          const row=beats.get(beatIds[l]);
          assert(!/<Ottavia\b/.test(row),where+'tick '+b.t+' unexpected beat Ottavia');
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
            same(midi,String(x.item.n),tag+'MIDI');
            // Drum notes use a placeholder pitch. GM identity is checked
            // by the MIDI field and the decoded percussion articulation.
            if (!p.drums) {
              same(pitch(props,'ConcertPitch',tag),x.item.n,tag+'ConcertPitch');
              same(pitch(props,'TransposedPitch',tag),x.item.n+(p.tab?12:0),tag+'TransposedPitch');
            }
            if (p.tab) same(one(props.get('Fret')??'','Fret',tag),String(e.fret),tag+'fret');
            const tie=raw.match(/<Tie\b[^>]*>/)?.[0]??'';
            same(/\borigin=["']true["']/.test(tie),!x.last,tag+'tie out');
            same(/\bdestination=["']true["']/.test(tie),x.tie,tag+'tie in');
            if (x.tie) ties++;
            // alphaTab can infer the destination even if its GPIF flag was lost.
            const enabled=name=>/<Enable\s*\/?>/.test(props.get(name)??'');
            same(enabled('HopoOrigin'),x.legatoToNext,tag+'hammer/pull start');
            same(enabled('HopoDestination'),x.legatoFrom!==undefined,tag+'hammer/pull end');
            same((Number(field(raw,'Accent'))&1)!==0,x.staccato,tag+'staccato');
            same(props.has('Bended'),!!x.bend,tag+'bend');
            if (x.bend) {
              const [start,end]=[x.bend[0],x.bend.at(-1)];
              const mid=x.bend.length===4 ? x.bend[1] : start.map((v,i)=>(v+end[i])/2);
              const ref=[start[0],mid[0],x.bend[2]?.[0]??mid[0],end[0],start[1],mid[1],end[1]];
              const got=['OriginOffset','MiddleOffset1','MiddleOffset2','DestinationOffset','OriginValue','MiddleValue','DestinationValue']
                .map((name,i)=>{
                  const value=field(props.get('Bend'+name),'Float');
                  return value===''?null:Math.round(+value*(i<4?0.6:0.04)*1e6)/1e6;
                });
              same(got,ref,tag+'bend offsets and values');
              bends++;
            }
          }
        }
      }
      col++;
    }
  }
  same(used.size,notes.size,'GPIF orphan notes');
  return {version,crc:true,notes:occurrences,descriptions:used.size,ties,bends,playback,warnings};
}
module.exports={unpack,checkRaw,instrumentTypes};
