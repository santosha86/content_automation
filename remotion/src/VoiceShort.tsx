import React from 'react';
import {AbsoluteFill, Html5Audio, Sequence, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

// Paper style: same palette as the carousel and the slide video.
const PAPER = '#F3F0E8', CARD = '#ECE8DE', INK = '#2B2A28', GREY = '#9A968C', ORANGE = '#D97757', LINE = '#CFC9BB';
const SERIF = 'Charter, "Bitstream Charter", Georgia, serif';
const SANS = 'Inter, "Helvetica Neue", Arial, sans-serif';
const WORDS_PER_CAPTION = 4;

export type Beat = {title: string; accent: string; bullets: string[]; start: number; end: number; bulletsAt: number[]};
export type Word = {w: string; start: number; end: number};
export type VoiceShortProps = {
  title: string; series: string; handle: string; byline: string; endCard: string; endCardSeconds: number;
  audioSrc: string; duration: number; beats: Beat[]; words: Word[];
};

const useIn = (delay = 0) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  return spring({frame: f - delay, fps, config: {damping: 200}});
};

const BeatView: React.FC<{beat: Beat; index: number; total: number}> = ({beat, index, total}) => {
  const {fps} = useVideoConfig();
  const t = useIn(0), a = useIn(8);
  const numbered = index > 0 && index < total - 1;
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
      <div style={{marginTop: 60}}>
        {beat.bullets.map((b, i) => (
          <Bullet key={i} text={b} delay={Math.max(0, Math.round(((beat.bulletsAt[i] ?? beat.start) - beat.start) * fps))} />
        ))}
      </div>
    </div>
  );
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

const Captions: React.FC<{words: Word[]}> = ({words}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = f / fps;
  let cur = -1;
  for (let i = 0; i < words.length && words[i].start <= t; i++) cur = i;
  if (cur < 0) return null;
  const c0 = cur - (cur % WORDS_PER_CAPTION);
  const chunk = words.slice(c0, c0 + WORDS_PER_CAPTION);
  if (t > chunk[chunk.length - 1].end + 0.4) return null;
  return (
    <div style={{position: 'absolute', left: 110, right: 110, top: 1440, textAlign: 'center', fontFamily: SANS,
      fontWeight: 700, fontSize: 58, color: INK, lineHeight: 1.3}}>
      {chunk.map((w, i) => (
        <span key={i} style={{color: c0 + i === cur ? ORANGE : INK}}>{w.w} </span>
      ))}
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

export const VoiceShort: React.FC<VoiceShortProps> = (p) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = f / fps;
  const current = Math.max(0, p.beats.findIndex((b) => t >= b.start && t < b.end));
  return (
    <AbsoluteFill style={{background: PAPER}}>
      <div style={{position: 'absolute', inset: 56, background: CARD, borderRadius: 18}} />
      <div style={{position: 'absolute', left: 130, right: 130, top: 150, display: 'flex', justifyContent: 'space-between',
        fontFamily: SANS, fontSize: 28, letterSpacing: 5, color: GREY}}>
        <span>{p.series.toUpperCase()}</span>
        <span>{current + 1}/{p.beats.length}</span>
      </div>
      {p.beats.map((b, i) => (
        <Sequence key={i} from={Math.round(b.start * fps)} durationInFrames={Math.max(1, Math.round((b.end - b.start) * fps))}>
          <BeatView beat={b} index={i} total={p.beats.length} />
        </Sequence>
      ))}
      <Captions words={p.words} />
      <div style={{position: 'absolute', left: 130, right: 130, bottom: 150, borderTop: `2px solid ${LINE}`, paddingTop: 36,
        display: 'flex', justifyContent: 'space-between', fontFamily: SANS, fontSize: 28, color: GREY, whiteSpace: 'nowrap'}}>
        <span>{p.byline}</span>
        <span>{p.handle}</span>
      </div>
      <div style={{position: 'absolute', left: 0, bottom: 0, height: 10, background: ORANGE,
        width: `${Math.min(100, (t / p.duration) * 100)}%`}} />
      <Sequence from={Math.round(p.duration * fps)}>
        <EndCard title={p.title} text={p.endCard} handle={p.handle} />
      </Sequence>
      {p.audioSrc && <Html5Audio src={staticFile(p.audioSrc)} />}
    </AbsoluteFill>
  );
};

// Shown in `npm run studio` only; real renders always pass props.json from Python.
export const sampleProps: VoiceShortProps = {
  title: 'RAG or fine-tuning?', series: 'Architecture in 60', handle: 'Architecture, not hype.',
  byline: 'SANTOSH · DATA & AI ARCHITECT', endCard: 'Follow for the next one.', endCardSeconds: 2, audioSrc: '', duration: 8,
  beats: [
    {title: 'Most teams pick wrong', accent: 'on day one', bullets: [], start: 0, end: 3, bulletsAt: []},
    {title: 'Start with retrieval', accent: '', bullets: ['Fresh data', 'Cheap to change'], start: 3, end: 6, bulletsAt: [3.8, 4.8]},
    {title: 'Tune only for style', accent: 'not facts', bullets: [], start: 6, end: 8, bulletsAt: []},
  ],
  words: [],
};
