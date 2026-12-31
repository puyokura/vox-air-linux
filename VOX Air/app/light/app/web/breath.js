// VOX Breath Guard. Stateful filters at the 48 kHz PCM boundary; no gate or lookahead.
class BreathFilter {
  constructor(kind, hz, q=.7071) {
    const w=2*Math.PI*hz/48000,c=Math.cos(w),a=Math.sin(w)/(2*q),d=1+a;
    this.b0=(kind==='band'?a:(1-c)/2)/d;
    this.b1=kind==='band'?0:2*this.b0;
    this.b2=kind==='band'?-this.b0:this.b0;
    this.a1=-2*c/d;this.a2=(1-a)/d;this.z1=this.z2=0;
  }
  tick(x){
    const y=x*this.b0+this.z1;
    this.z1=x*this.b1-this.a1*y+this.z2;this.z2=x*this.b2-this.a2*y;
    return y;
  }
}
class BreathGuard {
  constructor(post=false){
    this.post=post;
    this.low=new BreathFilter('low',92);
    this.body=new BreathFilter('band',430,.55);
    this.hiss=new BreathFilter('band',6700,.96);
    this.burst=new BreathFilter('band',3400,.85);
    this.lo=this.mid=this.hi=this.snap=this.floor=this.shelf=0;
    this.cut=this.deess=this.tame=0;this.peaks=[0,0];
  }
  process(pcm,wind,sibilance){
    if(this.post)wind=0;
    const clamp=x=>Math.min(1,Math.max(0,x));
    const w=[0,.49,.73,.89][wind]||0;
    const s=([0,.23,.39,.55][sibilance]||0)*(this.post?.70:1);
    const alpha=1-Math.exp(-2*Math.PI*160/48000);
    for(let i=0;i<pcm.length;i++){
      const x=pcm[i],low=this.low.tick(x),mid=this.body.tick(x),hi=this.hiss.tick(x),snap=this.burst.tick(x);
      this.shelf+=alpha*(x-this.shelf);
      this.lo+=(low*low-this.lo)*.006;
      this.mid+=(mid*mid-this.mid)*.004;
      this.hi+=(hi*hi-this.hi)*.012;
      this.snap+=(snap*snap-this.snap)*.022;
      this.floor+=(this.snap-this.floor)*.0004;
      // A voiced vowel has significant low-mid energy, unlike a wind hit.
      const pop=w*clamp((this.lo-1.8*this.mid-.000025)/(this.lo+.00012));
      const ess=s*clamp((this.hi-.18*this.mid-.000002)/(this.hi+.000012));
      const stop=w*.33*clamp((this.snap-4*this.floor-.45*this.mid-.00002)/(this.snap+.00004));
      this.cut+=(pop-this.cut)*(pop>this.cut?.019:.00035);
      this.deess+=(ess-this.deess)*(ess>this.deess?.027:.0006);
      this.tame+=(stop-this.tame)*(stop>this.tame?.04:.0016);
      this.peaks[0]=Math.max(this.peaks[0],this.cut,this.tame);
      this.peaks[1]=Math.max(this.peaks[1],this.deess);
      const y=x-this.cut*this.shelf-this.deess*hi-this.tame*snap;
      if(w||s||this.cut+this.deess+this.tame>1e-6)pcm[i]=Math.max(-1,Math.min(1,y));
    }
    return pcm;
  }
  meter(){const p=this.peaks;this.peaks=[0,0];return p;}
}
