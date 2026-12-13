# Core release process

Release only from `bigsmartben/sdd-workflow` after explicit approval.

1. Confirm `origin` points to `bigsmartben/sdd-workflow`. Review the release
   version in `pyproject.toml` and its entry in `CHANGELOG.md` on `main`.
2. Validate the exact commit to release. In a real Harness, invoke
   `speckit-init`, verify Skill discovery, and run the canonical workflow
   through review and implementation, including checkpoint recovery. Record
   the tested desktop OS versions, resolved pin, run ID, and any unverified
   targets as described in the [support policy](../../SUPPORT.md#operating-system-support).
3. Tag the validated commit and push only that tag. For the initial version:

   ```bash
   git tag -a v0.1.0 <validated-main-commit> -m "Release v0.1.0"
   git push origin refs/tags/v0.1.0
   ```

Pushing the tag runs [Create Release](release.yml). It requires the tag to
match `pyproject.toml`, builds the wheel, and verifies its Core contents and
Harness handoff before attaching it to the GitHub release. It uses GitHub
Actions' built-in token and does not publish to PyPI.

After the workflow succeeds, install from the release tag:

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<tag>' speckit-install
```
