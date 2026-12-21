import React from 'react';
import {Composition} from 'remotion';
import {LOOP_TAIL, VoiceShort, VoiceShortProps, sampleProps} from './VoiceShort';

const FPS = 30;

export const Root: React.FC = () => (
  <Composition
    id="VoiceShort"
    component={VoiceShort}
    fps={FPS}
    width={1080}
    height={1920}
    durationInFrames={FPS * 10}
    defaultProps={sampleProps}
    calculateMetadata={({props}: {props: VoiceShortProps}) => ({
      durationInFrames: Math.max(1, Math.ceil((props.duration + (props.loop ? LOOP_TAIL : props.endCardSeconds)) * FPS)),
    })}
  />
);
