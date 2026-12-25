# Keep the sample videos of the last preview (glass, mix of photos and animation) next to the new contact sheets.
git fetch -q --depth 1 origin claude-preview-out && git archive FETCH_HEAD | tar -x -C preview-out
