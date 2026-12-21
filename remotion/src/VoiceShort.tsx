import React, {useMemo} from 'react';
import {AbsoluteFill, Html5Audio, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

// Paper style: same palette as the carousel and the slide video.
const PAPER = '#F3F0E8', CARD = '#ECE8DE', INK = '#2B2A28', GREY = '#9A968C', ORANGE = '#D97757', LINE = '#CFC9BB';
const SERIF = 'Charter, "Bitstream Charter", Georgia, serif';
const SANS = 'Inter, "Helvetica Neue", Arial, sans-serif';

// Retention rules from the short-form research:
const WORDS_PER_CAPTION = 3;   // captions follow the voice word by word, in short chunks
const CUT_EVERY = 3;           // seconds: the picture changes at least every 2 to 4 s (punch-in)
const PUNCH = 1.08;            // zoom of a punch-in
export const LOOP_TAIL = 0.5;  // seconds of the opening picture after the voice, so a replay looks continuous

export type Beat = {title: string; accent: string; bullets: string[]; start: number; end: number; bulletsAt: number[]};
export type Word = {w: string; start: number; end: number};
export type VoiceShortProps = {
  title: string; series: string; handle: string; byline: string; endCard: string; endCardSeconds: number;
  loop: boolean; audioSrc: string; duration: number; beats: Beat[]; words: Word[];
};

const useIn = (delay = 0) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  return spring({frame: f - delay, fps, config: {damping: 200}});
};

// Punch-in camera: inside a beat, switch between normal and zoomed every CUT_EVERY seconds
// (none in the beat's last 1.5 s, where the next beat already changes the picture).
// Each switch takes 4 frames, so it reads as an editor's punch cut, not a slow drift.
const Punch: React.FC<{length: number; children: React.ReactNode}> = ({length, children}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const cuts: number[] = [];
  for (let c = CUT_EVERY; c <= length - 1.5; c += CUT_EVERY) cuts.push(Math.round(c * fps));
  const n = cuts.filter((c) => f >= c).length;
  const zoom = (k: number) => (k % 2 ? PUNCH : 1);
  const s = n === 0 ? 1 : interpolate(f - cuts[n - 1], [0, 4], [zoom(n - 1), zoom(n)], {extrapolateRight: 'clamp'});
  return <AbsoluteFill style={{transform: `scale(${s})`, transformOrigin: '50% 40%'}}>{children}</AbsoluteFill>;
};

const Bullet: React.FC<{text: string; delay: number}> = ({text, delay}) => {
  const p = useIn(delay);
  return (
    <div style={{fontFamily: SANS, fontSize: 52, color: INK, lineHeight: 1.3, padding: '26px 0 26px 62px',
      borderBottom: `2px solid ${LINE}`, position: 'relative', opacity: p, transform: `translateX(${(1 - p) * -60}px)`}}>
      <div style={{position: 'absolute', left: 4, top: 48, width: 24, height: 24, borderRadius: 12, background: ORANGE}} />
      {text}
    </div>
  );
};

const Bullets: React.FC<{beat: Beat}> = ({beat}) => {
  const {fps} = useVideoConfig();
  return (
    <div style={{marginTop: 60}}>
      {beat.bullets.map((b, i) => (
        <Bullet key={i} text={b} delay={Math.max(0, Math.round(((beat.bulletsAt[i] ?? beat.start) - beat.start) * fps))} />
      ))}
    </div>
  );
};

// Beat 1 is the hook: big and fully drawn from frame 0 (no fade-in), so the very first frame
// already shows the claim, and the loop tail can end on exactly this picture.
const HookView: React.FC<{beat: Beat}> = ({beat}) => (
  <div style={{position: 'absolute', left: 120, right: 120, top: 480}}>
    <div style={{fontFamily: SERIF, fontWeight: 700, fontSize: 128, color: INK, lineHeight: 1.05}}>{beat.title}</div>
    {beat.accent && <div style={{fontFamily: SERIF, fontWeight: 700, fontSize: 128, color: ORANGE, lineHeight: 1.05, marginTop: 10}}>{beat.accent}</div>}
    <Bullets beat={beat} />
  </div>
);

