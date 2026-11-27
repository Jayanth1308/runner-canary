# Runner canary

Ephemeral CI runner images. A runner stays up through self-update, and a new image is watched on a canary before it becomes the default.

`promote` returns `held` when the canary fails and `promoted` when it passes. The workflow runs the canary job first. The wider rollout job starts only after that job succeeds.

```bash
python -m unittest discover -s runner
```
