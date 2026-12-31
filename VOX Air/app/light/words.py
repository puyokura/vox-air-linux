"""What kind of utterance is it?"""
import re
_end = r"[、。，．!！?？…・~〜\s]*"
FILLER = re.compile(rf"^(え+っ?と+[ーぉお]*|あの+[ーぉおう]*|その+[ーぉお]+|えーっと|ええっと|う[ーぅう]+ん*|ん[ーんっ]*|まあ|なんか){_end}$")
LAUGH = re.compile(rf"^([あわうえいンんっッーぁ]*[はひふへほハヒフヘホくクwｗ笑][はひふへほハヒフヘホくクっッーぁぃぅぇぉw、ｗ笑]+{_end})+$")
CRY = re.compile(rf"^(う+わ[ーあぁっ]*|わ[ーあぁっ]+|お[ーおぉっ]+|え[ーえぇ]+|あ[ーあぁ]+|きゃ[ーあぁっ]*|ぎゃ[ーあぁっ]*|ひ[ーいぃっ]+|ふう+|はあ+|はぁ+|ふー+|はー+){_end}$")
NOT = re.compile(r"^(はは|ほほ|ひひ|へへ)?(はい|ふく|ほか|くく)$")
def kind(t):
    """'voice': a laugh or a cry, better heard than translated; 'skip': says nothing; 'talk': translate."""
    t = t.strip()
    if not re.sub(r"[\W_]", "", t): return "skip"
    if LAUGH.match(t) and not NOT.match(re.sub(r"[\W_]", "", t)): return "voice"
    if CRY.match(t): return "voice"
    return "skip" if FILLER.match(t) else "talk"
