# Network Engineer Tools

Current version: v0.0.2

A desktop toolkit built with Python and PySide6 for network engineers and everyday network troubleshooting. It brings IPv4 subnet calculations, network adapter IP configuration, TCP/UDP port testing, traceroute, text comparison, and batch connectivity checks into one application, with support for both Chinese and English interfaces.

- GitHub: https://github.com/zhuhezhang/network_engineer_tools
- Gitee: https://gitee.com/zhuhezhang/network_engineer_tools

## Features

### IP Address Calculator

- Calculate network information from an IPv4 address and subnet mask/prefix.
- Support subnet covering (aggregation) calculations and VLSM address planning.
- Validate input and present calculation results in a structured view for address planning and troubleshooting.

### Network Adapter IP Configuration

- View local network adapters and their IP configuration information.
- Configure IP address, subnet mask, gateway, and DNS settings, including DHCP/manual configuration workflows.
- Save commonly used configuration profiles for switching between network environments.
- Changing adapter settings on Windows may require administrator privileges. Verify all values before applying a profile.

### Tracert & Port Test

- Pure-Python traceroute via `icmplib` (no system `tracert`/`traceroute` dependency), with configurable max hops, probes per hop, and timeout.
- Port testing supports this host as a **client** or **server**, with **TCP** or **UDP**.
- Client: probe the target port and report a clear result (reachable / unreachable); optionally send a custom payload and inspect the peer response.
- Server: listen on a chosen local port; show a dialog if the port is already in use; TCP/UDP echo received data by default for two-way testing.

### Text Comparison

- Edit and compare two texts side by side to identify added, removed, and modified content.
- Display line numbers and character-level difference highlighting for precise inspection.
- Import text files using multiple character encodings.
- Search, navigate between matches, and replace text with case-sensitive, whole-word, and regular-expression options.
- Adjust text-area proportions, scale the interface font, and switch between Chinese and English.

### Batch Ping

- Probe multiple IP addresses or hostnames concurrently and continue checking at a configurable interval.
- Display live success/failure status, packet-loss rate, and latency statistics.
- Adjust the probe concurrency (default: 50; range: 1–500).
- Highlight failed targets in light red and allow table columns to be resized as needed.

### Interface and Usability

- Switch between Simplified Chinese and English.
- Scale the global interface font; use Ctrl (Cmd on macOS) + mouse wheel to zoom.
- Resize the sidebar and supported split areas; double-clicking a splitter restores its default proportions where available.

## Requirements

- Python 3.8 or newer
- pip
- Windows, Linux, or macOS (network adapter configuration capabilities depend on the operating system)

## Installation

From the project directory, install the dependencies:

```bash
python -m pip install PySide6 charset-normalizer icmplib
```

## Run

```bash
python main.py
```

## Usage Notes

- In Batch Ping, enter multiple targets, configure the interval, timeout, and concurrency, then start the check.
- Network adapter changes can interrupt the current connection. Record the existing configuration first and make sure the IP address, mask, gateway, and DNS values match the target network.
- A port-test server occupies a local port and releases it when stopped. For client/server testing, start the server first, then the client.
- To create a virtual environment on Linux, use `python3 -m venv .venv`; on Windows, use `python -m venv .venv`. Activate the environment before installing dependencies.

## Packaging

The application can be packaged with PyInstaller or Nuitka. A basic PyInstaller example is:

```bash
pyinstaller -F -w main.py
```

Nuitka can also be used to build the PySide6 application with platform-specific GUI and product settings. Single-file builds may be flagged by some security software, so test the packaged application thoroughly in the target environment before distribution.

Pushing a `v*` tag triggers GitHub Actions to build multi-platform packages with PyInstaller and publish them on [Releases](https://github.com/zhuhezhang/network_engineer_tools/releases). Before publishing, use the release script below so the tag matches `app_version.py` and both README version lines. Releases are not certificate-signed, and glibc228 compatibility builds are not published.

A typical release includes these assets (example for `v0.0.2`):

- `network_engineer_tools-v0.0.2-windows-x86_64.zip`
- `network_engineer_tools-v0.0.2-windows-x86_64.msi`
- `network_engineer_tools-v0.0.2-linux-x86_64.tar.gz`
- `network_engineer_tools-v0.0.2-linux-x86_64.deb`
- `network_engineer_tools-v0.0.2-linux-x86_64.AppImage`
- `network_engineer_tools-v0.0.2-linux-x86_64.flatpak`
- `network_engineer_tools-v0.0.2-linux-aarch64.tar.gz`
- `network_engineer_tools-v0.0.2-linux-aarch64.deb`
- `network_engineer_tools-v0.0.2-macos-aarch64.zip`
- `network_engineer_tools-v0.0.2-macos-x86_64.zip`

`.deb` / AppImage / Flatpak / MSI are best-effort packaging steps; failures there do not block the portable zip / tar.gz assets.

## Release

Use the release helper so the tag points at a commit whose version string already matches the tag. Pass the git remote with `--remote` (this repository commonly uses `github`; it may not be `origin`).

```bash
python scripts/release.py v0.0.2 --push --remote github
```

The script:

- requires no uncommitted tracked-file changes
- updates `app_version.py` and the version lines in `README.md` / `README_EN.md`
- verifies that `APP_VERSION` matches the tag
- commits the version bump
- creates an annotated tag
- pushes the current branch and tag to the given remote when `--push` is passed

To prepare the commit and tag without pushing:

```bash
python scripts/release.py v0.0.2 --remote github
git push github HEAD
git push github v0.0.2
```

Dry run (print actions only):

```bash
python scripts/release.py v0.0.2 --remote github --dry-run
```

The release workflow builds the multi-platform assets above and creates a GitHub Release after a `v*` tag is pushed. For a tag named `v0.0.2`, `APP_VERSION` and the README version lines in that commit should already be `v0.0.2`. You can also run `workflow_dispatch` from the Actions tab for a trial build (workflow artifacts only; no Release).

## License

This project’s source code is released under the [MIT License](LICENSE). Third-party dependency licenses are listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
