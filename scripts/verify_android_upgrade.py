"""Fail the release if Android would reject replacement of the delivered APK."""
import re
import subprocess
import sys
from pathlib import Path


def identity(tools: Path, apk: Path) -> tuple[str, int, str]:
    sig = subprocess.check_output([tools / 'apksigner', 'verify', '--print-certs', apk], text=True)
    matches = re.findall(
        r'^\s*(?:Signer #\d+|V[123](?:\.\d+)? Signer(?::\s*\([^)]*\)|:| #\d+:)) '
        r'certificate SHA-256 digest:[ \t]*([0-9a-fA-F:]+)[ \t]*$', sig, re.M,
    )
    certs = [digest.replace(':', '').lower() for digest in matches]
    if len(certs) != 1 or not re.fullmatch(r'[a-f0-9]{64}', certs[0]):
        raise SystemExit('Expected exactly one signing certificate in APK')
    badging = subprocess.check_output([tools / 'aapt', 'dump', 'badging', apk], text=True)
    package = re.search(r"^package: name='([^']+)' versionCode='([0-9]+)'", badging, re.M)
    if not package:
        raise SystemExit('APK package identity is missing')
    return package[1], int(package[2]), certs[0]


def main() -> None:
    tools, previous, new = map(Path, sys.argv[1:])
    old_package, old_version, old_cert = identity(tools, previous)
    new_package, new_version, new_cert = identity(tools, new)
    if old_package != new_package or old_cert != new_cert or new_version <= old_version:
        raise SystemExit('Upgrade rejected: package, signing certificate or versionCode does not match update rules')
    print(f'In-place upgrade verified: {new_package}, versionCode {old_version} -> {new_version}; same certificate SHA-256: {new_cert}')


if __name__ == '__main__':
    main()
