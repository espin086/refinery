## Why

The CI image scan failed on 8 HIGH CVEs in libc and OpenSSL that Debian had already fixed. The
Dockerfile runs `apt-get upgrade`, but the GitHub Actions build cache reused an older layer, so
the fixed packages were never installed. A red scan blocks every pull request, including ones
that change no code.

## What Changes

- The CI image build rebuilds the runtime stage on every run (`no-cache-filters: runtime`), so
  the `apt-get upgrade` layer always installs the current Debian security patches.
- The Trivy scan is unchanged: CRITICAL and HIGH, fixed CVEs only, fails the job.

## Impact

- `.github/workflows/ci.yml`, docker job only.
- The runtime stage takes longer to build in CI (apt upgrade plus wheel install). The build
  stage still comes from the cache.
