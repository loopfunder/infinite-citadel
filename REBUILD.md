# Rebuild Infinite Citadel in Blender

Extract the whole ZIP and work from its top folder. Use Blender 5.3.0 for the examples. Review Python source before running it. The commands use local files and write previews to separate paths. Choose an unused output name if you have run a command before.

The shared runner exports a fresh chamber from its build() function. For p001 through p007, use the separate details command below against the finished glTF. Its first buffer preserves the earlier model, including p007, which was supplied as glTF alone.

## Build p021

```sh
blender -b --factory-startup --disable-autoexec --offline-mode --threads 2 \
  --python-exit-code 1 -P tools/build_part.py -- parts/p021 --out p021-preview.gltf
```

## Check the original seven rooms and their architectural details

```sh
blender -b --factory-startup --disable-autoexec --offline-mode --threads 2 \
  --python-exit-code 1 -P tools/refine_interiors.py -- --check
```

Use [the room instructions](tools/INTERIORS.md) to edit and replace the details layer. Running an earlier builder alone recreates just the earlier design.

The [source inventory](tools/blender-sources.json) lists the shared inputs. Keep the original metadata and the maker credits in CREDITS.txt and catalog.json. Preserve the licence and identify your changes when sharing a modified model.