const BeatView: React.FC<{beat: Beat; index: number; total: number}> = ({beat, index, total}) => {
  const t = useIn(0), a = useIn(6);
  const numbered = index < total - 1;
  return (
    <div style={{position: 'absolute', left: 130, right: 130, top: 420}}>
      {numbered && (
        <div style={{fontFamily: SANS, fontWeight: 700, fontSize: 150, color: ORANGE, lineHeight: 1, marginBottom: 30, opacity: t}}>
          {String(index).padStart(2, '0')}
          <span style={{fontSize: 52, color: GREY, fontWeight: 400}}>/{String(total - 2).padStart(2, '0')}</span>
        </div>
      )}
      <div style={{fontFamily: SERIF, fontWeight: 600, fontSize: 100, color: INK, lineHeight: 1.1,
        opacity: t, transform: `translateY(${(1 - t) * 50}px)`}}>{beat.title}</div>
      {beat.accent && (
        <div style={{fontFamily: SERIF, fontWeight: 600, fontSize: 100, color: ORANGE, lineHeight: 1.1,
          opacity: a, transform: `translateY(${(1 - a) * 50}px)`}}>{beat.accent}</div>
      )}
      <Bullets beat={beat} />
    </div>
  );
};

// Short caption chunks: at most WORDS_PER_CAPTION words, and a new chunk after a clause ends
// or after a pause, so one chunk never spans two thoughts.
export const chunkWords = (words: Word[]): number[][] => {
  const chunks: number[][] = [];
  let cur: number[] = [];
  words.forEach((w, i) => {
    const prev = words[i - 1];
    const brk = cur.length >= WORDS_PER_CAPTION || (prev !== undefined && (/[.,!?;:]$/.test(prev.w.trim()) || w.start - prev.end > 0.5));
    if (cur.length && brk) {
      chunks.push(cur);
      cur = [];
    }
    cur.push(i);
  });
  if (cur.length) chunks.push(cur);
  return chunks;
};

// Word-by-word captions: the word being spoken turns orange and pops.
const Captions: React.FC<{words: Word[]; t: number}> = ({words, t}) => {
  const {fps} = useVideoConfig();
  const chunks = useMemo(() => chunkWords(words), [words]);
  let cur = -1;
  for (let i = 0; i < words.length && words[i].start <= t; i++) cur = i;
  if (cur < 0) return null;
  const chunk = chunks.find((c) => c.includes(cur));
  if (!chunk || t > words[chunk[chunk.length - 1]].end + 0.4) return null;
  const pop = interpolate((t - words[cur].start) * fps, [0, 4], [1.18, 1], {extrapolateRight: 'clamp'});
  return (
    <div style={{position: 'absolute', left: 90, right: 90, top: 1380, textAlign: 'center'}}>
      <span style={{display: 'inline-block', background: 'rgba(255,255,255,0.92)', borderRadius: 22, padding: '18px 30px',
        fontFamily: SANS, fontWeight: 800, fontSize: 68, color: INK, lineHeight: 1.25}}>
        {chunk.map((i) => (
          <span key={i} style={{display: 'inline-block', margin: '0 10px', color: i === cur ? ORANGE : INK,
            transform: `scale(${i === cur ? pop : 1})`}}>{words[i].w.trim()}</span>
        ))}
      </span>
    </div>
  );
};

const EndCard: React.FC<{title: string; text: string; handle: string}> = ({title, text, handle}) => {
  const a = useIn(0), b = useIn(10);
  return (
    <AbsoluteFill style={{background: PAPER, justifyContent: 'center', padding: 130}}>
      <div style={{fontFamily: SERIF, fontWeight: 600, fontSize: 92, color: INK, lineHeight: 1.15, opacity: a}}>{title}</div>
      <div style={{fontFamily: SANS, fontSize: 52, color: ORANGE, marginTop: 60, opacity: b}}>{text}</div>
      <div style={{fontFamily: SANS, fontSize: 34, color: GREY, marginTop: 30, opacity: b}}>{handle}</div>
    </AbsoluteFill>
  );
};

