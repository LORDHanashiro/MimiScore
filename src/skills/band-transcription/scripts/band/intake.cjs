'use strict';
// Internal worker. The caller supplies bounded file bytes on stdin, never an
// external path. Select only the requested GP decoder, with no text fallback.
const fs = require('node:fs');
const path = require('node:path');
const a = require(process.env.NODE_PATH
  ? path.join(process.env.NODE_PATH, '@coderline/alphatab') : '@coderline/alphatab');

function inspect(data, format) {
  const importer = a.Environment.buildImporters().find(i => i.name === format);
  const settings = new a.Settings();
  settings.importer.maxDecodingBufferSize = 32 * 1024 * 1024;
  importer.init(a.io.ByteBuffer.fromBuffer(data), settings);
  const score = importer.readScore();
  if (!score.masterBars.length || score.masterBars.length > 8192 ||
      !score.tracks.length || score.tracks.length > 128) throw Error();

  const markers = [], meters = [], tempi = [], starts = [], active = new Set();
  const pickups = [], repeats = [];
  let end = 0, free = false, linear = false;
  for (const [i, b] of score.masterBars.entries()) {
    const duration = b.calculateDuration();
    if (!Number.isFinite(duration) || duration <= 0 || b.start !== end) throw Error();
    starts.push(b.start);
    end += duration;
    if (b.isAnacrusis) pickups.push(i + 1);
    if (b.isFreeTime) free = true;
    if (b.isRepeatStart || b.isRepeatEnd || b.alternateEndings || b.directions?.size)
      repeats.push(i + 1);
    meters.push([b.start, b.timeSignatureNumerator, b.timeSignatureDenominator]);
    for (const t of b.tempoAutomations) {
      if (!(t.ratioPosition >= 0 && t.ratioPosition <= 1)) throw Error();
      tempi.push([b.start + Math.round(duration * t.ratioPosition), t.value]);
      if (t.isLinear) linear = true;
    }
    if (b.section) {
      const label = [b.section.marker, b.section.text].filter(Boolean).join(' ');
      markers.push([b.start, label.slice(0, 160)]);
    }
  }
  if (!tempi.some(([tick]) => tick === 0)) tempi.unshift([0, score.tempo]);
  const tracks = score.tracks.map(track => {
    let notes = 0, first = null, last = null;
    const staves = [];
    for (const staff of track.staves) {
      const tab = !!staff.showTablature && !staff.isPercussion;
      staves.push({percussion: staff.isPercussion, capo: staff.capo,
        tuning: tab ? [...staff.tuning] : null, transposition: staff.transpositionPitch});
      for (const [i, bar] of staff.bars.entries()) {
        for (const v of bar.voices) for (const beat of v.beats) {
          const count = beat.notes.filter(n => !n.isTieDestination).length;
          if (!count) continue;
          notes += count;
          active.add(i + 1);
          const tick = beat.absolutePlaybackStart;
          if (!Number.isFinite(tick)) throw Error();
          first = first === null ? tick : Math.min(first, tick);
          last = last === null ? tick : Math.max(last, tick);
        }
      }
    }
    return {name: track.name.slice(0, 160), staves, notes, first, last};
  });
  return {title: score.title.slice(0, 160), ppq: 960, starts, end, tempi,
    meters, markers, pickups, repeats, free, linear, tracks, active: [...active]};
}

try {
  const result = inspect(fs.readFileSync(0), process.argv[2]);
  process.stdout.write(JSON.stringify(result));
} catch {
  process.exitCode = 1;
}
