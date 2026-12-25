# Code signing policy

A signature shows who published a program, and that nobody changed it afterwards.

## State

The files for Windows and macOS are **not signed yet**, so both systems show a warning at first launch. The [installation guide](install.md) explains how to proceed, and how to compare a download with `SHA256SUMS.txt`.

There is a second signature, which Windows and macOS don't know about. The list of checksums of a release can be signed with the project's own **update key**, as `SHA256SUMS.txt.sig` (Ed25519). LibreWispr [updates itself](install.md#new-versions) only
to files on a list that carries it. Such an update isn't stopped by the warnings, because LibreWispr has checked it, and because neither system marks the files that a program downloads as coming from the internet. It doesn't make LibreWispr a signed app: macOS may still ask for its permission again.

For Windows, the project intends to apply to the [SignPath Foundation](https://signpath.org), which signs free software without charge. This page describes the rules for that. It will say so when the first signed version is released.

## Where the files come from

- Every published file is built by [GitHub Actions](https://github.com/librewispr-org/librewispr-app/actions), on computers of GitHub, from the source code in [this repository](https://github.com/librewispr-org/librewispr-app). The [build script](../.github/workflows/build.yml) is part of it.
- Only LibreWispr's own files will be signed: `LibreWispr.exe`, `sotto-cli.exe` and the installer. Libraries of other projects, such as Qt, are included as those projects publish them.
- Each version is approved by hand before it is signed. Nothing is signed automatically.
- The private half of the update key isn't on GitHub, and no build has it. The list of a release is signed by hand on an approver's own computer, after [its files were checked](../CONTRIBUTING.md#the-update-key).

## Roles

| Role | Who |
| --- | --- |
| Authors, who may change the source code | [buck3y](https://github.com/buck3y) |
| Reviewers, who check changes proposed by others | [buck3y](https://github.com/buck3y) |
| Approvers, who allow a version to be signed | [buck3y](https://github.com/buck3y) |

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. The question to GitHub whether there is a new version is a switch in the first run, which is on and can be turned off there or in Settings. [What is stored, and when LibreWispr uses the network](privacy.md)

## Removing LibreWispr

On Windows, choose **Settings > Apps > Installed apps > LibreWispr > Uninstall**. For the other systems, see the [installation guide](install.md).

## Reporting a problem

If a file that claims to be LibreWispr behaves in an unexpected way, please [open an issue](https://github.com/librewispr-org/librewispr-app/issues/new/choose).
