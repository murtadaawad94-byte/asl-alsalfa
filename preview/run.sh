# Keep the earlier sample videos (and 3D tests) next to the new results.
git fetch -q --depth 1 origin claude-preview-out && git archive FETCH_HEAD | tar -x -C preview-out --exclude=pictures
