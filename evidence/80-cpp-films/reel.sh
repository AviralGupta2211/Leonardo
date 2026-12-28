#!/bin/bash
# Joins the two cards and the four finals into the reel, with half-second dissolves in picture
# and sound. Run from the repository root after every film has been rendered in final mode:
#
#   for n in reel break endgame flood event-horizon; do make -C films film NAME=$n && ./films/build/$n --mode final; done
#   evidence/80-cpp-films/reel.sh renders/reel.mp4
#
# The lengths are fixed by the films: cards 2.5 s and 4 s, films 10, 10, 11 and 19.75 s.
# The films peak at -1.07 dBTP and the AAC encode adds a little, so the mix is lowered by 0.7 dB.
set -euo pipefail
out="${1:-renders/reel.mp4}"
r=renders
D=0.5
norm="fps=24,format=yuv420p,settb=AVTB"
ffmpeg -v error -y \
  -i $r/reel/final/reel-final.mp4 \
  -i $r/break/final/break-final.mp4 \
  -i $r/endgame/final/endgame-final.mp4 \
  -i $r/flood/final/flood-final.mp4 \
  -i $r/event-horizon/final/event-horizon-final.mp4 \
  -filter_complex "
    [0:v]trim=0:2.5,setpts=PTS-STARTPTS,$norm[v0]; [0:a]atrim=0:2.5,asetpts=PTS-STARTPTS[a0];
    [0:v]trim=2.5:6.5,setpts=PTS-STARTPTS,$norm[v5]; [0:a]atrim=2.5:6.5,asetpts=PTS-STARTPTS[a5];
    [1:v]$norm[v1]; [2:v]$norm[v2]; [3:v]$norm[v3]; [4:v]$norm[v4];
    [v0][v1]xfade=transition=fade:duration=$D:offset=2.0[x1];
    [x1][v2]xfade=transition=fade:duration=$D:offset=11.5[x2];
    [x2][v3]xfade=transition=fade:duration=$D:offset=21.0[x3];
    [x3][v4]xfade=transition=fade:duration=$D:offset=31.5[x4];
    [x4][v5]xfade=transition=fade:duration=$D:offset=50.75[v];
    [a0][1:a]acrossfade=d=$D:c1=tri:c2=tri[y1];
    [y1][2:a]acrossfade=d=$D:c1=tri:c2=tri[y2];
    [y2][3:a]acrossfade=d=$D:c1=tri:c2=tri[y3];
    [y3][4:a]acrossfade=d=$D:c1=tri:c2=tri[y4];
    [y4][a5]acrossfade=d=$D:c1=tri:c2=tri[am]; [am]volume=-0.7dB[a]" \
  -map "[v]" -map "[a]" \
  -c:v libx264 -preset slow -crf 20 -profile:v high -pix_fmt yuv420p \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv \
  -c:a aac -b:a 256k -ar 48000 -movflags +faststart "$out"
echo "wrote $out"
