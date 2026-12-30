# Keep the earlier sample videos next to the new results.
git fetch -q --depth 1 origin claude-preview-out && git archive FETCH_HEAD | tar -x -C preview-out --exclude=pictures

# A 3D test scene rendered with Blender (Cycles on the CPU).
sudo apt-get install -y -qq libxi6 libxkbcommon0 libsm6 libgl1 libxrender1 libxxf86vm1 libxfixes3 libegl1 >/dev/null 2>&1 || true
V=$(curl -s https://download.blender.org/release/Blender4.5/ | grep -o 'blender-4\.5\.[0-9]*-linux-x64\.tar\.xz' | sort -V | tail -1)
echo "Blender: $V"
(cd /tmp && curl -sL -o b.tar.xz "https://download.blender.org/release/Blender4.5/$V" && tar -xf b.tar.xz)
B="/tmp/${V%.tar.xz}/blender"
mkdir -p preview-out/3d /tmp/frames
start=$(date +%s)
NO_VOLUME=1 "$B" -b --python-exit-code 1 -P preview/blender/marsh.py -- /tmp/frames/ 6 720 1280 16 15 2>&1 \
  | grep -E "^Time:|built|rror|no " | tee preview-out/3d/render.log
echo "render took $(( $(date +%s) - start )) s" | tee -a preview-out/3d/render.log
ffmpeg -y -loglevel error -framerate 15 -i /tmp/frames/f_%04d.jpg \
  -vf "minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1,scale=1080:1920:flags=lanczos" \
  -c:v libx264 -crf 17 -preset slow -pix_fmt yuv420p preview-out/3d/marsh.mp4
cp /tmp/frames/f_0001.jpg /tmp/frames/f_0045.jpg /tmp/frames/f_0090.jpg preview-out/3d/ 2>/dev/null || true
ls -la preview-out/3d
