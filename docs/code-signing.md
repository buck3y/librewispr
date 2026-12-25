# Code signing policy

A signature shows who published a program, and that nobody changed it afterwards.

## State

The files for Windows and macOS are **not signed yet**, so both systems show a warning at first launch. The [installation guide](install.md) explains how to proceed, and how to compare a download with `SHA256SUMS.txt`.

For Windows, the project intends to apply to the [SignPath Foundation](https://signpath.org), which signs free software without charge. This page describes the rules for that. It will say so when the first signed version is released.

## Where the files come from

- Every published file is built by [GitHub Actions](https://github.com/librewispr-org/librewispr-app/actions), on computers of GitHub, from the source code in [this repository](https://github.com/librewispr-org/librewispr-app). The [build script](../.github/workflows/build.yml) is part of it.
- Only LibreWispr's own files will be signed: `LibreWispr.exe`, `sotto-cli.exe` and the installer. Libraries of other projects, such as Qt, are included as those projects publish them.
- Each version is approved by hand before it is signed. Nothing is signed automatically.

## Roles

| Role | Who |
| --- | --- |
| Authors, who may change the source code | [buck3y](https://github.com/buck3y) |
| Reviewers, who check changes proposed by others | [buck3y](https://github.com/buck3y) |
| Approvers, who allow a version to be signed | [buck3y](https://github.com/buck3y) |

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. [What is stored, and when LibreWispr uses the network](privacy.md)

## Removing LibreWispr

On Windows, choose **Settings > Apps > Installed apps > LibreWispr > Uninstall**. For the other systems, see the [installation guide](install.md).

## Reporting a problem

If a file that claims to be LibreWispr behaves in an unexpected way, please [open an issue](https://github.com/librewispr-org/librewispr-app/issues/new/choose).
