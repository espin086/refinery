# Container image

## ADDED Requirements

### Requirement: The CI image is scanned with current security patches

The CI build SHALL install the current Debian security updates in the runtime stage on every
run, and SHALL NOT reuse a cached layer for that step, so the vulnerability scan judges the
packages the image would ship today.

#### Scenario: A Debian fix ships after the cache was written
- **WHEN** Debian publishes a fixed version of a package in the runtime image and the build cache holds an older upgrade layer
- **THEN** the CI build SHALL install the fixed version and the scan SHALL NOT report that CVE
