# 0030. Tagged release for the submitted commit

Status: accepted, 2026-11-29.

## Context

The benchmark entry we compared against has community files and a tagged release. Our community files are already under
`.github/` (code of conduct, security policy, issue and pull request templates) and `CONTRIBUTING.md`. There was no tag, so a
judge had only the SHA in the submission form to find the judged code.

## Decision

- An annotated tag `v1.0.0` on the commit that adds `docs/CHANGELOG.md`; that commit is the one the owner's submission page
  names. A GitHub release with the same name carries the changelog text. The repository stays private; the release becomes
  visible when the owner makes the repository public.
- A tag never moves. If code changes before the owner submits, the next commit gets `v1.0.1` and the submission page is
  rendered again from it.
- The changelog states features in words only; it carries no measured numbers, so `docs/MEASURED.md` stays the one source.

## Undo

`gh release delete v1.0.0 --cleanup-tag` and `git revert` of this slice.
