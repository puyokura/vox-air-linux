// AudioWorklet capture processor: forwards mono Float32 frames to the main thread.
class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._silence = new Float32Array(128);
  }

  process(inputs) {
    const input = inputs[0];
    if (input && input[0] && input[0].length) {
      const ch = input[0];
      const copy = new Float32Array(ch.length);
      copy.set(ch);
      this.port.postMessage(copy, [copy.buffer]);
    }
    // Keep the processor alive; output stays silent (we do not write outputs).
    return true;
  }
}

registerProcessor("pcm-capture", PcmCaptureProcessor);

// 48 kHz mono PCM ring. No timer per packet, no heap allocations per sample.
class VoxPlayout extends AudioWorkletProcessor {
  constructor(){
    super();this.ring=new Float32Array(96000);this.lead=80;this.floor=60;this.auto=true;this.reset();
    this.port.onmessage=({data:m})=>{
      if(m.type==='reset')this.reset();
      else if(m.type==='lead'){this.quick=!!m.quick;this.floor=m.floor||60;this.lead=m.ms;this.auto=m.auto;this.target=m.ms;}
      else if(m.type==='pcm')this.push(m.samples,m.time,m.capture);
    };
  }
  reset(){this.pos=this.end=this.underruns=this.drops=this.fade=this.count=this.jitter=this.peak=this.extra=0;
    this.got=0;this.punctual=null;this.behind=0;this.last=null;this.target=this.lead;this.wait=-1;this.playing=false;this.correction=0;this.scheduled=0;}
  push(samples,now,stamp){
    const n=samples.length,queued=this.end-this.pos;
    if(!n||n>48000)return;
    // How late this packet is against the most punctual ones, and the worst of the last 10 s or so.
    this.clock=now-this.got/48;this.got+=n;
    this.punctual=this.punctual===null?this.clock:Math.min(this.punctual+n*2e-5,this.clock);
    this.behind=this.quick?this.clock-this.punctual:0;
    this.peak=Math.max(this.behind,this.peak*(1-n*1.2e-6));
    if(this.last!==null){
      const late=now-this.last-n/48;
      this.jitter=.88*this.jitter+.12*Math.min(300,Math.abs(late));
      if(this.auto){
        const goal=Math.min(240,Math.max(this.floor,this.quick?this.peak+8:this.floor-20+3*this.jitter));
        this.target=Math.max(goal,this.target-1);
      }
    }
    this.last=now;
    if(queued+n>this.ring.length-2){this.pos=this.end;this.wait=-1;this.playing=false;this.drops++;}
    if(!this.playing && this.wait<0)this.wait=Math.round(this.target*sampleRate/1000);
    const pre=(this.end-this.pos)/48+Math.max(0,this.wait)*1000/sampleRate;
    this.scheduled=stamp===undefined?0:now-stamp+pre;
    this.extra=this.auto&&this.playing?pre+this.behind-this.target:0;
    // Slow clock recovery only: never change pitch by more than ~5 cents.
    this.correction=this.auto&&this.playing?Math.min(.003,Math.max(-.003,(pre+this.behind-this.target)/14000)):0;
    for(let i=0;i<n;i++)this.ring[this.end++%this.ring.length]=samples[i];
  }
  process(inputs,outputs){
    const y=outputs[0][0],step=48000/sampleRate*(1+this.correction),cap=this.ring.length;
    // Too much is waiting: leave out a piece of the silence between words.
    if(this.playing&&this.extra>4&&this.end-this.pos>480){
      let top=0;for(let k=0,p=Math.floor(this.pos);k<256;k++)top=Math.max(top,Math.abs(this.ring[(p+k)%cap]));
      if(top<.003){this.pos+=128;this.extra-=128/48;}
    }
    for(let i=0;i<y.length;i++){
      if(!this.playing){
        if(this.wait<0||this.wait-->0){y[i]=0;continue;}
        this.playing=true;this.fade=0;
      }
      const left=this.end-this.pos;
      if(left<1){
        this.playing=false;this.underruns++;this.pos=this.end;this.wait=-1;
        if(this.auto)this.target=Math.min(240,this.target+(this.quick?15:45));
        y[i]=0;continue;
      }
      const p=Math.floor(this.pos),a=this.ring[p%cap],b=p+1<this.end?this.ring[(p+1)%cap]:a;
      y[i]=(a+(b-a)*(this.pos-p))*Math.min(1,++this.fade/160,left/160);this.pos+=step;
    }
    if(++this.count%32===0)this.port.postMessage({queued:Math.max(0,this.end-this.pos)/48,target:this.target,
      jitter:this.jitter,underruns:this.underruns,drops:this.drops,scheduled:this.scheduled});
    return true;
  }
}
registerProcessor('vox-playout',VoxPlayout);
