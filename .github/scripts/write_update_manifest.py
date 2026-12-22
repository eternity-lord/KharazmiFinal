"""Write the update manifest from the actual release Android Gradle configuration."""
import argparse
import json
import re
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('version')
    parser.add_argument('output', type=Path)
    for channel in ('original', 'redesign'):
        parser.add_argument(f'--{channel}', type=Path, help='Gradle config of a signed APK included in the release')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', args.version):
        parser.error('Expected a numeric version')
    android = {}
    for channel in ('original', 'redesign'):
        path = getattr(args, channel)
        if path is None:
            continue
        config = path.read_text(encoding='utf-8')
        name = re.search(r'^\s*versionName\s*=\s*"([0-9.]+)"\s*$', config, re.M)
        code = re.search(r'^\s*versionCode\s*=\s*([0-9]+)\s*$', config, re.M)
        edition = f'buildConfigField("String", "UPDATE_CHANNEL", buildConfigString("{channel}"))'
        if name is None or name[1] != args.version or code is None or not 0 < int(code[1]) <= 2_100_000_000 or edition not in config:
            parser.error(f'{channel} build does not match the release version/channel')
        android[channel] = int(code[1])
    if not android:
        parser.error('Include at least one published Android channel')
    args.output.write_text(json.dumps({'schema': 1, 'version': args.version, 'android': android}) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