// Series label, beat counter, footer and progress bar, drawn for time t.
const Chrome: React.FC<{p: VoiceShortProps; t: number}> = ({p, t}) => {
  const current = Math.max(0, p.beats.findIndex((b) => t >= b.start && t < b.end));
  return (
    <>
      <div style={{position: 'absolute', left: 130, right: 130, top: 150, display: 'flex', justifyContent: 'space-between',
        fontFamily: SANS, fontSize: 28, letterSpacing: 5, color: GREY}}>
        <span>{p.series.toUpperCase()}</span>
        <span>{current + 1}/{p.beats.length}</span>
      </div>
      <div style={{position: 'absolute', left: 130, right: 130, bottom: 150, borderTop: `2px solid ${LINE}`, paddingTop: 36,
        display: 'flex', justifyContent: 'space-between', fontFamily: SANS, fontSize: 28, color: GREY, whiteSpace: 'nowrap'}}>
        <span>{p.byline}</span>
        <span>{p.handle}</span>
      </div>
      <div style={{position: 'absolute', left: 0, bottom: 0, height: 10, background: ORANGE,
        width: `${Math.min(100, (t / p.duration) * 100)}%`}} />
    </>
  );
};

export const VoiceShort: React.FC<VoiceShortProps> = (p) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = f / fps;
  const tail = t >= p.duration;
  const hook = p.beats[0];
  return (
    <AbsoluteFill style={{background: PAPER}}>
      <div style={{position: 'absolute', inset: 56, background: CARD, borderRadius: 18}} />
      {p.beats.map((b, i) => (
        <Sequence key={i} from={Math.round(b.start * fps)} durationInFrames={Math.max(1, Math.round((b.end - b.start) * fps))}>
          <Punch length={b.end - b.start}>
            {i === 0 ? <HookView beat={b} /> : <BeatView beat={b} index={i} total={p.beats.length} />}
          </Punch>
        </Sequence>
      ))}
      {/* Loop: after the voice, replay the silent opening picture so the last frame matches the first. */}
      {p.loop && hook && (
        <Sequence from={Math.round(p.duration * fps)}>
          <Punch length={hook.end - hook.start}><HookView beat={hook} /></Punch>
        </Sequence>
      )}
      <Captions words={p.words} t={tail ? -1 : t} />
      <Chrome p={p} t={tail && p.loop ? 0 : Math.min(t, p.duration)} />
      {!p.loop && (
        <Sequence from={Math.round(p.duration * fps)}>
          <EndCard title={p.title} text={p.endCard} handle={p.handle} />
        </Sequence>
      )}
      {p.audioSrc && <Html5Audio src={staticFile(p.audioSrc)} />}
    </AbsoluteFill>
  );
};

// Shown in `npm run studio` only; real renders always pass props.json from Python.
export const sampleProps: VoiceShortProps = {
  title: 'RAG or fine-tuning?', series: 'Architecture in 60', handle: 'Architecture, not hype.',
  byline: 'SANTOSH · DATA & AI ARCHITECT', endCard: 'Follow for the next one.', endCardSeconds: 2, loop: true,
  audioSrc: '', duration: 8,
  beats: [
    {title: 'Most teams pick wrong', accent: 'on day one', bullets: [], start: 0, end: 3, bulletsAt: []},
    {title: 'Start with retrieval', accent: '', bullets: ['Fresh data', 'Cheap to change'], start: 3, end: 6, bulletsAt: [3.8, 4.8]},
    {title: 'Tune only for style', accent: 'not facts', bullets: [], start: 6, end: 8, bulletsAt: []},
  ],
  words: [],
};
