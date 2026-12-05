# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Assemble only the pinned OpenBQ reference recipe and reviewed local additions."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent

def assemble(source, output, source_manifest=None):
    manifest = Path(source_manifest) if source_manifest is not None else ROOT / 'source.json'
    pin = json.loads(manifest.read_text())
    head = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    if head != pin['commit']:
        raise ValueError('Reference source revision does not match source.json')
    if subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip():
        raise ValueError('Reference source checkout must be clean')
    if output.exists():
        raise ValueError('Assembly output already exists; use a fresh directory')
    shutil.copytree(source / pin['directory'], output)
    shutil.copy2(source / 'LICENSE', output / 'LICENSE.upstream')
    subprocess.run([sys.executable, str(ROOT / 'patch-cors.py'), str(output / 'core.py')], check=True)
    subprocess.run([sys.executable, str(ROOT / 'patch-pdf.py'), str(output / 'widgets_types.py')], check=True)
    shutil.copy2(ROOT / 'overlays/widgets_input_form.py', output / 'widgets_input_form.py')
    shutil.copy2(ROOT / 'overlays/widgets_youtube.py', output / 'widgets_youtube.py')
    shutil.copy2(ROOT / 'overlays/widgets_vegalite.py', output / 'widgets_vegalite.py')
    shutil.copy2(ROOT / 'overlays/widgets_plotly_chart.py', output / 'widgets_plotly_chart.py')
    shutil.copy2(ROOT / 'overlays/LICENSE.youtube-upstream', output / 'LICENSE.youtube-upstream')
    reference = json.loads((output / 'apps.json').read_text())
    local_apps = json.loads((ROOT / 'apps.json').read_text())
    recipes = [a for a in local_apps if a['name'].startswith('Episode 3')]
    if len(reference) != 1 or len(recipes) != 2:
        raise ValueError('Unexpected app catalog: review the reference recipe')
    # Keep the pinned backend's tabs (including newer widget types) and add
    # the four catalogue examples exercised by the release walk.
    reference_template = next(app for app in local_apps if app['name'] == reference[0]['name'])
    reference[0]['tabs']['reference-coverage'] = reference_template['tabs']['reference-coverage']
    # Saved dashboards using the retired display name remain supported by the
    # reviewed module's alias. Update only the default, never replace upstream tabs.
    def update_video_default(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == 'video_name' and child == 'Open Data Platform Demo':
                    value[key] = 'OpenBB - Full Demo'
                else:
                    update_video_default(child)
        elif isinstance(value, list):
            for child in value:
                update_video_default(child)
    update_video_default(reference)
    # V4 preserves its existing Pivot app as well as the cumulative reference examples.
    (output / 'apps.json').write_text(json.dumps(reference + recipes[:1], indent=2) + '\n')
    (output / 'bundle.apps.json').write_text(json.dumps(reference + recipes, indent=2) + '\n')
    (output / 'market-examples.apps.json').write_text(json.dumps(recipes[1:], indent=2) + '\n')
    for name in ['server.py', 'reference_app.py', 'data.json']:
        shutil.copy2(ROOT / name, output / name)
    shutil.copy2(manifest, output / 'source.json')
    shutil.copytree(ROOT / 'assets', output / 'assets')
    print('Assembled pinned OpenBQ reference backend and the Episode 3 market examples')

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--source-manifest', type=Path, default=ROOT / 'source.json')
    args = parser.parse_args()
    assemble(args.source, args.output, source_manifest=args.source_manifest)
